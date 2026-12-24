import base64
import binascii
import hmac
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

from nantex_service import latex, limits
from nantex_service.classify import classify

# Lambda refuses a payload over 6 MB; base64 adds a third to the PDF.
MAX_REQUEST_BYTES = 4_000_000
MAX_PDF_BYTES = 4_000_000

_USER_AGENT = re.compile(r"^nantex/([\w.+-]{1,20}) \((cli|mcp)\)")

COMPILE_TIMEOUT = float(os.environ.get("COMPILE_TIMEOUT", "25"))
LIMITS = limits.Limits(
    per_minute=int(os.environ.get("LIMIT_PER_MINUTE", "50")),
    per_day=int(os.environ.get("LIMIT_PER_DAY", "200")),
    total_per_day=int(os.environ.get("LIMIT_TOTAL_PER_DAY", "1000")),
)
OWNER_KEY = os.environ.get("OWNER_KEY", "")
USER_ID_SECRET = os.environ.get("USER_ID_SECRET", "local")
TABLE = os.environ.get("COUNTER_TABLE")

counter = limits.DynamoCounter(TABLE) if TABLE else limits.MemoryCounter()
_cold = True


def _require_private_environment():
    """LuaTeX can read any file its user can, and runs as the same user as this process,
    whose /proc/<pid>/environ holds the AWS credentials. The Dockerfile makes the
    interpreter unreadable, which makes the kernel deny that; Lambda blocks the prctl
    that would do it from here. Refuse to serve if it did not take effect."""
    probe = subprocess.run(["cat", f"/proc/{os.getpid()}/environ"], env={"PATH": "/usr/bin:/bin"}, capture_output=True)
    if probe.returncode == 0:
        raise RuntimeError("a child process can read this process's environment")


if sys.platform == "linux" and "PYTEST_VERSION" not in os.environ:
    _require_private_environment()


def handler(event, context=None):
    """Answers POST /builds/sync (format in service/README.md) from an API Gateway v2 event."""
    global _cold
    started = time.monotonic()
    now = datetime.now(timezone.utc)
    http = event["requestContext"]["http"]
    if http["method"] == "GET":
        return _json(200, {"status": "ok"})

    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    agent = _USER_AGENT.match(headers.get("user-agent", ""))
    record = {
        "event": "compile",
        "user": limits.user_id(http["sourceIp"], USER_ID_SECRET, now),
        "client_version": agent.group(1) if agent else None,
        "source": agent.group(2) if agent else "other",
        "cold_start": _cold,
    }
    _cold = False
    try:
        response = _build(event, headers, now, record)
    except Exception as e:
        # The type only: a message can quote the document.
        record.update(status="server_error", error=type(e).__name__)
        response = _json(500, {"error": "SERVER_ERROR"})
    record["http_status"] = response["statusCode"]
    record["total_ms"] = round((time.monotonic() - started) * 1000)
    print(json.dumps(record), flush=True)
    return response


def _build(event, headers, now, record):
    try:
        body = event.get("body") or ""
        raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
        if len(raw) > MAX_REQUEST_BYTES:
            record["status"] = "too_large"
            return _json(413, {"error": "REQUEST_TOO_LARGE", "message": "The document is over 4 MB."})
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise latex.InvalidRequest("the body must be a JSON object")
        engine = payload.get("compiler", "pdflatex")
        if engine not in latex.ENGINES:
            raise latex.InvalidRequest("compiler must be pdflatex, xelatex or lualatex")
        files = latex.parse_files(payload.get("resources"))
    except (latex.InvalidRequest, UnicodeError, RecursionError, TypeError, binascii.Error, json.JSONDecodeError) as e:
        record["status"] = "invalid"
        message = str(e) if isinstance(e, latex.InvalidRequest) else "the body must be valid JSON"
        return _json(400, {"error": "INVALID_REQUEST", "message": message})

    owner = _is_owner(headers)
    record.update(engine=engine, owner=owner, files=len(files), document=classify(files))

    refusal = limits.check(counter, LIMITS, record["user"], now, owner)
    if refusal:
        record.update(status="limited", limit=refusal.scope)
        return _refused(refusal)

    try:
        result = latex.compile_pdf(files, engine, COMPILE_TIMEOUT)
    except latex.InvalidRequest as e:
        record["status"] = "invalid"
        return _json(400, {"error": "INVALID_REQUEST", "message": str(e)})
    record.update(
        compile_ms=round(result.seconds * 1000),
        pages=result.pages,
        tex_errors=result.tex_errors,
        pdf_bytes=len(result.pdf or b""),
    )
    if result.timed_out:
        record["status"] = "timeout"
        message = f"The document took longer than {COMPILE_TIMEOUT:g} seconds to compile."
        return _json(400, {"error": "COMPILATION_TIMEOUT", "message": message})
    if result.pdf is None:
        record["status"] = "compile_error"
        log = result.log[-latex.MAX_LOG_CHARS :]
        return _json(400, {"error": "COMPILATION_ERROR", "log_files": {f"{latex.MAIN}.log": log}})
    if len(result.pdf) > MAX_PDF_BYTES:
        record["status"] = "pdf_too_large"
        return _json(400, {"error": "PDF_TOO_LARGE", "message": "The PDF is over 4 MB."})
    record["status"] = "ok"
    return {
        "statusCode": 201,
        "headers": {"content-type": "application/pdf"},
        "body": base64.b64encode(result.pdf).decode(),
        "isBase64Encoded": True,
    }


def _is_owner(headers) -> bool:
    given = headers.get("authorization", "")
    return bool(OWNER_KEY) and hmac.compare_digest(given.encode(), f"Bearer {OWNER_KEY}".encode())


def _refused(refusal: limits.Refusal):
    message = {
        "minute": f"Limit reached: {refusal.limit} compiles a minute.",
        "day": f"Limit reached: {refusal.limit} compiles a day.",
        "total": "The compile service has reached its limit for today.",
    }[refusal.scope]
    status = 503 if refusal.scope == "total" else 429
    response = _json(status, {"error": "LIMIT_REACHED", "message": message})
    response["headers"]["retry-after"] = str(refusal.retry_after)
    return response


def _json(status: int, body: dict):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }
