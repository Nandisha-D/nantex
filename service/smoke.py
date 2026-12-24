"""Checks a running compile service end to end: python service/smoke.py URL"""

import json
import sys
import urllib.error
import urllib.request


def build(url, content, compiler="pdflatex", extra=()):
    body = {"compiler": compiler, "resources": [{"main": True, "content": content}, *extra]}
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "nantex-smoke"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def doc(body, preamble=""):
    return f"\\documentclass{{article}}\n{preamble}\n\\begin{{document}}\n{body}\n\\end{{document}}\n"


def expect(name, ok, detail=b""):
    print("ok  " if ok else "FAIL", name, "" if ok else detail[-600:])
    return ok


def main(url):
    results = []
    for compiler in ("pdflatex", "xelatex", "lualatex"):
        code, body = build(url, doc("Hello", "\\usepackage{fontawesome5}"), compiler)
        results.append(expect(compiler, code == 201 and body.startswith(b"%PDF"), body))

    code, body = build(url, doc("\\input{parts/a}"), extra=[{"path": "parts/a.tex", "content": "Hi"}])
    results.append(expect("multi-file", code == 201, body))

    code, body = build(url, "\\documentclass{article}\\begin{document}\\nope")
    results.append(expect("errors carry the log", code == 400 and b"Undefined control sequence" in body, body))

    # Each writes a PDF only if the forbidden thing worked.
    lua = "\\directlua{%s}"
    attacks = {
        "no shell escape": ("pdflatex", "\\immediate\\write18{echo x > pwned.tex}\\input{pwned.tex}"),
        "no shell from Lua": ("lualatex", lua % "if not os.execute('true') then os.exit(1) end"),
        # A socket would reach Lambda's runtime API, which hands out other users' requests.
        "no network from Lua": ("lualatex", lua % "if not socket and not pcall(require, 'socket.core') then os.exit(1) end"),
        "no writes outside the job": ("lualatex", lua % "if not io.open('/tmp/nantex-smoke', 'w') then os.exit(1) end"),
        "no credentials from Lua": (
            "lualatex",
            lua % "local n=0 for p in lfs.dir('/proc') do local f=tonumber(p) and io.open('/proc/'..p..'/environ') if f then local s=f:read('*a') or '' f:close() if s:find('AWS_') or s:find('OWNER_KEY') then n=n+1 end end end if n==0 then os.exit(1) end",
        ),
    }
    for name, (compiler, attack) in attacks.items():
        code, body = build(url, doc(attack + " reached"), compiler)
        results.append(expect(name, code == 400, body))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
