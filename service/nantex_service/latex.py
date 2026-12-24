import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ENGINES = {"pdflatex": "-pdf", "xelatex": "-pdfxe", "lualatex": "-pdflua"}
MAIN = "__main_document__"
MAX_LOG_CHARS = 200_000
FONT_CACHE = Path("/opt/texmf-var")

_PAGES = re.compile(r"Output written on .*?\((\d+) pages?", re.DOTALL)


class InvalidRequest(ValueError):
    pass


@dataclass
class Result:
    pdf: bytes | None
    log: str
    timed_out: bool
    seconds: float

    @property
    def pages(self) -> int | None:
        found = _PAGES.findall(self.log)
        return int(found[-1]) if found else None

    @property
    def tex_errors(self) -> int:
        return sum(line.startswith("!") for line in self.log.splitlines())


def parse_files(resources) -> dict[str, str]:
    """Map each resource to its path in the job directory; the main document is always
    MAIN at the root, and other paths are relative to it, as in latex-on-http."""
    if not isinstance(resources, list) or not resources:
        raise InvalidRequest("resources must be a non-empty list")
    files: dict[str, str] = {}
    for resource in resources:
        if not isinstance(resource, dict) or not isinstance(resource.get("content"), str):
            raise InvalidRequest("each resource needs text content")
        if len(resources) == 1 or resource.get("main") is True:
            name = f"{MAIN}.tex"
        else:
            name = _safe_path(resource.get("path"))
        if name in files:
            raise InvalidRequest(f"duplicate resource: {name}")
        files[name] = resource["content"]
    if f"{MAIN}.tex" not in files:
        raise InvalidRequest("one resource must be marked main")
    return files


def _safe_path(raw) -> str:
    if not isinstance(raw, str) or not raw or "\\" in raw or "\0" in raw:
        raise InvalidRequest("each extra resource needs a relative path")
    path = PurePosixPath(raw)
    # Dotfiles are refused as well as "..": some are read as configuration.
    if path.is_absolute() or not path.parts or any(p.startswith(".") for p in path.parts):
        raise InvalidRequest(f"path not allowed: {raw}")
    if path.parts[0].startswith(MAIN):
        raise InvalidRequest(f"path not allowed: {raw}")
    return str(path)


def compile_pdf(files: dict[str, str], engine: str, timeout: float) -> Result:
    root = Path(tempfile.mkdtemp(prefix="job-"))
    try:
        return _compile(root, files, engine, timeout)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _compile(root: Path, files: dict[str, str], engine: str, timeout: float) -> Result:
    work, var = root / "work", root / "var"
    work.mkdir()
    if engine == "lualatex" and FONT_CACHE.is_dir():
        shutil.copytree(FONT_CACHE, var)
    else:
        var.mkdir()
    for name, content in files.items():
        target = work / name
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        except (OSError, UnicodeError) as e:
            raise InvalidRequest(f"path or content not usable: {name}") from e

    command = [
        "latexmk",
        "-norc",  # a latexmkrc is Perl
        ENGINES[engine],
        "-f",  # a PDF produced despite errors is still returned, as latex-on-http does
        "-interaction=nonstopmode",
        "-latexoption=-no-shell-escape",
        f"{MAIN}.tex",
    ]
    # Built from nothing: the function's own environment holds AWS credentials.
    # TeX Live 2026 no longer restricts reads (openin_any is a no-op), so a document can
    # read whatever this user can: keep secrets out of the image and off the disk.
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "HOME": str(root),
        "TMPDIR": str(root),
        "TEXMFVAR": str(var),
        "TEXMFCACHE": str(var),
        "TEXMFHOME": str(root / "home"),
        "openout_any": "p",
    }
    started = time.monotonic()
    timed_out = False
    process = subprocess.Popen(
        command,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
    seconds = time.monotonic() - started

    log_file, pdf_file = work / f"{MAIN}.log", work / f"{MAIN}.pdf"
    log = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else ""
    pdf = pdf_file.read_bytes() if pdf_file.is_file() and not timed_out else None
    return Result(pdf or None, log, timed_out, seconds)
