#!/usr/bin/env bash
# Install PyPy for the trainer without sudo (into ~/pypy by default) and print the interpreter's path last.
#
#     bash multiway-cfr/scripts/pypy-setup.sh            # -> /home/ubuntu/pypy/bin/pypy3
#
# The trainer is plain Python with no compiled dependencies, so PyPy runs it as it is; the package is found through
# PYTHONPATH=<repo>/multiway-cfr/src (scripts/exploit_unit.py --env). Checkpoints are the same pickles either way, so
# a seat can move between CPython and PyPy and back. On any failure it exits non-zero and nothing else changes:
# the trainer keeps running on CPython. PYPY_VERSION and PYPY_DIR override the defaults below.
set -euo pipefail
VERSION="${PYPY_VERSION:-pypy3.11-v7.3.20}"
DEST="${PYPY_DIR:-$HOME/pypy}"
case "$(uname -m)" in
  aarch64|arm64) ARCH=aarch64 ;;
  x86_64) ARCH=linux64 ;;
  *) echo "no PyPy build for $(uname -m); staying on CPython" >&2; exit 1 ;;
esac
if [ ! -x "$DEST/bin/pypy3" ]; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  url="https://downloads.python.org/pypy/$VERSION-$ARCH.tar.bz2"
  echo "downloading $url" >&2
  curl -fsSL "$url" -o "$tmp/pypy.tar.bz2"
  sha256sum "$tmp/pypy.tar.bz2" >&2
  mkdir -p "$tmp/x"
  tar xjf "$tmp/pypy.tar.bz2" -C "$tmp/x" --strip-components=1
  "$tmp/x/bin/pypy3" -c 'import sys; assert sys.version_info >= (3, 10), sys.version' >&2
  rm -rf "$DEST"
  mv "$tmp/x" "$DEST"
fi
"$DEST/bin/pypy3" -c 'import sys, array, lzma, gzip, multiprocessing; print(sys.version.split()[0], sys.implementation.name)' >&2
echo "$DEST/bin/pypy3"
