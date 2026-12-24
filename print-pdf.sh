#!/bin/sh
# The printer "PDF": a print job from NX (PostScript on standard input) becomes a PDF file in the documents folder.
dir=$(xdg-user-dir DOCUMENTS 2>/dev/null) || dir=
dir=${dir:-$HOME}/NX-PDF
mkdir -p "$dir" && tmp=$(mktemp "$dir/.nx-XXXXXX") || exit 1
fail() {
    rm -f "$tmp"
    notify-send -a NX "No PDF was made" "$1" 2>/dev/null || true
    exit 1
}
gs -q -dSAFER -dBATCH -dNOPAUSE -sDEVICE=pdfwrite -sOutputFile="$tmp" - >/dev/null 2>&1 && [ -s "$tmp" ] ||
    fail "The print job cannot be read, or ghostscript is not installed"
name="$dir/NX $(date '+%Y-%m-%d %H-%M-%S')"
out=$name.pdf n=2
# noclobber takes the name at once, so two jobs at the same time do not overwrite each other
until (set -C; : >"$out") 2>/dev/null; do
    [ $n -le 100 ] || fail "There is no free file name in $dir"
    out="$name ($n).pdf" n=$((n + 1))
done
chmod "$(printf %o $((0666 & ~$(umask))))" "$tmp"  # mktemp makes files that only the owner can read
mv "$tmp" "$out" || { rm -f "$out"; fail "The file could not be saved in $dir"; }
notify-send -a NX PDF "$out" 2>/dev/null || true
