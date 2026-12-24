"""Everything except TeX itself, which smoke.py exercises in the built image."""

import base64
import json
from datetime import datetime, timezone

import pytest

from nantex_service import handler as h
from nantex_service import latex, limits
from nantex_service.classify import classify

DOC = "\\documentclass{article}\\begin{document}Private words\\end{document}"
NOON = datetime(2026, 12, 24, 12, 0, 30, tzinfo=timezone.utc)


def event(body=None, ip="203.0.113.7", **headers):
    if body is None:
        body = {"compiler": "pdflatex", "resources": [{"main": True, "content": DOC}]}
    return {
        "requestContext": {"http": {"method": "POST", "sourceIp": ip}},
        "headers": {"user-agent": "nantex/1.2.3 (mcp)", **headers},
        "body": body if isinstance(body, str) else json.dumps(body),
        "isBase64Encoded": False,
    }


@pytest.fixture
def service(monkeypatch):
    """Returns a function setting what the compile yields; limits start fresh."""
    monkeypatch.setattr(h, "counter", limits.MemoryCounter())
    monkeypatch.setattr(h, "LIMITS", limits.Limits(per_minute=2, per_day=3, total_per_day=4))
    monkeypatch.setattr(h, "OWNER_KEY", "owner-key")

    def yields(pdf=b"%PDF", log="Output written on x.pdf (2 pages, 9 bytes).", timed_out=False):
        monkeypatch.setattr(latex, "compile_pdf", lambda *a: latex.Result(pdf, log, timed_out, 1.5))

    yields()
    return yields


def logged(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_success_returns_the_pdf_and_logs_no_content(service, capsys):
    response = h.handler(event())
    assert response["statusCode"] == 201
    assert base64.b64decode(response["body"]) == b"%PDF"

    out = capsys.readouterr().out
    assert "Private words" not in out and "203.0.113.7" not in out
    record = json.loads(out)
    assert record["status"] == "ok"
    assert record["pages"] == 2
    assert (record["client_version"], record["source"]) == ("1.2.3", "mcp")


def test_compile_error_returns_the_log_where_the_cli_looks(service, capsys):
    service(pdf=None, log="! Undefined control sequence.\nl.3 \\nope")
    response = h.handler(event())
    assert response["statusCode"] == 400
    assert "Undefined" in json.loads(response["body"])["log_files"]["__main_document__.log"]
    assert logged(capsys)[0]["status"] == "compile_error"


def test_timeout(service, capsys):
    service(pdf=None, timed_out=True)
    response = h.handler(event())
    assert response["statusCode"] == 400
    assert "seconds to compile" in json.loads(response["body"])["message"]
    assert logged(capsys)[0]["status"] == "timeout"


def test_an_unexpected_failure_logs_only_its_type(service, monkeypatch, capsys):
    def boom(*a):
        raise RuntimeError("Private words")

    monkeypatch.setattr(latex, "compile_pdf", boom)
    assert h.handler(event())["statusCode"] == 500
    out = capsys.readouterr().out
    assert "RuntimeError" in out and "Private words" not in out


def test_each_limit_applies(service, capsys):
    codes = [h.handler(event())["statusCode"] for _ in range(3)]
    assert codes == [201, 201, 429]
    assert h.handler(event(ip="203.0.113.8"))["statusCode"] == 201
    assert logged(capsys)[2]["limit"] == "minute"


def test_owner_skips_user_limits_but_not_the_total(service):
    key = {"authorization": "Bearer owner-key"}
    assert [h.handler(event(**key))["statusCode"] for _ in range(5)] == [201] * 4 + [503]


def test_no_owner_when_no_key_is_configured(service, monkeypatch):
    monkeypatch.setattr(h, "OWNER_KEY", "")
    assert not h._is_owner({"authorization": "Bearer "})


def test_day_limit_and_retry_time():
    counter = limits.MemoryCounter()
    rules = limits.Limits(per_minute=99, per_day=1, total_per_day=99)
    assert limits.check(counter, rules, "u", NOON, owner=False) is None
    refusal = limits.check(counter, rules, "u", NOON, owner=False)
    assert (refusal.scope, refusal.retry_after) == ("day", 12 * 3600 - 30)


def test_user_id_changes_daily_and_groups_an_ipv6_network():
    def uid(ip, now=NOON):
        return limits.user_id(ip, "secret", now)

    assert uid("203.0.113.7") == uid("203.0.113.7")
    assert uid("203.0.113.7") != uid("203.0.113.7", NOON.replace(day=25))
    assert uid("2001:db8::1") == uid("2001:db8::ffff") != uid("2001:db8:0:1::1")


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[]",
        {"resources": []},
        {"resources": [{"main": True}]},
        {"compiler": "bash", "resources": [{"content": DOC}]},
        {"compiler": ["pdflatex"], "resources": [{"content": DOC}]},
        {"resources": [{"path": "a.tex", "content": ""}, {"path": "b.tex", "content": ""}]},
    ],
)
def test_malformed_requests_are_refused_and_not_counted(service, body):
    assert h.handler(event(body))["statusCode"] == 400
    assert h.counter._counts == {}


@pytest.mark.parametrize(
    "path", ["/etc/passwd", "../a.tex", "a/../../b.tex", ".latexmkrc", "a/.b", "", None, "__main_document__.log", "."]
)
def test_unsafe_paths_are_refused(path):
    with pytest.raises(latex.InvalidRequest):
        latex.parse_files([{"main": True, "content": DOC}, {"path": path, "content": "x"}])


def test_oversized_request(service, monkeypatch):
    monkeypatch.setattr(h, "MAX_REQUEST_BYTES", 10)
    assert h.handler(event())["statusCode"] == 413


@pytest.mark.parametrize(
    "text, expected",
    [
        ("\\documentclass[11pt]{moderncv}", "resume"),
        ("\\documentclass{article}\\section{Work Experience}\\section*{\\textbf{Education}}", "resume"),
        ("\\documentclass{article}\\section{Education}", "other"),
        ("\\documentclass{article}% \\section{Experience}\n\\section{Education}", "other"),
        ("\\documentclass{report}", "report"),
        ("\\documentclass{article}\\tableofcontents\\section{Results}", "report"),
        ("\\documentclass{article}", "other"),
    ],
)
def test_classify(text, expected):
    assert classify({"main": text}) == expected
