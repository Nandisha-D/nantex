from unittest.mock import MagicMock, patch

import pytest
import requests as req_lib

from nantex.compiler import CompileError, compile


API = "https://tex.nandish.online/builds/sync"
PDF_BYTES = b"%PDF-1.7 fake"

LOG_WITH_ERROR = (
    "This is pdfTeX\n"
    "! Missing } inserted.\n"
    "l.47 \\textbf{hello\n"
    "more noise\n"
)


def _mock_response(status: int, content: bytes = b"", json_body: dict | None = None):
    m = MagicMock()
    m.status_code = status
    m.content = content
    m.text = content.decode("utf-8", errors="replace") if content else ""
    if json_body is not None:
        m.json.return_value = json_body
    return m


def test_happy_path():
    with patch("nantex.compiler.requests.post", return_value=_mock_response(201, PDF_BYTES)):
        result = compile("\\documentclass{article}", "pdflatex", API)
    assert result == PDF_BYTES


def test_compile_error_400():
    body = {"log_files": {"__main_document__.log": LOG_WITH_ERROR}}
    with patch("nantex.compiler.requests.post", return_value=_mock_response(400, json_body=body)):
        with pytest.raises(CompileError) as exc:
            compile("bad tex", "pdflatex", API)
    msg = str(exc.value)
    assert "Missing } inserted" in msg
    assert "l.47" in msg


def test_network_error():
    with patch("nantex.compiler.requests.post", side_effect=req_lib.exceptions.ConnectionError):
        with pytest.raises(CompileError) as exc:
            compile("...", "pdflatex", API)
    assert "unreachable" in str(exc.value).lower()


def test_timeout():
    with patch("nantex.compiler.requests.post", side_effect=req_lib.exceptions.Timeout):
        with pytest.raises(CompileError) as exc:
            compile("...", "pdflatex", API)
    assert "timed out" in str(exc.value).lower()


def test_non_201_400_status():
    with patch("nantex.compiler.requests.post", return_value=_mock_response(500, b"internal error")):
        with pytest.raises(CompileError) as exc:
            compile("...", "pdflatex", API)
    assert "500" in str(exc.value)


def _post(**kw):
    with patch("nantex.compiler.requests.post", return_value=_mock_response(201, PDF_BYTES)) as post:
        compile("doc", "pdflatex", kw.pop("api", API), **kw)
    return post.call_args.kwargs["headers"]


def test_key_goes_only_to_the_address_set_beside_it(monkeypatch):
    monkeypatch.setenv("NANTEX_API", "https://mine.example/builds/sync")
    monkeypatch.setenv("NANTEX_API_KEY", "secret")
    assert _post(api="https://mine.example/builds/sync")["Authorization"] == "Bearer secret"
    assert "Authorization" not in _post(api=API)


def test_user_agent_names_the_source():
    assert _post()["User-Agent"].endswith("(cli)")
    assert _post(source="mcp")["User-Agent"].endswith("(mcp)")


@pytest.mark.parametrize(
    "retry_after, hint",
    [("12", "in 12 seconds"), ("600", "in 10 minutes"), ("36000", "in 10 hours"), (None, "")],
)
def test_limit_message_says_when_to_retry(retry_after, hint):
    resp = _mock_response(429, json_body={"message": "Limit reached: 50 compiles a minute."})
    resp.headers = {"Retry-After": retry_after} if retry_after else {}
    with patch("nantex.compiler.requests.post", return_value=resp):
        with pytest.raises(CompileError) as exc:
            compile("doc", "pdflatex", API)
    assert "50 compiles a minute" in str(exc.value)
    assert hint in str(exc.value)


def test_400_without_a_log_shows_the_message():
    resp = _mock_response(400, json_body={"error": "COMPILATION_TIMEOUT", "message": "took too long"})
    with patch("nantex.compiler.requests.post", return_value=resp):
        with pytest.raises(CompileError, match="took too long"):
            compile("doc", "pdflatex", API)
