#!/usr/bin/env bash
# Builds Wine with the patches for NX.
# Usage: build-wine.sh NX_LINUX_FOLDER [JOBS]
# Result: FOLDER/wine.new, nx-linux build puts it in place of the old one. The system's Wine is not touched.
# build-wine.sh --tag: name of the build, it depends on the patches and settings.
# build-wine.sh FOLDER --source: only download and patch the source code. build-wine.sh --packages: the packages it needs.
set -euo pipefail

VERSION=11.23
URL=https://dl.winehq.org/wine/source/11.x/wine-$VERSION.tar.xz
# From https://dl.winehq.org/wine/source/11.x/sha512sums.asc
SHA512=1b90677301529e9c3f6c00b7b663a93b3399867500a8a7c230c02a2a333edf869a999d08e2db31fb38c70481c09ce0ef6c0683d6a9ecb5b9e8342b2b4bdad4f5
# Almost every processor newer than 2011 has x86-64-v2 (SSE4.2), so the result works on other PCs too.
# AVX must stay off in the Windows part: mingw does not align the stack for it, and programs crash.
# The .NET installers need the 32-bit part. --with-* stops configure if an important
# library is missing. NX does not need sound, scanners, cameras or video.
CONFIGURE=(
    --enable-archs=i386,x86_64 --disable-tests
    --with-x --with-opengl --with-vulkan --with-freetype --with-fontconfig --with-gnutls
    --with-dbus --with-cups --with-gssapi --with-krb5 --with-udev --with-mingw --with-gettext
    --with-xcomposite --with-xcursor --with-xfixes --with-xinerama --with-xinput --with-xinput2
    --with-xrandr --with-xrender --with-xshape --with-xshm --with-xxf86vm
    --without-alsa --without-capi --without-coreaudio --without-ffmpeg --without-gphoto
    --without-gstreamer --without-hwloc --without-netapi --without-opencl --without-oss
    --without-pcap --without-pcsclite --without-pulse --without-sane --without-sdl
    --without-usb --without-v4l2 --without-va --without-wayland
    CFLAGS="-O2 -march=x86-64-v2 -mtune=generic -pipe"
    x86_64_CFLAGS="-O2 -march=x86-64-v2 -mtune=generic -pipe"
    i386_CFLAGS="-O2 -pipe"
)
PACKAGES=(gcc make flex bison gettext patch curl xz-utils
    g++-mingw-w64-x86-64-win32 g++-mingw-w64-i686-win32
    libx11-dev libxext-dev libxrandr-dev libxrender-dev libxi-dev libxcursor-dev
    libxfixes-dev libxcomposite-dev libxinerama-dev libxxf86vm-dev libgl-dev libegl-dev
    libvulkan-dev libfreetype-dev libfontconfig-dev libgnutls28-dev libdbus-1-dev
    libudev-dev libcups2-dev libkrb5-dev)

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() { echo "Error: $1" >&2; exit 1; }

if [ "${1:-}" = --packages ]; then echo "${PACKAGES[@]}"; exit; fi
[ $# -ge 1 ] || die "name the nx-linux folder"

# Everything that ends up in the finished Wine is part of the name. A new name means that the build starts from clean code.
OWN=("$HERE"/patches/*.patch "$HERE"/patches/nanosvg/nanosvg{,rast}.h "$HERE"/dotnet-loader/{build.sh,exports.h,mscoree.c,mscoree.def} "$HERE/pdfprinter.c")
tag=$({ cat "${OWN[@]}"; echo "$VERSION ${CONFIGURE[*]}"; } | sha256sum | cut -c1-10)
if [ "$1" = --tag ]; then echo "$tag"; exit; fi
ROOT=$(mkdir -p "$1" && cd "$1" && pwd)

if dpkg-query -W dpkg >/dev/null 2>&1; then  # Fedora and Arch may have dpkg, but it knows no packages there
    missing=()
    for p in "${PACKAGES[@]}"; do
        dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q 'ok installed' || missing+=("$p")
    done
    [ ${#missing[@]} -eq 0 ] || die "packages are missing. Install them:
sudo apt install --no-install-recommends ${missing[*]}"
else
    echo "Warning: this is not Ubuntu or Debian, I did not check the packages. You need the counterparts of: ${PACKAGES[*]}"
fi

# The compiler needs up to 0.4 GB per job. Too many jobs would push the PC into swap.
if [ $# -ge 2 ] && [ "$2" != --source ]; then JOBS=$2; else
    free=$(awk '/MemAvailable/ {print int($2 / 400000)}' /proc/meminfo)
    JOBS=$(nproc); [ "$free" -ge "$JOBS" ] || JOBS=$((free > 1 ? free : 1))
fi

mkdir -p "$ROOT/src" "$ROOT/logs"
cd "$ROOT/src"
tarball=wine-$VERSION.tar.xz
sum_ok() { [ -f "$tarball" ] && echo "$SHA512  $tarball" | sha512sum --check --status; }
if ! sum_ok; then
    echo "Downloading Wine $VERSION (45 MB) from dl.winehq.org..."
    curl --fail --silent --show-error --location --proto '=https' --output "$tarball" "$URL"
    sum_ok || die "the checksum of $tarball does not match. Delete the file and repeat."
fi

src=wine-$VERSION-$tag
if [ ! -d "$src" ]; then
    echo "Unpacking and patching the source code..."
    rm -rf "$src.part"; mkdir "$src.part"
    tar -xf "$tarball" -C "$src.part" --strip-components=1
    for p in "$HERE"/patches/*.patch; do
        patch -d "$src.part" -p1 --forward --fuzz=0 --silent --no-backup-if-mismatch < "$p" || die "the patch $(basename "$p") does not apply"
        echo "  + $(basename "$p" .patch)"
    done
    cp "$HERE"/patches/nanosvg/nanosvg{,rast}.h "$src.part/dlls/d2d1/"
    mv "$src.part" "$src"
fi

if [ "${2:-}" = --source ]; then echo "The source code is ready: $ROOT/src/$src"; exit; fi

build=build-$tag
log=$ROOT/logs/build-$tag.log
mkdir -p "$build"
cd "$build"
if [ ! -f Makefile ]; then
    echo "Configuring the build. Log: $log"
    "../$src/configure" --prefix="$ROOT/wine" "${CONFIGURE[@]}" >"$log" 2>&1 ||
        { tail -n 15 "$log" >&2; rm -f Makefile; die "configure failed, the whole log: $log"; }
    grep -q '^CXX_PE_ARCHS *=.*i386.*x86_64' Makefile || die "no C++ compiler for the Windows part, log: $log"
    echo '#include <linux/ntsync.h>' | gcc -E -dM - 2>/dev/null | grep -q NTSYNC_IOC_EVENT_READ ||
        echo "Warning: there is no complete linux/ntsync.h (kernel 6.14 or newer), Wine is built without ntsync and NX will be slower."
fi

echo "Compiling with $JOBS jobs. This takes from ten minutes to more than an hour..."
# A percentage on the screen. With these settings Wine 11.23 compiles about 9500 files.
if [ -t 1 ]; then
    while sleep 5; do
        n=$(grep -cE '^([a-z0-9_]+-w64-mingw32-)?gcc ' "$log" || true)
        printf '\r  %d %% ' $((n < 9500 ? n / 95 : 99))
    done &
    percent=$!
    trap 'kill $percent 2>/dev/null || true; echo' EXIT
fi
if ! nice -n 10 make -j"$JOBS" >>"$log" 2>&1; then
    tail -n 200 "$log" | grep -E 'error:|Error [0-9]|Killed' | tail -n 15 >&2 || true
    die "the build failed, the whole log: $log
The same command continues where it stopped. If the memory ran out, use fewer jobs: ./nx-linux build --jobs 2"
fi
if [ -t 1 ]; then
    kill $percent 2>/dev/null || true
    trap - EXIT
    printf '\r  100 %%\n'
fi

stage=$ROOT/src/stage
rm -rf "$stage"
make install-lib DESTDIR="$stage" >>"$log" 2>&1 || die "could not copy the finished Wine, log: $log"
"$HERE/dotnet-loader/build.sh" "$stage$ROOT/wine/dotnet-loader" >>"$log" 2>&1 || die "the .NET loader was not built, log: $log"
mkdir -p "$stage$ROOT/wine/tools"
x86_64-w64-mingw32-gcc -O2 -s -municode -Wl,--no-insert-timestamp "$HERE/pdfprinter.c" -o "$stage$ROOT/wine/tools/pdfprinter.exe" -lwinspool \
    >>"$log" 2>&1 || die "the printer program was not built, log: $log"
echo "$tag" >"$stage$ROOT/wine/nx-linux-build"
"$stage$ROOT/wine/bin/wine" --version | grep -q "^wine-$VERSION" || die "the finished Wine does not start"
rm -rf "$ROOT/wine.new"
mv "$stage$ROOT/wine" "$ROOT/wine.new"
rm -rf "$stage"
