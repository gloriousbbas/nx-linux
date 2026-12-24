"""Fonts for NX: copies of the system's open fonts under the names that Windows programs look for.

NX reads the files straight from C:\\windows\\Fonts and WebView2 pages look for families by name, so font replacements in
Wine's settings do not help them. Only the names inside the copy change; author, trademark and licence stay as they were.
"""
import struct
import subprocess
from pathlib import Path

SANS = ("Liberation Sans", "Noto Sans", "DejaVu Sans")
SERIF = ("Liberation Serif", "Noto Serif", "DejaVu Serif")
MONO = ("Liberation Mono", "Noto Sans Mono", "DejaVu Sans Mono")
UI = ("Selawik", "Open Sans", "Noto Sans", *SANS)
STYLES = ("Regular", "Bold", "Italic", "Bold Italic")
BD, BZ = ("", "bd", "i", "bi"), ("", "b", "i", "z")
# Windows name -> file, file endings for the four styles, replacements (the first one found is used)
FAMILIES = {
    "Arial": ("arial", BD, SANS), "Arial Unicode MS": ("arialuni", BD[:1], SANS), "Times New Roman": ("times", BD, SERIF),
    "Courier New": ("cour", BD, MONO), "Segoe UI": ("segoeui", BZ, UI), "Segoe UI Semibold": ("seguisb", BZ[:1], ("Selawik Semibold", *UI)),
    "Segoe UI Light": ("segoeuil", BZ[:1], ("Selawik Light", *UI)), "Microsoft Sans Serif": ("micross", BZ[:1], SANS),
    "Calibri": ("calibri", BZ, ("Carlito", *UI)), "Cambria": ("cambria", BZ, ("Caladea", *SERIF)),
    "Verdana": ("verdana", BZ, ("DejaVu Sans", *SANS)), "Trebuchet MS": ("trebuc", BD, UI), "Georgia": ("georgia", BZ, ("Gelasio", *SERIF)),
    "Consolas": ("consola", BZ, ("DejaVu Sans Mono", *MONO)), "Lucida Console": ("lucon", BZ[:1], ("DejaVu Sans Mono", *MONO))}
MARK = "nx-linux"


def installed(family) -> dict:
    """Styles of a family installed in the system: {"Bold": path}."""
    try:
        out = subprocess.run(["fc-list", f"{family}:fontformat=TrueType:variable=false:index=0", "-f",
                              "%{weight}|%{slant}|%{width}|%{file}\n"], capture_output=True, text=True).stdout
    except FileNotFoundError:  # the package fontconfig is missing
        return {}
    found = {}
    for line in sorted(out.splitlines()):
        weight, slant, width, path = line.split("|", 3)
        if weight in ("80", "200") and width in ("", "100") and path.lower().endswith(".ttf"):
            style = ("Bold " if weight == "200" else "") + ("Italic" if slant != "0" else "")
            found.setdefault(style.strip() or "Regular", Path(path))
    return found


def checksum(data) -> int:
    data = data + b"\0" * (-len(data) % 4)
    return sum(struct.unpack(f">{len(data) // 4}L", data)) & 0xFFFFFFFF


def full_name(family, style) -> str:
    return family if style == "Regular" else f"{family} {style}"


def new_names(table, family, style) -> bytes:
    _, count, start = struct.unpack_from(">3H", table)
    records = [struct.unpack_from(">6H", table, 6 + 12 * i) for i in range(count)]
    text = {r[3]: table[start + r[5]:start + r[5] + r[4]].decode("utf-16-be") for r in records if r[0] == 3}
    full = full_name(family, style)
    text.update({1: family, 2: style, 3: f"{MARK}: {full}", 4: full, 6: full.replace(" ", "") if style == "Regular"
                 else f"{family}-{style}".replace(" ", ""), 10: f"{MARK}: replaces {family}, made from {text.get(4, '')}. {text.get(10, '')}"})
    keep = sorted(n for n in text if n < 16 or n == 19 or n > 25)
    head, body = b"", b""
    for name in keep:
        data = text[name].encode("utf-16-be")
        head += struct.pack(">6H", 3, 1, 0x409, name, len(data), len(body))
        body += data
    return struct.pack(">3H", 0, len(keep), 6 + len(head)) + head + body


def rename(data, family, style) -> bytes:
    """The same font with another family name. The DSIG signature does not fit the new name and is removed."""
    count = struct.unpack_from(">H", data, 4)[0]
    tables = {}
    for i in range(count):
        tag, _, offset, size = struct.unpack_from(">4s3L", data, 12 + 16 * i)
        if tag != b"DSIG":
            tables[tag] = data[offset:offset + size]
    tables[b"name"] = new_names(tables[b"name"], family, style)
    tables[b"head"] = tables[b"head"][:8] + b"\0" * 4 + tables[b"head"][12:]
    power = len(tables).bit_length() - 1
    head = data[:4] + struct.pack(">4H", len(tables), 16 << power, power, 16 * len(tables) - (16 << power))
    body, offset = b"", 12 + 16 * len(tables)
    for tag, table in sorted(tables.items()):
        head += struct.pack(">4s3L", tag, checksum(table), offset + len(body), len(table))
        body += table + b"\0" * (-len(table) % 4)
    font = bytearray(head + body)
    position = next(o for t, _, o, _ in (struct.unpack_from(">4s3L", font, 12 + 16 * i) for i in range(len(tables))) if t == b"head")
    struct.pack_into(">L", font, position + 8, (0xB1B0AFBA - checksum(bytes(font))) & 0xFFFFFFFF)
    return bytes(font)


def ours(path) -> bool:
    return f"{MARK}: ".encode("utf-16-be") in path.read_bytes()


def install(folder: Path) -> dict:
    """Puts the replacements into the font folder. Leaves other files alone, for example real Windows fonts.

    Returns {full name: (file name, font it was made from)}: these names have to go into the registry,
    otherwise DirectWrite and the built-in browser do not see the fonts."""
    folder.mkdir(parents=True, exist_ok=True)
    have, sources, result = {p.name.lower(): p for p in folder.iterdir()}, {}, {}
    for family, (name, endings, candidates) in FAMILIES.items():
        for source in candidates:
            if source not in sources:
                sources[source] = installed(source)
            if "Regular" in sources[source]:
                break
        else:
            continue
        for ending, style in zip(endings, STYLES):
            path = have.get(f"{name}{ending}.ttf", folder / f"{name}{ending}.ttf")
            if style in sources[source] and not (path.exists() and not ours(path)):
                part = path.with_name(path.name + ".part")  # a half-written file would later be taken for a real Windows font
                part.write_bytes(rename(sources[source][style].read_bytes(), family, style))
                part.replace(path)
                result[full_name(family, style)] = path.name, source
    return result
