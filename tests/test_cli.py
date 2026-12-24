import sys
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from nantex import cli
from nantex.compiler import CompileError

DOC = "\\documentclass{article}\n\\begin{document}\nHello\n\\end{document}\n"


@pytest.fixture
def tex(tmp_path):
    path = tmp_path / "main.tex"
    path.write_text(DOC)
    return path


@pytest.fixture
def preview():
    with (
        patch.object(cli, "PreviewServer") as server,
        patch.object(cli.webbrowser, "open") as browser,
        patch.object(cli.watcher_mod, "watch") as watch,
    ):
        yield server, browser, watch


def run(*args):
    return CliRunner().invoke(cli.app, [str(a) for a in args])


def test_once_writes_the_pdf_without_a_preview(tex, preview):
    server, browser, watch = preview
    with patch.object(cli, "latex_compile", return_value=b"%PDF-1.4"):
        result = run(tex, "--once")

    assert result.exit_code == 0, result.output
    assert tex.with_suffix(".pdf").read_bytes() == b"%PDF-1.4"
    server.assert_not_called()
    browser.assert_not_called()
    watch.assert_not_called()


def test_once_exits_nonzero_when_the_compile_fails(tex, preview):
    with patch.object(cli, "latex_compile", side_effect=CompileError("! Undefined control sequence.")):
        result = run(tex, "--once")

    assert result.exit_code == 1
    assert not tex.with_suffix(".pdf").exists()


def test_once_ignores_share(tex, preview):
    with patch.object(cli, "latex_compile", return_value=b"%PDF-1.4"):
        result = run(tex, "--once", "--share")

    assert result.exit_code == 0
    assert "--share is ignored" in result.output


def test_watch_mode_serves_the_preview(tex, preview):
    server, browser, watch = preview
    with patch.object(cli, "latex_compile", return_value=b"%PDF-1.4"):
        result = run(tex)

    assert result.exit_code == 0, result.output
    server.return_value.start.assert_called_once()
    assert server.return_value.notify.call_args.args[0] == "ok"
    browser.assert_called_once_with("http://localhost:7474")
    watch.assert_called_once()


def test_included_files_are_sent_relative_to_the_main_document(tex, preview):
    tex.write_text(DOC.replace("Hello", "\\input{parts/a}"))
    (tex.parent / "parts").mkdir()
    (tex.parent / "parts" / "a.tex").write_text("Hello")
    with patch.object(cli, "latex_compile", return_value=b"%PDF-1.4") as compile_:
        result = run(tex, "--once")

    assert result.exit_code == 0, result.output
    assert [r["path"] for r in compile_.call_args.kwargs["resources"]] == ["main.tex", "parts/a.tex"]


def test_an_include_outside_the_project_is_an_error(tmp_path, preview):
    (tmp_path / "shared.tex").write_text("Hello")
    main = tmp_path / "doc" / "main.tex"
    main.parent.mkdir()
    main.write_text(DOC.replace("Hello", "\\input{../shared}"))
    with patch.object(cli, "latex_compile") as compile_:
        result = run(main, "--once")

    assert result.exit_code == 1
    compile_.assert_not_called()


def test_nantex_api_beats_the_project_config_and_the_flag_beats_both(tex, preview, monkeypatch):
    (tex.parent / ".nantex.toml").write_text('api = "https://project.example"\n')
    monkeypatch.setenv("NANTEX_API", "https://env.example")
    with patch.object(cli, "latex_compile", return_value=b"%PDF-1.4") as compile_:
        run(tex, "--once")
        run(tex, "--once", "--api", "https://flag.example")
    assert [c.args[2] for c in compile_.call_args_list] == ["https://env.example", "https://flag.example"]


def test_mcp_without_the_extra_says_how_to_get_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "fastmcp", None)
    monkeypatch.delitem(sys.modules, "nantex.mcp_server", raising=False)
    monkeypatch.delattr("nantex.mcp_server", raising=False)
    result = run("--mcp")
    assert result.exit_code == 1
    assert "nantex[mcp]" in result.output
