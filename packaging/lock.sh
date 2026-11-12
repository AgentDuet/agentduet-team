#!/bin/sh
# Resolve the Team build on Apple silicon.
set -eu
cd "$(dirname "$0")/.."
# RESOLVED FOR THIS MACHINE — run it on a Mac with Apple silicon — as pip does on the build runner.
# Not `--python-platform aarch64-apple-darwin`: uv then assumes macOS 13 and quietly prefers older
# wheels (onnxruntime 1.23 for the 1.30 b8 shipped, whose only Apple-silicon wheel needs 14), and
# this uv does not read MACOSX_DEPLOYMENT_TARGET when choosing. The floor is enforced on the built
# bundle instead (packaging/check-minos.py): a wheel needing a newer macOS fails the build by name.
[ "$(uname -s)-$(uname -m)" = "Darwin-arm64" ] || { echo "run this on a Mac with Apple silicon" >&2; exit 1; }
uv pip compile packaging/requirements.in -o requirements.txt \
  --python-version 3.12 \
  --prerelease if-necessary-or-explicit \
  --no-emit-package agentduet-team \
  --custom-compile-command "packaging/lock.sh" "$@"
# VERSIONS ALREADY IN requirements.txt ARE KEPT unless something forces a change, so one new
# dependency does not upgrade everything: `packaging/lock.sh --upgrade` takes every update,
# `--upgrade-package aiohttp` one.
