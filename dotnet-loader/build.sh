#!/usr/bin/env bash
# Builds the .NET loader. Usage: build.sh FOLDER
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p "$1/system32" "$1/syswow64"
flags=(-O2 -Wall -shared -nostartfiles -s -Wl,--kill-at,--enable-stdcall-fixup,--no-insert-timestamp mscoree.c mscoree.def)
x86_64-w64-mingw32-gcc -Wl,-e,DllMain -o "$1/system32/mscoree.dll" "${flags[@]}"
i686-w64-mingw32-gcc -Wl,-e,_DllMain@12 -o "$1/syswow64/mscoree.dll" "${flags[@]}"
