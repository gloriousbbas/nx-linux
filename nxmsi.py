"""Reads the NX installer (.msi) and compares installed files with it.

The Siemens installer keeps an MD5 for almost every file. Programs and libraries
have a digital signature instead, which contains a hash of the file.
"""
import hashlib
import mmap
import os
import shutil
import struct
import subprocess
import tempfile
import threading
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

Entry = namedtuple("Entry", "key path size md5 cab")
TABLES = ("_StringPool", "_StringData", "_Columns", "Feature", "FeatureComponents", "Component",
          "Directory", "File", "Media", "MsiFileHash", "Property", "Registry", "Environment")
# The installer itself changes these files after copying them, and NX changes the last two when it opens a simulation.
# There is nothing to compare their contents with, we only check that they exist.
CHANGED_LATER = {"ugii/ugii_env.master", "ugii/ugii_env.dat", "nxnastran/conf/nastran.rcf",
                 "simulation/report/commands/amsimreportcommandlibraryconfiguration.rbx",
                 "simulation/report/commands/msreportcommandlibraryconfiguration.rbx"}
STRING = 0x0800

SYSTEM_FOLDERS = ("AdminToolsFolder", "AppDataFolder", "CommonAppDataFolder", "CommonFiles64Folder", "CommonFilesFolder",
                  "DesktopFolder", "FontsFolder", "LocalAppDataFolder", "PersonalFolder", "ProgramFiles64Folder",
                  "ProgramFilesFolder", "ProgramMenuFolder", "StartMenuFolder", "StartupFolder", "System64Folder",
                  "SystemFolder", "TempFolder", "WindowsFolder")


class Msi:
    """The tables of an .msi. 7z unpacks the streams inside."""

    def __init__(self, path: Path):
        self.path = Path(path)
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["7z", "x", "-y", "-bso0", "-bsp0", f"-o{tmp}", str(path),
                            *(f"-i!!{t}" for t in TABLES)], check=True, stdout=subprocess.DEVNULL)
            self._raw = {t: (Path(tmp) / f"!{t}").read_bytes() for t in TABLES if (Path(tmp) / f"!{t}").exists()}
        self._strings()
        self._columns = {}
        for table, number, name, kind in self._rows("_Columns", [self._sw, 2, self._sw, 2]):
            self._columns.setdefault(self._text[table], {})[number - 0x8000] = (self._text[name], kind & 0x7FFF)

    def _strings(self):
        pool, data = self._raw["_StringPool"], self._raw["_StringData"]
        head, = struct.unpack_from("<I", pool)
        enc = "utf-8" if head & 0xFFFF == 65001 else "cp1252"
        self._sw = 3 if head & 0x80000000 else 2
        self._text, pos, i = [""], 0, 4
        while i < len(pool):
            size, refs = struct.unpack_from("<HH", pool, i)
            i += 4
            if size == 0 and refs:  # a string longer than 64 KB: the high part of its length is in refs
                size = refs << 16 | struct.unpack_from("<H", pool, i)[0]
                i += 4
            self._text.append(data[pos:pos + size].decode(enc, "replace"))
            pos += size

    def _rows(self, table, widths):
        raw = self._raw.get(table, b"")
        count, pos, columns = len(raw) // sum(widths), 0, []
        for w in widths:
            columns.append([int.from_bytes(raw[pos + k * w:pos + k * w + w], "little") for k in range(count)])
            pos += count * w
        return zip(*columns)

    def table(self, name):
        cols = [c for _, c in sorted(self._columns.get(name, {}).items())]
        if not cols:
            return
        widths = [self._sw if k & STRING else 2 if k & 0xFF <= 2 else 4 for _, k in cols]
        for row in self._rows(name, widths):
            yield {n: self._text[v] if k & STRING else None if v == 0 else v - (1 << (8 * w - 1))
                   for (n, k), v, w in zip(cols, row, widths)}

    def features(self) -> dict:
        return {f["Feature"]: f for f in self.table("Feature")}

    def product(self) -> tuple:
        """Code and full version of the product: an installed NX recognises its kit by them."""
        about = {p["Property"]: p["Value"] for p in self.table("Property")}
        return about.get("ProductCode", ""), about.get("ProductVersion", "")

    def settings(self, selection, installed=()) -> int:
        """How many registry entries and environment variables the installer adds for these features on top of the installed ones."""
        new, old = set(self.with_parents(selection)), set(self.with_parents(installed))
        links = list(self.table("FeatureComponents"))
        parts = {x["Component_"] for x in links if x["Feature_"] in new} - {x["Component_"] for x in links if x["Feature_"] in old}
        return sum(row["Component_"] in parts for t in ("Registry", "Environment") for row in self.table(t))

    def with_parents(self, selection) -> list:
        """Features together with their parents: Windows Installer skips a feature if its parent is not selected."""
        feats, chosen = self.features(), []
        for name in selection:
            while name and name not in chosen:
                chosen.append(name)
                name = feats[name]["Feature_Parent"]
        return chosen

    def entries(self, selection) -> list:
        """Files of the selected features with their paths inside the NX folder. selection: ["ALL"] or names."""
        if "ALL" in selection:
            chosen = {n for n, f in self.features().items() if (f["Level"] or 0) < 1000}
        else:
            chosen = set(self.with_parents(selection))
        parts = {x["Component_"] for x in self.table("FeatureComponents") if x["Feature_"] in chosen}
        dirs = {d["Directory"]: d for d in self.table("Directory")}
        # Windows Installer finds such folders by itself (C:\windows\Fonts and others), whatever the table says.
        known = {"INSTALLDIR": "", **dict.fromkeys(SYSTEM_FOLDERS)}

        def folder(name):
            if name not in known:
                d = dirs.get(name)
                parent = folder(d["Directory_Parent"]) if d and d["Directory_Parent"] not in ("", name) else None
                part = d["DefaultDir"].split(":")[0].split("|")[-1] if d else ""
                known[name] = None if parent is None else parent if part == "." else f"{parent}{part}/"
            return known[name]

        where = {c["Component"]: folder(c["Directory_"]) for c in self.table("Component")
                 if c["Component"] in parts and not c["Condition"]}
        md5 = {h["File_"]: struct.pack("<4i", *(h[f"HashPart{i}"] or 0 for i in range(1, 5)))
               for h in self.table("MsiFileHash")}
        cabs = sorted((x["LastSequence"], x["Cabinet"]) for x in self.table("Media"))
        out = {}
        for f in self.table("File"):
            base = where.get(f["Component_"])
            if base is not None:
                path = base + f["FileName"].split("|")[-1]
                cab = next(c for last, c in cabs if f["Sequence"] <= last)
                # A file can be listed in two features, the first one counts.
                out.setdefault(path.lower(), Entry(f["File"], path, f["FileSize"] or 0, md5.get(f["File"]), cab))
        return list(out.values())


def signature_ok(data):
    """True or False for a signed program, None if there is no signature or it is cut off."""
    if data[:2] != b"MZ":
        return None
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return None
    opt = pe + 24
    entry = opt + (144 if struct.unpack_from("<H", data, opt)[0] == 0x20B else 128)
    start, size = struct.unpack_from("<II", data, entry)
    if not start or not size or start + size > len(data):
        return None
    cert = data[start:start + size]
    for algo in (hashlib.sha512, hashlib.sha256, hashlib.sha384, hashlib.sha1):
        h = algo()
        with memoryview(data) as v:  # the hash leaves out the checksum and the signature itself
            for a, b in ((0, opt + 64), (opt + 68, entry), (entry + 8, start), (start + size, len(data))):
                h.update(v[a:b])
        if h.digest() in cert:
            return True
    return False


def content_ok(entry: Entry, data):
    if entry.md5:
        return hashlib.md5(data).digest() == entry.md5
    return signature_ok(data)


def file_state(entry: Entry, path: Path) -> str:
    """'ok', 'missing', 'bad' or 'unknown' (only the archive can tell)."""
    try:
        size = path.stat().st_size
    except OSError:
        return "missing"
    if size != entry.size:
        return "bad"
    if size == 0:
        return "ok"
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        ok = content_ok(entry, data)
    return {True: "ok", False: "bad", None: "unknown"}[ok]


class Tree:
    """The installation folder. Windows ignores the case of letters, Linux does not."""

    def __init__(self, root: Path):
        self.root = root
        self.lock = threading.RLock()
        self.real = {}
        for d, dirs, files in os.walk(root):
            rel = os.path.relpath(d, root)
            for n in dirs + files:
                p = n if rel == "." else f"{rel}/{n}"
                self.real[p.lower()] = p

    def path(self, rel: str) -> Path:
        """The real path of a file. For new folders remembers the first spelling."""
        with self.lock:
            hit = self.real.get(rel.lower())
            if hit is None:
                parent, _, name = rel.rpartition("/")
                hit = f"{self.path(parent).relative_to(self.root)}/{name}" if parent else name
                self.real[rel.lower()] = hit
            return self.root / hit


def verify(entries, root: Path, jobs=3) -> dict:
    """Returns {state: [Entry]} for everything that is not 'ok'."""
    tree, out = Tree(root), {}

    def state_of(e):
        path = tree.path(e.path)
        if e.path.lower() in CHANGED_LATER:
            return "ok" if path.is_file() else "missing"
        return file_state(e, path)

    with ThreadPoolExecutor(jobs) as pool:
        for e, state in zip(entries, pool.map(state_of, entries, chunksize=64)):
            if state != "ok":
                out.setdefault(state, []).append(e)
    return out


def settle(entries, root: Path, msi: Path, write=False, backup: Path = None, jobs=3) -> dict:
    """Compares files with the Siemens archives. With write=True puts the right copies in place and keeps the old ones in backup.

    Returns {"same": equal to the archive, "differs": different, "fixed": replaced, "failed": could not be unpacked}."""
    tree, by_cab, out = Tree(root), {}, {k: [] for k in ("same", "differs", "fixed", "failed")}
    for e in entries:
        by_cab.setdefault(e.cab, []).append(e)
    # Large archives first, so that the threads finish at about the same time.
    order = sorted(by_cab.items(), key=lambda x: -sum(e.size for e in x[1]))
    with ThreadPoolExecutor(jobs) as pool:
        for part in pool.map(lambda x: settle_cab(x[0], x[1], tree, msi, write, backup), order):
            for k, v in part.items():
                out[k] += v
    return out


def settle_cab(cab, group, tree, msi, write, backup) -> dict:
    out = {k: [] for k in ("same", "differs", "fixed", "failed")}

    def unpack(archive, folder, names) -> bool:
        """True if 7z found no errors."""
        listing.write_text("".join(f"{n}\n" for n in names), encoding="utf-8")
        return archive.is_file() and subprocess.run(["7z", "x", "-y", "-scsUTF-8", f"-o{folder}", str(archive), f"-i@{listing}"],
                                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

    with tempfile.TemporaryDirectory(dir=tree.root, prefix=".nx-linux-") as name:
        tmp = Path(name)
        listing, new, archive = tmp / "list.txt", tmp / "new", msi.parent / cab
        if cab.startswith("#"):  # the archive is inside the .msi itself
            unpack(msi, tmp / "msi", [cab[1:]])
            archive = tmp / "msi" / cab[1:]
        whole = unpack(archive, new, [e.key for e in group])
        for e in group:
            src, dst = new / e.key, tree.path(e.path)
            state = file_state(e, src)
            # Without an MD5 or a valid signature the archive's own checksums, which 7z tests, are the only proof.
            if state != "ok" and not (whole and not e.md5 and src.is_file() and src.stat().st_size == e.size):
                out["failed"].append(e)
            elif dst.is_file() and same(src, dst):
                out["same"].append(e)
            elif not write:
                out["differs"].append(e)
            else:
                if backup and dst.is_file():
                    (backup / e.path).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dst, backup / e.path)
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, dst)
                out["fixed"].append(e)
    return out


def same(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and equal(a, b)


def equal(a: Path, b: Path) -> bool:
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            p, q = x.read(1 << 20), y.read(1 << 20)
            if p != q:
                return False
            if not p:
                return True
