"""Tests of nx-linux without the real Wine: a small script stands in for it.

Run: python3 -m unittest discover -s tests
"""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import struct
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader("nx_linux", str(HERE / "nx-linux"))
nx = importlib.util.module_from_spec(importlib.util.spec_from_loader("nx_linux", loader))
loader.exec_module(nx)
nxmsi, fontalias = nx.nxmsi, nx.fontalias

VC = "concrt140 msvcp140 msvcp140_1 msvcp140_2 msvcp140_atomic_wait msvcp140_codecvt_ids vcamp140 vccorlib140 vcomp140 vcruntime140 vcruntime140_1"
FAKE_WINE = r'''#!/bin/bash
echo "$WINEDLLOVERRIDES | $*" >> "$NX_LINUX_HOME/calls.txt"
c="$WINEPREFIX/drive_c"
case "$1" in
  wineboot) mkdir -p "$c/windows/"{system32,syswow64}; echo builtin > "$c/windows/system32/mscoree.dll"; touch "$WINEPREFIX/system.reg"
            for n in msvcp140 msvcp140_2 vcruntime140_1; do echo "MZ Wine builtin DLL" > "$c/windows/system32/$n.dll"; done ;;
  # Like the real one: leaves files alone that are already there.
  *VC_redist.x64.exe) [ "${FAKE_VC:-/install}" = "$2" ] && for n in ''' + VC + r'''; do
            [ -e "$c/windows/system32/$n.dll" ] || echo Microsoft > "$c/windows/system32/$n.dll"; done ;;
  *windowsdesktop-runtime*) [ "$FAKE_BROKEN" = desktop ] || mkdir -p "$c/Program Files/dotnet/shared/Microsoft.WindowsDesktop.App/10.0.7" ;;
  *aspnetcore-runtime*) mkdir -p "$c/Program Files/dotnet/shared/Microsoft.AspNetCore.App/10.0.7" ;;
  *MicrosoftEdge*) d="$c/Program Files (x86)/Microsoft/EdgeWebView/Application/1.0"; mkdir -p "$d"; touch "$d/msedgewebview2.exe" ;;
  *csc.exe) ;;
  *run_journal.exe) printf '%s' "$FAKE_RESULT" > result.txt; exit ${FAKE_TRY:-0} ;;
  *nx-linux-check*) exit ${FAKE_CLR:-48} ;;
  *ugraf.exe) d="$c/users/me/AppData/Local/Temp"; mkdir -p "$d"; printf "${FAKE_SYSLOG-End of session\n}" > "$d/me1234.syslog"; exit ${FAKE_NX_CODE:-0} ;;
  reg) case "$2 $3" in
         *"Installed Applications") echo "    Unigraphics V2606    REG_SZ    ${FAKE_NX_KEY-C:\Siemens\NX2606\NXBIN\ugraf.exe}" ;;
         query*) echo "    Release    REG_DWORD    0x${FAKE_RELEASE:-80ff4}" ;;
       esac ;;
  msiexec) [ -z "$FAKE_MSI_STOP" ] || exit 1
           d="$c/Siemens/NX2606"; mkdir -p "$d/nxbin" "$d/UGII"
           echo program > "$d/nxbin/ugraf.exe"; echo wrapper > "$d/UGII/ugraf.exe"; echo text > "$d/nxbin/notes.txt"
           printf '%s\n' '[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{AB-1}] 17' '"DisplayVersion"="26.06.1"' '' '[Software\\Other] 1' >> "$WINEPREFIX/system.reg"
           exit 194 ;;
esac
exit 0
'''
KIT = ("SiemensDesigncenter.msi", "SiemensDesigncenterMapped.msi", "VC_redist.x64.exe", "ndp48-x86-x64-allos-enu.exe",
       "windowsdesktop-runtime-10.0.7-win-x64.exe", "aspnetcore-runtime-10.0.7-win-x64.exe",
       "MicrosoftEdgeWebView2RuntimeInstallerX64.exe")


def entry(path, data, hashed=True, cab="A.cab"):
    return nxmsi.Entry(path.replace("/", "_"), path, len(data), hashlib.md5(data).digest() if hashed else None, cab)


def archive(path, files):
    # 7z recognises an archive by its contents, so a zip can stand in for a .cab.
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as f:
        for name, data in files.items():
            f.writestr(name.replace("/", "_"), data)


NX_FILES = {"NXBIN/ugraf.exe": b"program\n", "UGII/ugraf.exe": b"wrapper\n", "NXBIN/notes.txt": b"text\n"}
TMG = {"SIMULATION/tmg.exe": b"solver\n"}


class Base(unittest.TestCase):
    def setUp(self):
        # Not /tmp: it is sometimes in memory, and reading from the disk is what we test.
        root = Path.home() / ".cache"
        root.mkdir(exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="nx-linux-test-", dir=root))
        self.addCleanup(shutil.rmtree, self.dir)
        patch = mock.patch.dict(os.environ, NX_LINUX_HOME=str(self.dir / "home"))
        patch.start()
        self.addCleanup(patch.stop)

    def run_nx(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = nx.main([str(a) for a in args])
        return code, out.getvalue() + err.getvalue()

    def kit_zip(self):
        z = self.dir / "kit.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
            for n in KIT:
                f.writestr(f"NX/designcenter/{n}", n * 40000)
            f.writestr("NX/empty.txt", b"")
            for name, files in (("A.cab", NX_FILES), ("B.cab", TMG)):
                archive(self.dir / name, files)
                f.write(self.dir / name, f"NX/designcenter/{name}")
        return z


class Unpack(Base):
    def test_round_trip_and_flipped_bit(self):
        self.assertEqual(self.run_nx("unpack", self.kit_zip())[0], 0)
        root = self.dir / "home/kit/kit"
        self.assertEqual(nx.verify_tree(root), [])
        f = root / "NX/designcenter" / KIT[0]
        data = bytearray(f.read_bytes())
        data[1000] ^= 1
        f.write_bytes(data)
        code, text = self.run_nx("verify")
        self.assertEqual(code, 1)
        self.assertIn(KIT[0], text)

    def test_full_disk_and_damaged_archive(self):
        z = self.kit_zip()
        with mock.patch.object(nx.shutil, "copyfileobj", side_effect=OSError(28, "No space left on device")):
            self.assertIn("No space left", self.run_nx("unpack", z)[1])
        data = bytearray(z.read_bytes())
        data[len(data) // 2] ^= 1
        z.write_bytes(data)
        self.assertEqual(self.run_nx("unpack", z)[0], 1)
        self.assertFalse((self.dir / "home/kit/kit").exists())

    def test_path_outside_is_refused(self):
        for name in ("../x.msi", "/etc/x.msi", "C:\\x.msi", "a\\..\\..\\x.msi"):
            z = self.dir / "evil.zip"
            with zipfile.ZipFile(z, "w") as f:
                f.writestr(name, b"x")
            self.assertEqual(self.run_nx("unpack", z)[0], 1, name)

    def test_cut_download(self):
        z = self.kit_zip()
        z.write_bytes(z.read_bytes()[:-500])
        self.assertIn("Download it again", self.run_nx("unpack", z)[1])


class License(Base):
    def test_addresses(self):
        self.assertEqual(nx.parse_license("29000@a.example;28000@b"), [("a.example", 29000), ("b", 28000)])
        for bad in ("", "a.example", "0@a", "70000@a", "29000@", "29000@a b", "29000@-a"):
            with self.assertRaises(nx.Problem, msg=bad):
                nx.parse_license(bad)


class Flow(Base):
    """setup, install and run in this order, with a stand-in for Wine."""

    def setUp(self):
        super().setUp()
        self.home = self.dir / "home"
        self.run_nx("unpack", self.kit_zip())
        (self.home / "wine/bin").mkdir(parents=True)
        for n, text in (("wine", FAKE_WINE), ("wineserver", "#!/bin/sh\nexit 0\n")):
            p = self.home / "wine/bin" / n
            p.write_text(text)
            p.chmod(0o755)
        (self.home / "wine/nx-linux-build").write_text(nx.wine_tag())
        (self.home / "wine/lib/wine/x86_64-unix").mkdir(parents=True)
        (self.home / "wine/lib/wine/x86_64-unix/ntdll.so").write_text("/dev/ntsync")
        for d in ("system32", "syswow64"):
            (self.home / "wine/dotnet-loader" / d).mkdir(parents=True)
            (self.home / "wine/dotnet-loader" / d / "mscoree.dll").write_text("loader")
        files = [entry(n, d, not n.endswith(".txt")) for n, d in NX_FILES.items()]
        more = [entry(n, d, cab="B.cab") for n, d in TMG.items()]
        fake = mock.Mock(path=self.home / "kit/kit/NX/designcenter" / KIT[0])
        fake.entries.side_effect = lambda names: (files if set(names) - {"FEAT_NXTMG"} else []) + (more if {"FEAT_NXTMG", "ALL"} & {*names} else [])
        fake.product.return_value = ("{AB-1}", "26.06.1")
        fake.settings.return_value = 0
        fake.features.return_value = {n: {} for p in (nx.REQUIRED, *nx.PRESETS.values()) for n in p}

        def opened(path):
            fake.path = Path(path)
            return fake
        p = mock.patch.object(nxmsi, "Msi", side_effect=opened)
        p.start()
        self.addCleanup(p.stop)
        fake.with_parents.side_effect = lambda names: [*names, "FEAT_PARENT"]
        self.msi = fake

    def calls(self):
        return (self.home / "calls.txt").read_text().splitlines()

    def ready(self, install=False):
        nx.save_config(license="29000@localhost")
        code, text = self.run_nx("setup", "--accept-licenses")
        self.assertEqual(code, 0, text)
        if install:
            code, text = self.run_nx("install", self.home / "kit/kit", "--accept-licenses")
            self.assertEqual(code, 0, text)
        self.nx = nx.prefix() / "drive_c/Siemens/NX2606"

    @contextlib.contextmanager
    def program(self, line=r"C:\Siemens\NX2606\NXBIN\ugraf.exe", **env):
        """A real program from our Wine folder with this command line."""
        exe = self.home / "wine/bin/loader"
        if not exe.exists():
            shutil.copy("/bin/bash", exe)
        p = subprocess.Popen([line, "-c", "echo; read"], executable=exe, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, **env})
        try:
            p.stdout.readline()
            yield p
        finally:
            p.stdin.close()
            p.stdout.close()
            p.wait()

    def test_setup_order_and_resume(self):
        self.assertEqual(self.run_nx("setup")[0], 1)  # installs nothing without consent to the terms
        self.assertFalse((self.home / "calls.txt").exists())
        with mock.patch.dict(os.environ, FAKE_RELEASE="100"):
            code, text = self.run_nx("setup", "--accept-licenses")
        self.assertEqual(code, 1)
        self.assertIn(".NET Framework 4.8 was not installed", text)
        self.assertEqual(nx.load_config()["setup"], ["prefix"])
        code, text = self.run_nx("setup", "--accept-licenses")
        self.assertEqual(code, 0, text)
        self.assertEqual(sum("wineboot" in c for c in self.calls()), 1)
        self.assertEqual(nx.load_config()["setup"], [k for k, _, _ in nx.SETUP])
        joined = "\n".join(self.calls())
        self.assertIn("reg import Z:", joined)
        self.assertEqual((nx.prefix() / ".update-timestamp").read_text(), "disable\n")
        self.assertLess(joined.rindex("win7\n"), joined.rindex("win11"))
        self.assertTrue(all("winemenubuilder.exe=d" in c for c in self.calls()))
        self.assertRegex(joined, r"reg add HKCU\\Software\\Wine\\DllOverrides /v winemenubuilder.exe /t REG_SZ /d  /f")
        self.assertLess(joined.index("VC_redist.x64.exe"), joined.index("/v vcruntime140 /t REG_SZ /d native,builtin"))

    def test_dotnet_that_does_not_start_is_an_error(self):
        with mock.patch.dict(os.environ, FAKE_CLR="5"):
            code, text = self.run_nx("setup", "--accept-licenses")
        self.assertEqual(code, 1)
        self.assertIn(".NET Framework 4.8 was not installed", text)
        self.assertEqual(self.run_nx("setup", "--accept-licenses")[0], 0)
        windows = nx.prefix() / "drive_c/windows"
        self.assertEqual({(windows / d / "mscoree.dll").read_text() for d in ("system32", "syswow64")}, {"loader"})
        self.assertFalse((nx.prefix() / "drive_c/nx-linux-check").exists())

    def test_hanging_installer_is_repeated(self):
        self.ready()
        real, limits = nx.subprocess.run, []

        def hang_once(cmd, **kw):
            if "MicrosoftEdgeWebView2" in str(cmd):
                limits.append(kw["timeout"])
                if len(limits) == 1:
                    raise nx.subprocess.TimeoutExpired(cmd, kw["timeout"])
            return real(cmd, **kw)

        with mock.patch.object(nx.subprocess, "run", hang_once), mock.patch.object(nx, "stop_wine") as stop:
            nx.setup_webview2({"webview2": self.dir / "MicrosoftEdgeWebView2RuntimeInstallerX64.exe"}, nx.new_log("t"))
        self.assertEqual(len(limits), 2)
        stop.assert_called_once()

    def test_microsoft_libraries_replace_the_ones_from_wine(self):
        """The installer leaves existing files alone, so Wine's libraries have to go before it runs."""
        self.ready()
        self.assertEqual(nx.wrong_vc(), [])
        # This is what an environment prepared by an earlier version of nx-linux looks like.
        bad = nx.prefix() / "drive_c/windows/system32/msvcp140.dll"
        bad.write_text("MZ Wine builtin DLL")
        self.assertIn("msvcp140.dll", self.run_nx("run")[1])
        for mode, code in (("none", 1), ("/repair", 0)):
            with mock.patch.dict(os.environ, FAKE_VC=mode):
                self.assertEqual(self.run_nx("setup", "--accept-licenses")[0], code, mode)
        self.assertEqual(bad.read_text(), "Microsoft\n")

    def test_installer_that_leaves_no_files_is_an_error(self):
        with mock.patch.dict(os.environ, FAKE_BROKEN="desktop"):
            code, text = self.run_nx("setup", "--accept-licenses")
        self.assertEqual(code, 1)
        self.assertIn("files are not there", text)
        self.assertNotIn("desktop", nx.load_config()["setup"])

    def test_finished_setup_touches_nothing(self):
        self.ready()
        before = self.calls()
        with self.program(), mock.patch.object(nx, "stop_wine") as stop:
            self.assertEqual(self.run_nx("setup", "--accept-licenses")[0], 0)
        stop.assert_not_called()
        self.assertEqual(self.calls(), before)

    def test_open_nx_is_protected(self):
        self.ready(install=True)
        nx.save_config(setup=nx.load_config()["setup"][:-1])
        before = self.calls()
        commands = (["setup", "--accept-licenses"], ["build"], ["install", self.home / "kit/kit", "--accept-licenses"], ["add", "FEAT_NXTMG"], ["verify", "--repair"])
        with self.program() as p:
            for cmd in commands:
                if cmd[0] == "install":
                    nx.save_config(setup=[k for k, _, _ in nx.SETUP])
                code, text = self.run_nx(*cmd)
                self.assertEqual(code, 1, cmd)
                self.assertIn("NX is open now (ugraf.exe)", text)
            self.assertIsNone(p.poll())
        self.assertEqual(self.calls(), before)
        with self.program(r"C:\windows\system32\services.exe"):
            nx.need_closed()  # Wine's services do not matter

    def test_two_changing_commands_do_not_overlap(self):
        self.ready(install=True)
        with nx.alone():
            self.assertIn("Another nx-linux command", self.run_nx("verify")[1])
        self.assertEqual(self.run_nx("verify")[0], 0)

    def test_nx_does_not_open_while_its_files_change(self):
        self.ready(install=True)
        for name in ("add", "install", "setup", "verify --repair"):
            with nx.alone(name):
                for command in ("run", "try"):
                    code, text = self.run_nx(command)
                    self.assertEqual(code, 1, name)
                    self.assertIn(f'"nx-linux {name}"', text)
        for name in ("build", "unpack", "verify"):
            with nx.alone(name):
                self.assertEqual(self.run_nx("run")[0], 0, name)
        self.assertEqual(self.run_nx("run")[0], 0)

    def test_fresh_build_starts_from_clean_code(self):
        src = self.home / "src"
        for d in ("build-1", "wine-11.23-1"):
            (src / d).mkdir(parents=True)
        (src / "wine-11.23.tar.xz").write_text("x")
        with mock.patch.object(nx.subprocess, "run", self.builder()):
            self.assertEqual(self.run_nx("build", "--fresh")[0], 0)
        self.assertNotIn("build-1", [p.name for p in src.iterdir()])
        self.assertTrue((src / "wine-11.23.tar.xz").exists())
        self.assertEqual((self.home / "wine/share").read_text(), "new")
        self.assertFalse((self.home / "wine.new").exists())

    def start(self, answers, *args, child=None, system="", card="OpenGL renderer string: test"):
        """nx-linux start with prepared answers. The steps run inside the test, sudo is not called."""
        env = {"XDG_DATA_HOME": str(self.dir / "data"), "FAKE_RESULT": "".join(f"ok   {n}: 1\n" for n in nx.TRY_STEPS) + "end\n"}
        self.steps, real = [], subprocess.run

        def step(argv):
            self.steps.append(argv[0])
            if argv[0] == "build":  # the tests do not need a real build
                (self.home / "wine/nx-linux-build").write_text(nx.wine_tag())
                return 0
            return (child or {}).get(argv[0], None) or nx.main(argv)

        def run(cmd, **kw):
            if cmd[0] == "sudo":
                self.steps.append(cmd)
                return mock.Mock(returncode=system == "fail")
            return real(cmd, **kw)
        with (mock.patch.dict(os.environ, env), mock.patch("builtins.input", side_effect=[*answers, EOFError]) as asked,
              mock.patch.object(nx, "child", step), mock.patch.object(nx, "graphics", lambda: card),
              mock.patch.object(nx.shutil, "which", lambda name, which=shutil.which: "glxinfo" if name == "glxinfo" else which(name)), mock.patch.object(nx, "system_command", lambda: system), mock.patch.object(nx.subprocess, "run", run)):
            result = self.run_nx("start", *args)
        self.asked = asked.call_count
        return result

    def test_start_does_everything(self):
        code, text = self.start(["29000@localhost", "y", "", "9", "2", "y"])  # the address does not answer, 9 is not in the list
        self.assertEqual(code, 0, text)
        self.assertEqual(self.steps, ["setup", "install", "integrate", "try"])
        self.assertEqual(nx.load_config()["features"], [*nx.REQUIRED, *nx.PRESETS["cam"]])
        self.assertNotIn("start", nx.load_config())
        self.assertIn("Select Bundles", text)
        self.assertIn("already installed", self.start([])[1])

    def test_start_asks_nothing_if_everything_is_given(self):
        z = shutil.copy(self.kit_zip(), self.dir / "other.zip")
        code, text = self.start([], z, "--license", "29000@localhost", "--bundle", "B", "--preset", "design", "--accept-licenses", system="true")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.steps, [["sudo", "sh", "-c", "true"], "unpack", "setup", "install", "integrate", "try"])
        self.assertEqual((self.asked, nx.load_config()["kit"]), (0, str(self.home / "kit/other")))

    def test_packages_come_before_the_first_look_into_the_installer(self):
        """On a new system 7z is one of these packages, and the installer cannot be read without it."""
        def check(*_):
            self.assertEqual(self.steps, [["sudo", "sh", "-c", "true"]])

        with mock.patch.object(nx, "check_before_start", side_effect=check) as checked:
            self.assertEqual(self.start(["29000@localhost", "y", "", "1", "y"], system="true")[0], 0)
        checked.assert_called_once()

    def test_wrong_answers_are_explained(self):
        """A wrong path is not a damaged archive, and a wrong number does not repeat the question without a word."""
        (self.dir / "folder").mkdir()
        shutil.rmtree(self.home / "kit")
        z = self.kit_zip()
        with mock.patch.dict(os.environ, HOME=str(self.dir)):  # otherwise it suggests a ZIP from the real download folder
            code, text = self.start(["", str(self.dir / "folder"), str(self.dir / "none.zip"), str(z), "29000@localhost", "y", "", "7", "1", "n"])
        self.assertEqual((code, self.steps), (0, []), text)
        for part in ("Give the path of the ZIP file.", "Is a directory", "No such file", "a number from 1 to 5", "Nothing was changed"):
            self.assertIn(part, text)
        self.assertNotIn("Download it again", text)
        self.assertNotIn("Download it again", self.run_nx("check", self.dir / "none.zip")[1])

    def test_damaged_installer_in_a_good_zip_does_not_stick(self):
        given = ("--license", "29000@localhost", "--preset", "design", "--accept-licenses")
        with mock.patch.object(nxmsi, "Msi", side_effect=subprocess.CalledProcessError(2, ["7z"])):
            code, text = self.start([], *given)
        self.assertEqual((code, self.steps), (1, []))
        self.assertIn("probably damaged", text)
        self.assertNotIn("start", nx.load_config())

    def test_start_continues_after_a_break(self):
        given = ("--license", "29000@localhost", "--preset", "design", "--accept-licenses")
        self.assertEqual(self.start([], *given, system="fail")[0], 1)
        code, text = self.start([], child={"install": 130})
        self.assertEqual((code, self.steps), (130, ["setup", "install"]))
        self.assertIn("To continue", text)
        self.assertEqual(self.start([], child={"install": 1})[0], 1)
        self.assertEqual(self.steps, ["install"])
        code, text = self.start([], child={"try": 1})  # there is no licence server, but NX is installed
        self.assertEqual((code, self.steps, self.asked), (1, ["install", "integrate", "try"], 0))
        self.assertIn("NX is installed, but the check failed", text)

    def test_start_does_not_get_stuck_on_old_answers(self):
        """After a failure new answers must help: another ZIP, another preset, more space."""
        given = ("--license", "29000@localhost", "--accept-licenses")
        with mock.patch.object(nx.shutil, "disk_usage", return_value=mock.Mock(free=1e9)):
            code, text = self.start([], "--preset", "full", *given)
            self.assertEqual((code, self.steps), (1, []))
            self.assertIn("smaller preset", text)
        code, text = self.start([], "--preset", "design", *given, card="")
        self.assertEqual((code, self.steps), (1, []))
        self.assertIn("no access to the screen", text)
        self.assertEqual(self.start(["1"], *given)[0], 0)  # it asks for the preset again
        self.assertEqual(nx.load_config()["features"], [*nx.REQUIRED, *nx.PRESETS["design"]])

    def test_start_asks_again_for_a_moved_zip(self):
        z = self.kit_zip()
        shutil.rmtree(self.home / "kit")
        self.assertEqual(self.start([], z, "--license", "29000@localhost", "--preset", "design", "--accept-licenses", system="fail")[0], 1)
        (self.dir / "moved").mkdir()
        z = z.rename(self.dir / "moved" / z.name)
        code, text = self.start([str(z)])
        self.assertEqual((code, self.steps[0]), (0, "unpack"), text)
        self.assertIn("The file is gone", text)

    def test_installed_nx_needs_no_space_again(self):
        self.ready(install=True)
        self.msi.entries.side_effect = lambda names: [mock.Mock(size=40e9)]
        with mock.patch.object(nx.shutil, "disk_usage", return_value=mock.Mock(free=3e9)), contextlib.redirect_stdout(io.StringIO()):
            nx.check_before_start(Path(), self.home / "kit/kit", "design")
            nx.save_config(installing={"features": []})
            with self.assertRaises(nx.Problem):
                nx.check_before_start(Path(), self.home / "kit/kit", "design")

    def test_start_updates_an_installed_nx(self):
        self.ready(install=True)
        (self.home / "wine/nx-linux-build").write_text("old")
        self.assertIn("another version", self.run_nx("doctor")[1])
        self.assertEqual((self.start(["n"])[0], self.steps), (0, ["integrate"]))
        self.assertEqual((self.start(["y"])[0], self.steps), (0, ["build"]))
        self.assertEqual((self.start([])[0], self.steps), (0, []))

    def test_start_says_what_it_does_not_use(self):
        self.ready(install=True)
        before = nx.load_config()
        text = self.start([], "--preset", "sim", "--license", "29001@localhost")[1]
        self.assertIn("does not use: --license, --preset.", text)
        self.assertEqual(nx.load_config(), before)
        self.assertNotIn("does not use", self.start([])[1])

    def test_older_folder_does_not_replace_a_newer_program(self):
        self.ready(install=True)
        self.start([])
        app = self.home / "app/nx-linux"
        app.write_text(re.sub(r'(?m)^VERSION = .*', 'VERSION = "0.10"', app.read_text()))
        self.assertGreater(nx.version_in(self.home / "app"), nx.version_in(nx.HERE))
        code, text = self.start([])
        self.assertEqual((code, self.steps), (1, []))
        self.assertIn("newer version", text)

    def test_failed_check_is_not_forgotten(self):
        self.ready(install=True)
        with mock.patch.dict(os.environ, FAKE_RESULT="FAIL model"):
            self.assertEqual(self.run_nx("try")[0], 1)
        self.assertIn("last check did not succeed", self.start([])[1])
        with mock.patch.dict(os.environ, FAKE_RESULT="".join(f"ok   {n}: 1\n" for n in nx.TRY_STEPS) + "end\n"):
            self.assertEqual(self.run_nx("try")[0], 0)
        self.assertNotIn("last check", self.start([])[1])

    def test_one_of_several_licence_servers_is_enough(self):
        nx.save_config(license="1@a;2@b")
        for answers, signs in (({"a"}, {"OK", "!"}), (set(), {"NO"}), ({"a", "b"}, {"OK"})):
            with mock.patch.object(nx, "server_error", lambda host, port: None if host in answers else "no connection"):
                rows = [row.split()[0] for row in self.run_nx("doctor")[1].splitlines() if row.endswith("Licence server")]
            self.assertEqual((len(rows), set(rows)), (2, signs))

    def test_doctor_does_not_show_the_licence_server(self):
        nx.save_config(license="29000@localhost;29001@localhost")
        text = self.run_nx("doctor")[1]
        self.assertIn("Licence server", text)
        self.assertNotIn("localhost", text)

    def test_start_changes_nothing_without_consent(self):
        given = ("--license", "29000@localhost", "--preset", "design")
        self.assertEqual(self.start(["n"], *given, system="true")[0], 0)
        self.assertEqual((self.steps, "start" in nx.load_config()), ([], False))
        self.assertIn("nobody to answer", self.start([], *given)[1])
        self.assertNotIn("license", nx.load_config())
        nx.save_config(license="1@old", bundle="OLD")
        before = nx.load_config()
        self.assertEqual(self.start(["n"], *given, "--bundle", "NEW")[0], 0)
        self.assertEqual(nx.load_config(), before)

    def test_another_server_does_not_inherit_the_bundle(self):
        with mock.patch.object(nx, "server_error", return_value=None):
            self.assertEqual(self.run_nx("license", "1@old", "--bundle", "OLD")[0], 0)
            self.assertEqual(self.run_nx("license", "1@old")[0], 0)
            self.assertEqual(nx.load_config()["bundle"], "OLD")
            self.assertIn("bundle OLD belongs", self.run_nx("license", "1@new")[1])
        self.assertEqual({"license": "1@new"}, {k: v for k, v in nx.load_config().items() if k in ("license", "bundle")})

    def test_other_archive_with_the_same_name(self):
        """The name of the ZIP says nothing about its contents: it must not lead to the folder of another archive."""
        z, kit = self.dir / "kit.zip", self.home / "kit/kit"
        self.assertEqual(nx.kit_path(z), kit)
        other = self.dir / "new/kit.zip"
        other.parent.mkdir()
        with zipfile.ZipFile(z) as a, zipfile.ZipFile(other, "w") as b:
            for name in a.namelist():
                b.writestr(name, a.read(name) + b"2")
        self.assertRegex(nx.kit_path(other).name, "^kit-[0-9a-f]{8}$")
        code, text = self.start([], other, "--license", "29000@localhost", "--preset", "design", "--accept-licenses")
        self.assertEqual((code, self.steps[0]), (0, "unpack"), text)
        self.assertEqual(nx.load_config()["kit"], str(nx.kit_path(other)))
        # The components of Microsoft come from the same archive as NX, whichever one was unpacked last.
        used = [c for c in self.calls() if "VC_redist" in c or "msiexec" in c]
        self.assertTrue(used and all(nx.kit_path(other).name in c for c in used if "VC_redist" in c), used)
        other.write_text("not a ZIP")
        self.assertIn("Download it again", self.run_nx("install", other, "--accept-licenses")[1])

    def test_only_the_tested_version_is_installed(self):
        self.msi.product.return_value = ("{AB-1}", "25.12.1")
        code, text = self.start([], "--license", "29000@localhost", "--preset", "design", "--accept-licenses")
        self.assertEqual((code, self.steps), (1, []))
        self.assertIn("version 25.12.1", text)
        self.ready()
        self.assertIn("version 25.12.1", self.run_nx("install", self.home / "kit/kit", "--accept-licenses")[1])

    def test_zip_can_be_dragged_into_the_terminal(self):
        z = self.dir / "a b.zip"
        shutil.copy(self.kit_zip(), z)
        self.enterContext(mock.patch.dict(os.environ))
        os.environ["HOME"] = str(self.dir)  # so that the real ZIP in the downloads folder is not found
        for text in (f"'{z}'", str(z).replace(" ", "\\ "), "file://" + str(z).replace(" ", "%20"), str(z)):
            with mock.patch("builtins.input", side_effect=["/no.zip", "", str(self.home / "wine/bin/wine"), text]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(nx.choose_zip(), z.resolve())

    def test_system_packages_are_installed_at_once(self):
        with (mock.patch.object(nx, "absent_packages", lambda names: [n for n in names if n in ("7zip", "gcc")]),
              mock.patch.object(nx, "ready_made", lambda: None)):
            self.assertIn("install -y --no-remove --no-install-recommends 7zip", nx.system_command())
            self.assertNotIn("gcc", nx.system_command())  # Wine is there, no compiler needed
            shutil.rmtree(self.home / "wine")
            self.assertIn(" 7zip gcc", nx.system_command())
        with mock.patch.object(nx, "absent_packages", lambda names: names), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertNotIn("apt-get", nx.system_command())
        self.assertIn("not Ubuntu", out.getvalue())

    def test_previous_wine_can_come_back(self):
        (self.home / "wine/share").write_text("old")
        self.assertEqual(self.run_nx("build", "--previous")[0], 1)
        with mock.patch.object(nx.subprocess, "run", self.builder()):
            self.assertEqual(self.run_nx("build", "--compile")[0], 0)
        for expected in ("old", "new"):
            self.assertEqual(self.run_nx("build", "--previous")[0], 0)
            self.assertEqual((self.home / "wine/share").read_text(), expected)
        self.assertEqual(sorted(p.name for p in self.home.glob("wine*")), ["wine", "wine.old"])

    def finished(self, tag=None, works=True) -> Path:
        """An archive like the ones that pack-wine.sh makes."""
        top = self.dir / "made/wine"
        (top / "bin").mkdir(parents=True, exist_ok=True)
        (top / "nx-linux-build").write_text((tag or nx.wine_tag()) + "\n")
        (top / "bin/wine").write_text(f"#!/bin/sh\nexit {0 if works else 1}\n")
        (top / "bin/wine").chmod(0o755)
        archive = self.dir / "made/wine.tar.xz"
        with tarfile.open(archive, "w:xz") as t:
            t.add(top, "wine")
        return archive

    def test_finished_wine(self):
        archive = self.finished()
        digest, here = hashlib.sha256(archive.read_bytes()).hexdigest(), self.home / "wine/bin/wine"
        with mock.patch.object(nx, "ready_made", lambda: (digest, archive.as_uri())), mock.patch.object(nx, "wine_ready", lambda: False):
            self.assertNotIn("gcc", nx.system_command())
            self.assertEqual(self.run_nx("build")[0], 0)
        self.assertEqual(here.read_text(), "#!/bin/sh\nexit 0\n")
        self.assertTrue(os.access(here, os.X_OK))
        here.write_text("mine")
        with mock.patch.object(nx, "ready_made", lambda: ("0" * 64, archive.as_uri())):
            self.assertIn("checksum of the downloaded Wine", self.run_nx("build")[1])
        with mock.patch.object(nx, "ready_made", lambda: (digest, archive.as_uri() + "x")):
            self.assertIn("could not be downloaded", self.run_nx("build")[1])
        self.assertIn("another version", self.run_nx("build", "--file", self.finished(tag="0" * 10))[1])
        self.assertEqual(here.read_text(), "mine")
        compiled = []
        with mock.patch.object(nx.subprocess, "run", self.starts_no_build(compiled)):
            self.assertEqual(self.run_nx("build", "--file", self.finished(works=False))[0], 7)
            self.assertEqual(self.run_nx("build", "--compile")[0], 7)
        self.assertEqual(len(compiled), 2)
        self.assertEqual(here.read_text(), "mine")
        self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith("tmp")], [])

    def test_finished_wine_that_does_not_start_is_not_offered_again(self):
        """Then the packages for compiling are needed, not the ones for the finished Wine."""
        rows = self.dir / "program/wine-ready.txt"
        shutil.copytree(nx.HERE, rows.parent, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.rmtree(self.home / "wine")
        with mock.patch.object(nx, "HERE", rows.parent), mock.patch.object(nx, "absent_packages", lambda names: [n for n in names if n != "dpkg"]):
            archive = self.finished(works=False)
            rows.write_text(f"{nx.wine_tag()} {hashlib.sha256(archive.read_bytes()).hexdigest()} {archive.as_uri()}\n")
            self.assertNotIn(" gcc ", nx.system_command())
            with mock.patch.object(nx.subprocess, "run", self.starts_no_build([])):
                self.assertEqual(self.run_nx("build")[0], 7)
            self.assertIn(" gcc ", nx.system_command())

    def test_name_of_the_build_covers_everything_in_it(self):
        program = self.dir / "program"
        shutil.copytree(nx.HERE, program, ignore=shutil.ignore_patterns("__pycache__"))
        with mock.patch.object(nx, "HERE", program):
            tags = [nx.wine_tag()]
            for name in ("patches/0001-user32-drawtext-wordbreak.patch", "patches/nanosvg/nanosvgrast.h", "dotnet-loader/mscoree.c", "dotnet-loader/build.sh",
                         "pdfprinter.c"):
                with open(program / name, "a") as f:
                    f.write("\n")
                tags.append(nx.wine_tag())
        self.assertEqual(len(set(tags)), 6, tags)

    def test_packed_sources_hold_nothing_private(self):
        program, root, out = self.dir / "program", self.dir / "build", self.dir / "out"
        shutil.copytree(nx.HERE, program, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("config.json", "part.prt", "install.log", "company.zip", "patches/part.prt", "patches/nanosvg/notes.txt", "dotnet-loader/a.dll"):
            (program / name).write_text("private")
        source = root / f"src/wine-11.23-{nx.wine_tag()}"
        (source / "dlls/d2d1").mkdir(parents=True)
        for name in ("AUTHORS", "COPYING.LIB", "LICENSE", "dlls/d2d1/nanosvg.h"):
            (source / name).write_text("text")
        (root / "wine").mkdir()
        (root / "wine/nx-linux-build").write_text(nx.wine_tag())
        pack = ["bash", str(program / "pack-wine.sh"), str(root), str(out)]
        done = subprocess.run(pack, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, "^[0-9a-f]{10} [0-9a-f]{64}\n$")
        with tarfile.open(next(out.glob("*-source.tar.xz"))) as t:
            self.assertTrue(all(m.isdir() or m.isreg() for m in t))
            names = {m.name.removeprefix("nx-linux/") for m in t if m.isreg() and m.name.startswith("nx-linux/")}
        self.assertEqual(names, {"build-wine.sh", "pack-wine.sh", "pdfprinter.c", "LICENSE", "NOTICE.md", "patches/nanosvg/nanosvg.h",
                                 "patches/nanosvg/nanosvgrast.h", "dotnet-loader/build.sh", "dotnet-loader/exports.h", "dotnet-loader/mscoree.c",
                                 "dotnet-loader/mscoree.def", *(f"patches/{p.name}" for p in (nx.HERE / "patches").glob("*.patch"))})
        with tarfile.open(next(p for p in out.iterdir() if "source" not in p.name)) as t:
            self.assertEqual({m.name for m in t if m.isreg()}, {"wine/nx-linux-build", *(f"wine/licences/{n}" for n in (
                "AUTHORS", "COPYING.LIB", "LICENSE", "NOTICE.md", "README", "nanosvg.txt", "nx-linux-MIT.txt"))})
        (root / "wine/nx-linux-build").write_text("other")
        self.assertEqual(subprocess.run(pack, capture_output=True).returncode, 1)

    def starts_no_build(self, seen):
        real = subprocess.run

        def run(cmd, **kw):
            if cmd[0] == "bash" and "--tag" not in cmd:
                seen.append(cmd)
                return subprocess.CompletedProcess(cmd, 7)
            return real(cmd, **kw)
        return run

    def builder(self):
        """A stand-in for build-wine.sh."""
        real, tag = subprocess.run, nx.wine_tag()

        def run(cmd, **kw):
            if cmd[0] != "bash" or "--tag" in cmd:
                return real(cmd, **kw)
            for name in (f"src/wine-11.23-{tag}", f"src/build-{tag}", "wine.new/bin", "wine.new/dotnet-loader/system32", "wine.new/dotnet-loader/syswow64"):
                (self.home / name).mkdir(parents=True, exist_ok=True)
            (self.home / "wine.new/bin/wine").write_text(FAKE_WINE)
            (self.home / "wine.new/bin/wine").chmod(0o755)
            (self.home / "wine.new/share").write_text("new")
            for d in ("system32", "syswow64"):
                (self.home / "wine.new/dotnet-loader" / d / "mscoree.dll").write_text("new loader")
            return mock.Mock(returncode=0)
        return run

    def test_new_wine_brings_its_own_loader_and_printer(self):
        self.ready()
        (self.home / "print-pdf").write_text("old")
        old = self.home / "src/build-0123456789"
        old.mkdir(parents=True)
        dlls = [nx.prefix() / "drive_c/windows" / d / "mscoree.dll" for d in ("system32", "syswow64")]
        with mock.patch.object(nx.subprocess, "run", self.builder()):
            self.assertEqual(self.run_nx("build", "--compile")[0], 0)
        self.assertEqual([d.read_text() for d in dlls], ["new loader"] * 2)
        self.assertEqual((self.home / "print-pdf").read_text(), (nx.HERE / "print-pdf.sh").read_text())
        self.assertIn("pdfprinter.exe", self.calls()[-1])
        self.assertFalse(old.exists())
        self.assertTrue((self.home / f"src/build-{nx.wine_tag()}").exists())
        self.assertEqual(self.run_nx("build", "--previous")[0], 0)
        self.assertEqual([d.read_text() for d in dlls], ["loader"] * 2)

    def test_run_needs_finished_setup(self):
        self.assertIn("nx-linux setup", self.run_nx("run")[1])

    def test_install_and_run(self):
        self.ready()
        kit = self.home / "kit/kit"
        self.assertEqual(self.run_nx("install", kit)[0], 1)
        code, text = self.run_nx("install", kit, "--preset", "sim", "--accept-licenses")
        self.assertEqual(code, 0, text)
        msi = next(c for c in self.calls() if "msiexec" in c)
        self.assertIn("SiemensDesigncenter.msi", msi)
        self.assertIn("FEAT_SIMULATION", msi)
        self.assertIn(",FEAT_PARENT ", msi)
        self.assertIn("FEAT_NXPLATFORM,FEAT_CORE,", msi)
        self.assertIn(" INSTALLLEVEL=999 ", msi)
        self.assertIn("LICENSESERVER=29000@localhost", msi)
        part = self.dir / "caf\u00e9 1.prt"
        part.write_text("x")
        with mock.patch.object(nx, "wait_for_nx", return_value=True):
            self.assertEqual(self.run_nx("run", part)[0], 0)
        with mock.patch.object(nx, "wait_for_nx", return_value=False):
            self.assertIn("did not appear", self.run_nx("run", part)[1])
        self.assertIn(r"\nxbin\ugs_router.exe -ug -use_file_dir Z:", self.calls()[-1])
        self.assertIn("caf\u00e9 1.prt", self.calls()[-1])
        self.assertEqual(self.run_nx("run")[0], 0)
        self.assertTrue(self.calls()[-1].endswith(r"\nxbin\ugraf.exe -nx"))

    def test_missing_registry_entry_is_an_error(self):
        self.ready()
        install = ("install", self.home / "kit/kit", "--features", "FEAT_DRAFTING", "--accept-licenses")
        with mock.patch.dict(os.environ, FAKE_NX_KEY=""):
            code, text = self.run_nx(*install)
        self.assertEqual(code, 1)
        self.assertIn("did not register NX", text)
        self.assertIn("FEAT_CORE,", next(c for c in self.calls() if "msiexec" in c))
        # A half-installed NX does not look finished, and the same command completes it without the installer.
        self.assertIn("not finished", self.run_nx("run")[1])
        self.assertIn("not finished", self.run_nx("verify")[1])
        self.assertEqual(self.run_nx(*install)[0], 0)
        self.assertEqual(sum("msiexec" in c for c in self.calls()), 1)
        self.assertEqual(self.run_nx("verify")[0], 0)

    def test_broken_installer_leaves_a_mark(self):
        self.ready()
        with mock.patch.dict(os.environ, FAKE_MSI_STOP="1"):
            self.assertEqual(self.run_nx("install", self.home / "kit/kit", "--accept-licenses")[0], 1)
        self.assertIn("installing", nx.load_config())
        self.assertNotIn("features", nx.load_config())
        self.assertEqual(self.run_nx("install", self.home / "kit/kit", "--accept-licenses")[0], 0)
        self.assertNotIn("installing", nx.load_config())

    def test_verify_only_reports(self):
        self.ready(install=True)
        mine, gone = self.nx / "nxbin/ugraf.exe", self.nx / "UGII/ugraf.exe"
        mine.write_text("my own")
        gone.unlink()
        (self.nx / "nxbin/notes.txt").write_text("TEXT\n")  # same size, the file has no MD5, only the archive shows the difference
        code, text = self.run_nx("verify")
        self.assertEqual(code, 1)
        self.assertIn("missing: UGII/ugraf.exe", text)
        self.assertIn("different: NXBIN/notes.txt", text)
        self.assertEqual(mine.read_text(), "my own")
        self.assertFalse(gone.exists())
        self.assertFalse((self.home / "backup").exists())
        code, text = self.run_nx("verify", "--repair")
        self.assertEqual(code, 0, text)
        self.assertEqual({n: (self.nx / n.replace("NXBIN", "nxbin")).read_bytes() for n in NX_FILES}, NX_FILES)
        saved = next((self.home / "backup").iterdir())
        self.assertEqual((saved / "NXBIN/ugraf.exe").read_text(), "my own")
        self.assertEqual(self.run_nx("verify")[0], 0)

    def test_right_kit_is_used(self):
        """A second, newer kit must not be used to repair an installed NX."""
        self.ready(install=True)
        self.assertEqual(nx.load_config()["kit"], str(self.home / "kit/kit"))
        z = self.dir / "zz-newer.zip"
        shutil.copy(self.dir / "kit.zip", z)
        self.assertEqual(self.run_nx("unpack", z)[0], 0)
        old, new = self.msi, mock.Mock()
        new.product.return_value = ("{AB-1}", "26.2")
        with mock.patch.object(nxmsi, "Msi", side_effect=lambda p: new if "zz-newer" in str(p) else old):
            self.assertIn("kit/kit\n", self.run_nx("verify")[1])
            nx.save_config(kit=None)  # the entry about the kit came later, without it the kit is recognised by its version
            self.assertIn("kit/kit\n", self.run_nx("verify")[1])
            self.assertEqual(nx.load_config()["kit"], str(self.home / "kit/kit"))
            self.assertIn("was not found", self.run_nx("verify", "--kit", self.home / "kit/zz-newer")[1])

    def test_try_reads_the_result(self):
        self.ready(install=True)
        good = "".join(f"ok   {n}: 1\n" for n in nx.TRY_STEPS)
        cases = ((good + "end\n", 0), ("FAIL new\nend\n", 1), (good, 1), ("", 1), ("end\n", 1), (good.replace("ok   pdf: 1\n", "") + "end\n", 1))
        for result, code in cases:
            with mock.patch.dict(os.environ, FAKE_RESULT=result):
                self.assertEqual(self.run_nx("try")[0], code, result)
        with mock.patch.dict(os.environ, FAKE_RESULT=good + "end\n", FAKE_TRY="5"):
            self.assertIn("did not close properly", self.run_nx("try")[1])

    def test_try_that_hangs_after_the_last_step_is_an_error(self):
        self.ready(install=True)

        def hang(cmd, **kw):
            (kw["cwd"] / "result.txt").write_text("".join(f"ok   {n}: 1\n" for n in nx.TRY_STEPS) + "end\n")
            raise subprocess.TimeoutExpired(cmd, 600)
        with mock.patch.object(nx.subprocess, "run", hang), mock.patch.object(nx, "nx_programs", return_value={}):
            self.assertEqual(self.run_nx("try")[0], 1)

    def test_hanging_try_stops_only_its_own_programs(self):
        self.ready(install=True)
        real = subprocess.run
        with self.program() as mine, contextlib.ExitStack() as stack:
            def hang(cmd, **kw):
                if "run_journal" in str(cmd):
                    self.own = stack.enter_context(self.program(NX_LINUX_TRY=kw["env"]["NX_LINUX_TRY"]))
                    raise subprocess.TimeoutExpired(cmd, 600)
                return real(cmd, **kw)
            with mock.patch.object(nx.subprocess, "run", hang), mock.patch.object(nx, "stop_wine") as stop:
                self.assertEqual(self.run_nx("try")[0], 1)
            stop.assert_not_called()
            self.assertEqual(self.own.wait(5), -9)
            self.assertIsNone(mine.poll())

    def test_menu_entry_does_not_need_this_folder(self):
        self.ready(install=True)
        with mock.patch.dict(os.environ, XDG_DATA_HOME=str(self.dir / "data")):
            self.assertEqual(self.run_nx("integrate")[0], 0)
        entry_text = (self.dir / "data/applications/nx-linux.desktop").read_text()
        self.assertIn(f'Exec=env "NX_LINUX_HOME={self.home}" "{self.home}/app/nx-linux" run --window %F', entry_text)
        self.assertTrue(os.access(self.home / "app/nx-linux", os.X_OK))

    def test_menu_entry_takes_only_the_program(self):
        self.ready(install=True)
        program = self.dir / "program"
        shutil.copytree(nx.HERE, program, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        for name in ("installer.zip", "part.prt", "patches/part.prt", "tests/nx/log.syslog"):
            (program / name).write_text("private")
        (program / "lost").symlink_to("/nowhere")
        with mock.patch.object(nx, "HERE", program), mock.patch.dict(os.environ, XDG_DATA_HOME=str(self.dir / "data")):
            self.assertEqual(self.run_nx("integrate")[0], 0)
        app = self.home / "app"
        names = {p.relative_to(app).as_posix() for p in app.rglob("*") if p.is_file()}
        self.assertEqual({p.as_posix() for p in nx.program_files(nx.HERE)}, names)
        self.assertFalse([n for n in names if "part" in n or "log" in n or n.endswith(".zip")])
        # The copy has to be complete: it starts, knows its Wine and has everything that goes into the source archive.
        self.assertIn("nx-linux", subprocess.run([app / "nx-linux", "--version"], capture_output=True, text=True).stdout)
        self.assertEqual(subprocess.run(["bash", app / "build-wine.sh", "--tag"], capture_output=True, text=True).stdout.strip(), nx.wine_tag())
        self.assertLessEqual({"pack-wine.sh", "pdfprinter.c", "LICENSE", "NOTICE.md", "tests/nx/check.py", "dotnet-loader/mscoree.def"}, names)

    def test_messages_name_a_command_that_exists(self):
        """Before integrate there is no command nx-linux, and afterwards it may belong to another copy of the program."""
        self.ready(install=True)
        program, bin_dir = self.dir / "program", self.dir / "bin"
        shutil.copytree(nx.HERE, program, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        bin_dir.mkdir()
        env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}

        def called(folder):
            return re.search(r"right: (\S+) ", subprocess.run([folder / "nx-linux"], capture_output=True, text=True, env=env).stdout.replace("with this:", "right:"))[1]
        self.assertEqual(called(program), "./nx-linux")
        (bin_dir / "nx-linux").symlink_to(program / "nx-linux")
        self.assertEqual(called(program), "nx-linux")
        self.assertEqual(called(nx.HERE), "./nx-linux")

    def test_command_for_the_terminal(self):
        self.ready(install=True)
        (self.dir / "data").mkdir()
        (self.dir / "data/nx-linux").symlink_to(self.home)
        command = self.dir / ".local/bin/nx-linux"
        with mock.patch.dict(os.environ, XDG_DATA_HOME=str(self.dir / "data"), HOME=str(self.dir), PATH="/usr/bin:/bin"):
            del os.environ["NX_LINUX_HOME"]
            code, text = self.run_nx("integrate")
            self.assertEqual(code, 0, text)
            self.assertIn("after you log in again", text)
            self.assertIn("nx-linux", subprocess.run([command, "--version"], capture_output=True, text=True).stdout)
            self.assertEqual(self.run_nx("integrate", "--remove")[0], 0)
            self.assertFalse(os.path.lexists(command))
            command.write_text("somebody else")
            self.assertEqual([self.run_nx("integrate")[0], self.run_nx("integrate", "--remove")[0]], [0, 0])
            self.assertEqual(command.read_text(), "somebody else")

    def test_errors_from_the_icon_get_a_window(self):
        with mock.patch.object(nx, "show_window") as window:
            self.assertEqual(self.run_nx("run")[0], 1)
            window.assert_not_called()
            self.assertEqual(self.run_nx("run", "--window")[0], 1)
            self.assertIn("nx-linux setup", window.call_args.args[0])

    def test_crash_is_reported(self):
        self.ready(install=True)
        self.assertEqual(self.run_nx("run")[0], 0)
        self.assertIn("NX closed normally", self.run_nx("diagnose")[1])
        log = "*** EXCEPTION: Error code 5 in line 1 of model.c\n*** EXCEPTION: Error code 3 in lmldr.c 29000@secret.example\n" \
              "fatal: no answer from server1.secret.example\nfatal: SERVER1 refused\n"
        nx.save_config(license="29000@server1.secret.example")
        with mock.patch.dict(os.environ, FAKE_SYSLOG=log):
            code, text = self.run_nx("run")
        self.assertEqual(code, 1)
        self.assertIn("closed with an error", text)
        text = self.run_nx("diagnose")[1]
        self.assertIn("model.c", text)
        self.assertNotIn("secret", text)

    def test_full_memory_is_named(self):
        self.ready(install=True)
        tools = self.dir / "journal"
        tools.mkdir()
        line = "Out of memory: Killed process 7431 ({}) total-vm:53417904kB, anon-rss:1606488kB"
        for victim, expected in (("ugraf.exe", True), ("firefox", False)):
            (tools / "journalctl").write_text(f"#!/bin/sh\necho '{line.format(victim)}'\n")
            (tools / "journalctl").chmod(0o755)
            with mock.patch.dict(os.environ, FAKE_SYSLOG="started\n", PATH=f"{tools}:{os.environ['PATH']}"):
                code, text = self.run_nx("run")
                self.assertEqual(code, 1)
                self.assertEqual("memory was full" in text, expected, text)
                self.assertEqual("memory was full" in self.run_nx("diagnose")[1], expected)

    def test_old_nx_logs_are_removed(self):
        self.ready(install=True)
        temp = nx.prefix() / "drive_c/users/me/AppData/Local/Temp"
        temp.mkdir(parents=True)
        for i in range(40):
            (temp / f"me{i:04}.syslog").write_text("*** system log created by me\nEnd of session" if i else "another program")
            os.utime(temp / f"me{i:04}.syslog", (i, i))
        (temp / "ugs_router1.syslog").touch()
        self.assertEqual(self.run_nx("run")[0], 0)
        left = sorted(p.name for p in temp.iterdir())
        self.assertEqual(len(left), 33)  # 30 old ones, a new one and two that are not ours
        self.assertEqual(left[:2], ["me0000.syslog", "me0010.syslog"])

    def test_ctrl_c_leaves_nx_open(self):
        self.ready(install=True)
        real = subprocess.Popen
        with mock.patch.object(nx.subprocess, "Popen", side_effect=real) as start:
            self.run_nx("run")
        self.assertTrue(start.call_args.kwargs["start_new_session"])
        with mock.patch.object(nx.subprocess, "Popen") as start:
            start.return_value.wait.side_effect = KeyboardInterrupt
            code, text = self.run_nx("run")
        self.assertEqual(code, 0)
        self.assertIn("keeps running", text)

    def test_own_variables_reach_nx(self):
        self.assertEqual(self.run_nx("env", "UGII_SITE_DIR=/team/site", "UGII_X=1", "UGII_Y=2", "UGII_Z=/a;/b;C:\\c")[0], 0)
        self.assertEqual(self.run_nx("env", "UGII_Y=")[0], 0)
        for bad in ("X", "WINEPREFIX=/x", "LD_PRELOAD=x", "a b=1"):
            self.assertEqual(self.run_nx("env", bad)[0], 1, bad)
        with mock.patch.dict(os.environ, UGII_BASE_DIR="/foreign", UGII_OTHER="foreign"):
            env = nx.nx_env()
        self.assertEqual((env["UGII_SITE_DIR"], env["UGII_X"], env["UGII_BASE_DIR"]), (r"Z:\team\site", "1", r"C:\Siemens\NX2606"))
        self.assertEqual(env["UGII_Z"], r"Z:\a;Z:\b;C:\c")
        self.assertFalse({"UGII_Y", "UGII_OTHER"} & env.keys())

    def test_add_does_not_take_everything(self):
        self.ready(install=True)
        before = nx.load_config()
        self.assertIn("--preset full", self.run_nx("add", "ALL")[1])
        self.assertFalse((self.nx / "SIMULATION/tmg.exe").exists())
        self.assertEqual(nx.load_config(), before)

    def test_add_feature_later(self):
        self.ready()
        self.assertEqual(self.run_nx("add", "FEAT_NXTMG")[0], 1)
        self.ready(install=True)
        before = nx.load_config()["features"]
        self.assertIn("FEAT_NOPE", self.run_nx("add", "FEAT_NOPE")[1])
        self.assertIn("already installed", self.run_nx("add", "FEAT_CORE")[1])
        cab = self.home / "kit/kit/NX/designcenter/B.cab"
        good = cab.read_bytes()
        cab.write_bytes(good[:-30] + bytes(30))
        code, text = self.run_nx("add", "FEAT_NXTMG")
        self.assertEqual(code, 1)
        self.assertIn("B.cab", text)
        self.assertEqual(nx.load_config()["features"], before)
        cab.write_bytes(good)
        sums = self.home / "kit/kit" / nx.SUMS
        listed = json.loads(sums.read_text())
        sums.write_text(json.dumps({k: v for k, v in listed.items() if not k.endswith("B.cab")}))
        self.assertIn("B.cab", self.run_nx("add", "FEAT_NXTMG")[1])  # nobody can tell whether this archive is right
        self.assertEqual(nx.load_config()["features"], before)
        sums.write_text(json.dumps(listed))
        (self.nx / "nxbin/ugraf.exe").write_text("my own")
        self.msi.settings.return_value = 7
        code, text = self.run_nx("add", "FEAT_NXTMG,FEAT_CORE")
        self.assertEqual(code, 0, text)
        self.assertIn("write 7 more settings", text)
        self.assertEqual((self.nx / "SIMULATION/tmg.exe").read_bytes(), b"solver\n")
        self.assertEqual((self.nx / "nxbin/ugraf.exe").read_text(), "my own")  # add leaves the rest alone
        self.assertEqual(nx.load_config()["features"], [*before, "FEAT_NXTMG"])

    def test_module_without_files(self):
        self.ready(install=True)
        before = nx.load_config()
        self.msi.settings.return_value = 3
        code, text = self.run_nx("add", "FEAT_CORE")
        self.assertEqual(code, 1)
        self.assertIn("only 3 settings", text)
        self.assertEqual(nx.load_config(), before)

    def test_nothing_to_compare_is_not_a_success(self):
        self.ready(install=True)
        self.msi.entries.side_effect = lambda names: []
        code, text = self.run_nx("verify")
        self.assertEqual(code, 1)
        self.assertNotIn("correct", text)

    def test_installing_again_keeps_changed_files(self):
        """The Siemens installer overwrites them, for example a tool library of the company."""
        self.ready(install=True)
        (self.nx / "UGII").mkdir(exist_ok=True)
        (self.nx / "UGII/ugii_env.dat").write_text("my settings")
        changed = next(n for n in NX_FILES if n.endswith(".txt"))
        next(p for p in self.nx.rglob("*") if p.relative_to(self.nx).as_posix().lower() == changed.lower()).write_text("my work")
        code, text = self.run_nx("install", self.home / "kit/kit", "--preset", "cam", "--accept-licenses")
        self.assertEqual(code, 0, text)
        kept = {p.name.lower(): p.read_text() for p in (self.home / "backup").rglob("*") if p.is_file()}
        self.assertEqual(kept, {changed.rpartition("/")[2].lower(): "my work", "ugii_env.dat": "my settings"})

    def test_folder_with_other_files_is_not_used(self):
        other = self.dir / "disk"
        (other / "src/wine-10.0-mine").mkdir(parents=True)
        with mock.patch.dict(os.environ, NX_LINUX_HOME=str(other)):
            for command in (["build"], ["integrate"], ["try"], ["start"]):
                code, text = self.run_nx(*command)
                self.assertEqual((code, "holds other files" in text), (1, True), text)
        self.assertEqual([p.name for p in other.rglob("*")], ["src", "wine-10.0-mine"])

    def test_neighbouring_folder_is_not_deleted(self):
        (self.dir / "nx.part").mkdir()
        self.assertEqual(self.run_nx("unpack", self.kit_zip(), "--to", self.dir / "nx")[0], 1)
        self.assertTrue((self.dir / "nx.part").exists())

    def test_start_refuses_root(self):
        with mock.patch.object(os, "geteuid", lambda: 0):
            self.assertIn("without sudo", self.start([])[1])

    def test_unknown_feature(self):
        self.ready()
        code, text = self.run_nx("install", self.home / "kit/kit", "--features", "FEAT_NOPE", "--accept-licenses")
        self.assertEqual(code, 1)
        self.assertIn("FEAT_NOPE", text)

    def test_damaged_microsoft_installer_does_not_run(self):
        (self.home / "kit/kit/NX/designcenter" / KIT[2]).write_text("broken")
        code, text = self.run_nx("setup", "--accept-licenses")
        self.assertEqual(code, 1)
        self.assertIn(KIT[2], text)
        self.assertFalse((self.home / "calls.txt").exists())

    def test_damaged_kit_stops_install(self):
        self.ready()
        (self.home / "kit/kit/NX/designcenter" / KIT[2]).write_text("broken")
        code, text = self.run_nx("install", self.home / "kit/kit", "--accept-licenses")
        self.assertEqual(code, 1)
        self.assertIn(KIT[2], text)
        self.assertFalse(any("msiexec" in c for c in self.calls()))


def tiny_font(names):
    """A file with two tables: enough to test the renaming."""
    records, text = b"", b""
    for number, value in names.items():
        data = value.encode("utf-16-be")
        records += struct.pack(">6H", 3, 1, 0x409, number, len(data), len(text))
        text += data
    tables = {b"head": bytes(range(54)), b"name": struct.pack(">3H", 0, len(names), 6 + len(records)) + records + text}
    out, body = struct.pack(">L4H", 0x10000, 2, 32, 1, 0), b""
    for tag, data in tables.items():
        out += struct.pack(">4s3L", tag, fontalias.checksum(data), 44 + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    return out + body


def font_names(data):
    for i in range(struct.unpack_from(">H", data, 4)[0]):
        tag, _, at, _ = struct.unpack_from(">4s3L", data, 12 + 16 * i)
        if tag == b"name":
            _, count, start = struct.unpack_from(">3H", data, at)
            rows = [struct.unpack_from(">6H", data, at + 6 + 12 * k) for k in range(count)]
            return {r[3]: data[at + start + r[5]:at + start + r[5] + r[4]].decode("utf-16-be") for r in rows}


class Fonts(Base):
    def test_only_names_change(self):
        font = fontalias.rename(tiny_font({1: "Free Sans", 2: "Bold", 4: "Free Sans Bold", 13: "OFL", 16: "Free"}), "Arial", "Bold")
        names = font_names(font)
        self.assertEqual((names[1], names[2], names[4], names[6], names[13]), ("Arial", "Bold", "Arial Bold", "Arial-Bold", "OFL"))
        self.assertIn("Free Sans Bold", names[10])
        self.assertNotIn(16, names)
        self.assertEqual(fontalias.checksum(font), 0xB1B0AFBA)

    def test_real_windows_fonts_stay(self):
        source = self.dir / "free.ttf"
        source.write_bytes(tiny_font({1: "Liberation Sans", 4: "Liberation Sans"}))
        folder = self.dir / "Fonts"
        folder.mkdir()
        (folder / "ARIAL.TTF").write_bytes(b"real")
        with mock.patch.object(fontalias, "installed", lambda f: {"Regular": source} if f == "Liberation Sans" else {}):
            made = fontalias.install(folder)
            fontalias.install(folder)  # the second time it replaces its own files
        self.assertEqual((folder / "ARIAL.TTF").read_bytes(), b"real")
        self.assertFalse((folder / "arial.ttf").exists())
        self.assertEqual(font_names((folder / "calibri.ttf").read_bytes())[1], "Calibri")
        self.assertNotIn("Times New Roman", made)
        self.assertEqual(made["Calibri"], ("calibri.ttf", "Liberation Sans"))


class Printer(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.tool("xdg-user-dir", f'echo "{self.dir}/My documents"')
        self.tool("notify-send", "exit 0")
        self.tool("gs", 'for a; do case $a in -sOutputFile=*) f=${a#*=};; esac; done; cat > "$f"')

    def tool(self, name, body):
        (self.bin / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (self.bin / name).chmod(0o755)

    def start(self, job):
        env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"}
        p = subprocess.Popen(["sh", str(nx.HERE / "print-pdf.sh")], stdin=subprocess.PIPE, env=env)
        p.stdin.write(job)
        p.stdin.close()
        return p

    def test_jobs_at_the_same_time_keep_their_files(self):
        jobs = [b"%d" % i for i in range(5)]
        self.assertEqual([p.wait() for p in [self.start(j) for j in jobs]], [0] * 5)
        files = list((self.dir / "My documents/NX-PDF").iterdir())
        self.assertEqual(sorted(f.read_bytes() for f in files), jobs)
        self.assertTrue(all(f.suffix == ".pdf" for f in files))

    def test_failed_job_leaves_nothing(self):
        out = self.dir / "My documents/NX-PDF"
        self.tool("mv", "exit 1")
        self.assertEqual(self.start(b"x").wait(), 1)
        self.assertEqual(list(out.iterdir()), [])
        self.tool("gs", "exit 1")
        self.assertEqual(self.start(b"x").wait(), 1)
        self.assertEqual(list(out.iterdir()), [])

    def test_old_files_are_never_replaced(self):
        out = self.dir / "My documents/NX-PDF"
        out.mkdir(parents=True)
        self.tool("date", "echo now")
        for n in range(1, 101):
            (out / (f"NX now ({n}).pdf" if n > 1 else "NX now.pdf")).write_text("old")
        self.assertEqual(self.start(b"new").wait(), 1)
        self.assertEqual([p.read_text() for p in out.iterdir()], ["old"] * 100)


class Msi(unittest.TestCase):
    def test_system_folders_are_not_inside_nx(self):
        """FontsFolder is listed inside the NX folder, but Windows Installer puts its files into C:\\windows\\Fonts."""
        tables = {
            "Feature": [{"Feature": "F", "Feature_Parent": "", "Level": 1}],
            "FeatureComponents": [{"Feature_": "F", "Component_": c} for c in "ab"],
            "Directory": [{"Directory": "FontsFolder", "Directory_Parent": "INSTALLDIR", "DefaultDir": "."},
                          {"Directory": "BIN", "Directory_Parent": "INSTALLDIR", "DefaultDir": "x|NXBIN"}],
            "Component": [{"Component": "a", "Directory_": "FontsFolder", "Condition": ""},
                          {"Component": "b", "Directory_": "BIN", "Condition": ""}],
            "File": [{"File": n, "Component_": c, "FileName": n, "FileSize": 1, "Sequence": 1} for n, c in (("x.ttf", "a"), ("y.dll", "b"))],
            "Media": [{"LastSequence": 1, "Cabinet": "c.cab"}], "MsiFileHash": []}
        msi = nxmsi.Msi.__new__(nxmsi.Msi)
        msi.table = lambda name: iter(tables[name])
        self.assertEqual([e.path for e in msi.entries(["F"])], ["NXBIN/y.dll"])
        tables["Feature"] += [{"Feature": "OPT", "Feature_Parent": "F", "Level": 1}, {"Feature": "DRAFT", "Feature_Parent": "OPT", "Level": 100}]
        self.assertEqual(msi.with_parents(["F", "DRAFT"]), ["F", "DRAFT", "OPT"])


class Tree(Base):
    def test_states_ignore_case(self):
        root = self.dir / "nx"
        (root / "NxBin").mkdir(parents=True)
        (root / "NxBin/a.dll").write_bytes(b"good")
        (root / "NxBin/b.dll").write_bytes(b"gooD")
        (root / "NxBin/c.txt").write_bytes(b"text")
        state = nxmsi.verify([entry("NXBIN/A.dll", b"good"), entry("nxbin/b.dll", b"good"),
                              entry("nxbin/c.txt", b"text", False), entry("nxbin/d.dll", b"x"),
                              entry("UGII/ugii_env.master", b"changed by setup")], root)
        self.assertEqual({k: [e.path for e in v] for k, v in state.items()},
                         {"bad": ["nxbin/b.dll"], "unknown": ["nxbin/c.txt"],
                          "missing": ["nxbin/d.dll", "UGII/ugii_env.master"]})

    def test_new_folders_keep_one_spelling(self):
        tree = nxmsi.Tree(self.dir)
        self.assertEqual(tree.path("NXBIN/a").parent, tree.path("nxbin/b").parent)



class Settle(Base):
    """Check and repair against the archive, also when the archive or the unpacker is wrong."""

    def setUp(self):
        super().setUp()
        self.root = self.dir / "nx"
        self.root.mkdir()
        self.file = self.root / "a.txt"
        self.msi = self.dir / "x.msi"
        self.entry = entry("a.txt", b"text\n", False)
        archive(self.dir / "A.cab", {"a.txt": b"text\n"})

    def settle(self, write=True):
        return {k: len(v) for k, v in nxmsi.settle([self.entry], self.root, self.msi, write, self.dir / "backup").items() if v}

    def test_wrong_file_without_md5(self):
        self.file.write_text("TEXT\n")
        self.assertEqual(self.settle(write=False), {"differs": 1})
        self.assertEqual(self.file.read_text(), "TEXT\n")
        self.assertEqual(self.settle(), {"fixed": 1})
        self.assertEqual(self.file.read_text(), "text\n")
        self.assertEqual((self.dir / "backup/a.txt").read_text(), "TEXT\n")
        self.assertEqual(self.settle(write=False), {"same": 1})

    def test_archive_with_a_wrong_size_repairs_nothing(self):
        """An earlier version unpacked such an archive twice, got the same rubbish and installed it."""
        for content in (b"", b"12345678"):
            archive(self.dir / "A.cab", {"a.txt": content})
            self.file.write_text("TEXT\n")
            self.assertEqual(self.settle(), {"failed": 1})
            self.assertEqual(self.file.read_text(), "TEXT\n")

    def test_error_of_7z_is_noticed(self):
        data = bytearray((self.dir / "A.cab").read_bytes())
        at = data.index(b"PK\1\2") + 16  # the checksum in the table of contents
        data[at] ^= 1
        (self.dir / "A.cab").write_bytes(data)
        self.assertEqual(self.settle(), {"failed": 1})
        (self.dir / "A.cab").unlink()
        self.assertEqual(self.settle(), {"failed": 1})
        self.assertFalse(self.file.exists())

    def test_no_folders_are_left(self):
        self.settle()
        self.assertEqual([p.name for p in self.root.iterdir()], ["a.txt"])


class Patches(unittest.TestCase):
    def test_no_patch_is_missing(self):
        names = sorted(p.name for p in (HERE / "patches").glob("*.patch"))
        self.assertEqual([n[:4] for n in names], [f"{i:04}" for i in range(1, len(names) + 1)])

    def test_finished_wine_comes_from_a_fixed_address(self):
        for row in (HERE / "wine-ready.txt").read_text().splitlines():
            if not row.startswith("#"):
                self.assertRegex(row, r"^[0-9a-f]{10} [0-9a-f]{64} https://github\.com/\S+\.tar\.xz$")

    def test_every_patch_names_its_origin_and_licence(self):
        for p in (HERE / "patches").glob("*.patch"):
            head = p.read_text().split("\n--- ")[0]
            self.assertRegex(head, r"(?s)^Subject: .+\nDate: .+LGPL-2\.1-or-later.+\n(From|Based on|Written for) ", p.name)


class Language(unittest.TestCase):
    def test_everything_is_in_english(self):
        for p in HERE.rglob("*"):
            if p.is_file() and p.suffix not in (".pyc", ".png") and ".git" not in p.parts and p.parent.name != "nanosvg":
                self.assertTrue(p.read_text(encoding="utf-8").isascii(), p)


class Diagnose(Base):
    def test_log(self):
        got = nx.diagnose("0024:err:seh:x bad\nwine: Call from 0 to unimplemented function httpapi.dll.Foo, aborting\n"
                          "0024:err:module:import_dll Library x.dll (which is needed by L\"y\") not found\n")
        self.assertEqual(got["Missing Windows functions"], [("httpapi.dll.Foo", 1)])
        self.assertEqual(got["Missing libraries"], [("x.dll", 1)])

    def test_config_survives(self):
        nx.save_config(a=1)
        nx.save_config(b=2)
        self.assertEqual(json.loads((nx.home() / "config.json").read_text()), {"a": 1, "b": 2})

    def test_damaged_config_is_explained(self):
        nx.save_config(a=1)
        (nx.home() / "config.json").write_text("{broken")
        code, text = self.run_nx("doctor")
        self.assertEqual(code, 1)
        self.assertIn("config.json cannot be read", text)
        self.assertEqual((nx.home() / "config.json").read_text(), "{broken")


if __name__ == "__main__":
    unittest.main()
