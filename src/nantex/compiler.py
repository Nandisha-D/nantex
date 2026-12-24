import os
import re

import requests

from nantex import __version__

DEFAULT_API = "https://tex.nandish.online/builds/sync"
# Longer than the service's own 30 s ceiling, so its answer arrives instead of a timeout.
TIMEOUT = 35


class CompileError(Exception):
    pass


def compile(
    content: str | None,
    compiler: str,
    api_url: str,
    resources: list[dict] | None = None,
    source: str = "cli",
) -> bytes:
    if resources is not None:
        res = resources
    elif content is not None:
        res = [{"main": True, "content": content}]
    else:
        raise CompileError("compile() requires either 'content' or 'resources'")

    payload = {
        "compiler": compiler,
        "resources": res,
    }
    headers = {"User-Agent": f"nantex/{__version__} ({source})"}
    key = os.environ.get("NANTEX_API_KEY")
    # Only to the address set beside it: --api or a project's .nantex.toml could name
    # any server.
    if key and api_url == os.environ.get("NANTEX_API"):
        headers["Authorization"] = f"Bearer {key}"
    try:
        resp = requests.post(api_url, json=payload, headers=headers, timeout=TIMEOUT)
    except requests.exceptions.Timeout:
        raise CompileError("API timed out — check your connection or try again")
    except requests.exceptions.ConnectionError:
        raise CompileError("API unreachable — check your connection")
    except requests.exceptions.RequestException as e:
        raise CompileError(f"Request failed: {e}")

    if resp.status_code == 201:
        return resp.content

    if resp.status_code == 400:
        try:
            log = resp.json()["log_files"]["__main_document__.log"]
            msg = _extract_errors(log)
        except Exception:
            msg = _message(resp) or resp.text[:300]
        raise CompileError(msg)

    if resp.status_code in (413, 429, 503) and (msg := _message(resp)):
        raise CompileError(msg + _retry_hint(resp.headers.get("Retry-After")))

    raise CompileError(f"API error {resp.status_code}: {resp.text[:200]}")


def _message(resp) -> str | None:
    try:
        message = resp.json()["message"]
    except Exception:
        return None
    return message if isinstance(message, str) else None


def _retry_hint(retry_after: str | None) -> str:
    if not retry_after or not retry_after.isdigit():
        return ""
    seconds = int(retry_after)
    if seconds < 120:
        return f" Try again in {seconds} seconds."
    if seconds < 7200:
        return f" Try again in {seconds // 60} minutes."
    return f" Try again in {seconds // 3600} hours."


def _extract_errors(log: str) -> str:
    lines = log.splitlines()
    result = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("!"):
            result.append(line)
            # grab the following l.N line if present
            if i + 1 < len(lines) and re.match(r"l\.\d+", lines[i + 1]):
                result.append(lines[i + 1])
        i += 1
    return "\n".join(result) if result else "Compile failed (see terminal log)"
