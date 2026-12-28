#!/bin/sh
# try the extension with a real zunk and real editors, in a home of their own
#
#   test/verify.sh
#
# ZUNK_BIN and MIDE_BIN name the programs when they are not on the path. it needs python3 and no model,
# and stops before it sends anything when an editor that is not its own can be reached.
set -eu

zunk=${ZUNK_BIN:-$(command -v zunk)} || { echo "error: zunk is not on the path. set ZUNK_BIN" >&2; exit 1; }
mide=${MIDE_BIN:-$(command -v mide)} || { echo "error: mide is not on the path. set MIDE_BIN" >&2; exit 1; }

exec python3 "$(dirname "$0")/verify.py" "$zunk" "$mide"
