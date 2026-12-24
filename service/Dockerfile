# TeX Live 2026 as of 2026-12-20, every package. Debian's own is two years older, and
# package updates move text by a few points: enough to push a one-page resume onto a
# second page. Changing the digest can therefore change users' layouts.
FROM texlive/texlive@sha256:24face11dc1c64a6e650356a90ea8624d28ebabd83c2d5d7e4f611816d204b68

RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*

# The base image's fontconfig caches are stale, so XeLaTeX would rescan every font in
# every job: over 25 seconds on Lambda.
RUN fc-cache --system-only

# LuaLaTeX scans every font on first use, which takes longer than a request may. Each
# job copies this database instead.
RUN TEXMFVAR=/opt/texmf-var TEXMFCACHE=/opt/texmf-var luaotfload-tool --update --quiet \
    && chmod -R a+rX /opt/texmf-var

COPY requirements.txt /opt/requirements.txt
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /opt/requirements.txt

# Execute-only, so documents cannot read the service's environment: see
# _require_private_environment in handler.py. Root would bypass it; Lambda never runs as
# root, and USER matches that elsewhere.
RUN cp --remove-destination "$(readlink -f /opt/venv/bin/python)" /opt/venv/bin/python \
    && chmod 0711 /opt/venv/bin/python

COPY python.sh /opt/python.sh
COPY nantex_service /opt/service/nantex_service
ENV PYTHONPATH=/opt/service PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/service
USER nobody

ENTRYPOINT ["/opt/python.sh", "-m", "awslambdaric"]
CMD ["nantex_service.handler.handler"]
