# nantex

[![PyPI version](https://img.shields.io/pypi/v/nantex.svg)](https://pypi.org/project/nantex/)
[![Python](https://img.shields.io/pypi/pyversions/nantex.svg)](https://pypi.org/project/nantex/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

LaTeX-to-PDF live preview in your browser — no local LaTeX install needed.

Write `.tex`, save, see the result. That's it.

**Website:** [nantex.nandish.online](https://nantex.nandish.online)

## How it works

`nantex` watches your `.tex` file, compiles it on [nantex's own compile service](service/), and serves the PDF through a local HTTP server with automatic browser refresh via Server-Sent Events. No Overleaf switching. No Skim install. Just your editor and a browser.

## Install

```bash
# via uv (recommended)
uv tool install nantex

# zero-install run
uvx nantex main.tex

# via pip
pip install nantex
```

## Usage

```bash
nantex main.tex                       # watch mode, opens http://localhost:7474
nantex main.tex --once                # compile once to PDF and exit (no preview)
nantex main.tex --port 8080           # custom port
nantex main.tex --compiler xelatex   # use xelatex instead of pdflatex
nantex main.tex --output ~/out.pdf   # custom output path
nantex main.tex --api https://...    # your own compile service
nantex main.tex --share              # print LAN URL for collaborators
nantex main.tex --snippet fig:label  # preview a single figure or line range
nantex --mcp                         # run as MCP server for AI agents (needs nantex[mcp])
nantex --version                     # print the installed version
```

## Flags

| Flag | Default | Description |
|------|---------|-------------|
| `--compiler` | `pdflatex` | LaTeX compiler: `pdflatex`, `xelatex`, `lualatex` |
| `--api` | `https://tex.nandish.online/builds/sync` | Compile API endpoint |
| `--output` | `<file>.pdf` | Output PDF path |
| `--port` | `7474` | Preview server port |
| `--once` | off | Compile once to PDF and exit; no preview server or browser |
| `--share` | off | Print local network URL for live collaboration |
| `--snippet` | off | Compile a label (`fig:x`) or line range (`10-25`) in isolation |
| `--mcp` | off | Run as an MCP server for AI agent integration |
| `--version` | — | Print the installed version and exit |

## One-shot builds

`--once` compiles to PDF and exits. It starts no preview server, opens no browser and needs no free port, so it fits scripts, pre-commit hooks and CI:

```bash
nantex resume.tex --once --output dist/resume.pdf
```

It exits `0` when the PDF is written and `1` on a lint error, compile error or missing `--snippet` target, so a failed build fails the job. `--share` is ignored with `--once`.

## Project config

Add a `.nantex.toml` in your project directory to persist settings:

```toml
compiler = "xelatex"
port     = 7475
```

CLI flags always override the config file.

`NANTEX_API` sets the compile API for every project, in the CLI and the MCP server. It overrides the config file; `--api` overrides both. If that API needs a key, put it in `NANTEX_API_KEY`: it is sent as a bearer token to the `NANTEX_API` address and nowhere else.

## Compile service

Documents compile with TeX Live 2026 on nantex's own service. It is free and needs no account, within these limits:

- 50 compiles a minute and 200 a day per IP address, and 1,000 a day across all users
- 25 seconds per compile
- 4 MB for the sources and 4 MB for the PDF

To run your own without them, see [`service/`](service/) and point `--api` or `NANTEX_API` at it.

## Multi-file projects

`nantex` automatically detects `\input{}` and `\include{}` directives, watches all discovered files, and bundles them in the API call. No extra configuration needed. Included files must be in the main document's folder or below it.

## Collaboration

```bash
nantex main.tex --share
# Preview: http://localhost:7474
# Share:   http://192.168.0.113:7474  ← anyone on your network can open this
```

## MCP server

Run nantex as an MCP server so AI agents (Claude, etc.) can compile LaTeX autonomously. It needs the `mcp` extra, which plain installs leave out to stay small:

```bash
uvx --from 'nantex[mcp]' nantex --mcp
```

Exposes two tools:

- `compile_latex(content, compiler, api_url)` compiles once and returns `success`, `pdf_path` (a temp file), `errors` and `message`. It never raises and never starts a preview.
- `get_compile_status()` returns the result of the last compile.

To wire it into Claude Code, add to `.mcp.json`:

```json
{
  "mcpServers": {
    "nantex": {
      "command": "uvx",
      "args": ["--from", "nantex[mcp]", "nantex", "--mcp"]
    }
  }
}
```

## Examples

Ready-to-run examples are in the [`examples/`](examples/) folder:

```bash
nantex examples/01-hello-world.tex   # minimal quickstart
nantex examples/02-math.tex          # equations, Maxwell's laws, matrices
nantex examples/03-resume.tex        # CV / resume template
nantex examples/04-report.tex        # report with table of contents + tables
```

## Privacy

Your `.tex` file content is sent to the compile service on every compile. The request also names the nantex version and whether the CLI or the MCP server sent it.

The service deletes the document and the PDF when the compile ends. It logs [counts, sizes and timings](service/README.md#metrics) for 90 days, never document text, file names or IP addresses. For sensitive documents, [run your own](service/) and point `--api` at it.

## Development

```bash
uv sync
uv run pytest
```

Every merge to `main` publishes a patch release to PyPI (`.github/workflows/publish.yml`); changes only to `site/`, `service/` or `infra/` don't.

[`service/`](service/) is nantex's own compile service for AWS Lambda and [`infra/`](infra/) its Terraform. Neither is in the PyPI package.

## Website

`site/` is the static page at [nantex.nandish.online](https://nantex.nandish.online): plain HTML, CSS and JS with no build step. Preview it with `uv run python -m http.server -d site 7476`. `tests/test_site.py` fails when a CLI flag, MCP tool or example is missing from the page. `.github/workflows/site.yml` deploys it on merge and posts a preview URL on pull requests.

## License

MIT
