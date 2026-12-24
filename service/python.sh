#!/bin/sh
# The kernel hides an unreadable program's memory and environment only if whoever starts
# it could not read it either. A container runtime can; this shell cannot.
exec /opt/venv/bin/python "$@"
