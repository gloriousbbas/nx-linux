#!/usr/bin/env bash
# Packs a Wine made by build-wine.sh for other PCs, together with the source code that its licence asks for.
# Usage: pack-wine.sh NX_LINUX_FOLDER OUTPUT_FOLDER
# The last line of the output belongs into wine-ready.txt, with the address where the archive can be downloaded.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$1" && pwd)
OUT=$(mkdir -p "$2" && cd "$2" && pwd)
tag=$(bash "$HERE/build-wine.sh" --tag)
wine=$ROOT/wine.new
[ -d "$wine" ] || wine=$ROOT/wine
[ "$(cat "$wine/nx-linux-build")" = "$tag" ] || { echo "Error: $wine belongs to another version of nx-linux" >&2; exit 1; }
version=$(sed -n 's/^VERSION=//p' "$HERE/build-wine.sh")
source=$ROOT/src/wine-$version-$tag
name=nx-linux-wine-$version-$tag

stage=$(mktemp -d "$OUT/pack.XXXX")
trap 'rm -rf "$stage"' EXIT
cp -a "$wine" "$stage/wine"
find "$stage/wine" -type f -exec sh -c 'for f; do head -c 4 "$f" | grep -q "ELF" && strip --strip-unneeded "$f"; done' sh {} + || true
mkdir -p "$stage/wine/licences"
cp "$source"/{AUTHORS,COPYING.LIB,LICENSE} "$stage/wine/licences/"
cp "$HERE/LICENSE" "$stage/wine/licences/nx-linux-MIT.txt"
cp "$HERE/NOTICE.md" "$stage/wine/licences/"
sed -n '1,/^ \*\//p' "$source/dlls/d2d1/nanosvg.h" >"$stage/wine/licences/nanosvg.txt"
cat >"$stage/wine/licences/README" <<EOF
Wine $version, changed for nx-linux. LGPL-2.1-or-later. This is not an official Wine release.
The complete source code with all changes and build scripts is in $name-source.tar.xz,
offered in the same place as this archive.
EOF

pack() { tar --sort=name --owner=0 --group=0 --numeric-owner --mtime='2026-01-01 UTC' -C "$1" -c "${@:3}" | xz -T0 -6 >"$2"; }
pack "$stage" "$OUT/$name.tar.xz" wine
ln -s "$source" "$stage/wine-source"
# Only these files: the folder may also hold your parts, logs or the address of your licence server.
mkdir "$stage/nx-linux"
(cd "$HERE" && cp --parents build-wine.sh pack-wine.sh pdfprinter.c LICENSE NOTICE.md patches/*.patch patches/nanosvg/nanosvg{,rast}.h \
    dotnet-loader/{build.sh,exports.h,mscoree.c,mscoree.def} "$stage/nx-linux")
pack "$stage" "$OUT/$name-source.tar.xz" --dereference wine-source nx-linux
echo "Note: the programs contain the name of the folder $ROOT, everybody who gets the archive can read it." >&2
echo "$tag $(sha256sum "$OUT/$name.tar.xz" | cut -d' ' -f1)"
