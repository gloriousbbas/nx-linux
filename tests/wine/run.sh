#!/usr/bin/env bash
# Builds the programs in this folder and runs them with the given Wine in a new environment, which is deleted afterwards.
# Run: tests/wine/run.sh ~/.local/share/nx-linux/wine   It needs the packages for building Wine and a display, xvfb-run is enough.
# gl.c and NetCheck.cs have to be started by hand: they need a graphics card and the real .NET Framework.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
wine=$(realpath "${1:?the folder of the Wine is missing}")/bin/wine
tmp=$(mktemp -d)
export WINEPREFIX=$tmp/prefix WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml="
trap '"${wine}server" -k || true; "${wine}server" -w; rm -rf "$tmp"' EXIT

x86_64-w64-mingw32-gcc -O1 -municode "$here/check.c" -o "$tmp/check.exe" -lhttpapi -lgdi32 -luser32 -lole32 -ld2d1 -lmsi -luuid
x86_64-w64-mingw32-g++ -O1 -municode -static "$here/drawing.cpp" -o "$tmp/drawing.exe" \
    -ld2d1 -lole32 -lwindowscodecs -lshlwapi -lgdi32 -luuid
cp "$here/cmd.bat" "$tmp"
cd "$tmp"
timeout 300 "$wine" wineboot -i
"${wine}server" -w  # until then the Windows services are locked
failed=0
for test in "check.exe" "drawing.exe" "cmd /c cmd.bat"; do
    echo "== $test"
    # shellcheck disable=SC2086
    timeout 300 "$wine" $test </dev/null | tr -d '\r' | tee out.txt || failed=1
    grep -q '^ok' out.txt && ! grep -q '^FAIL' out.txt || failed=1
done
exit $failed
