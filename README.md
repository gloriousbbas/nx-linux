# nx-linux: Siemens NX 2606 on Linux

Installs and runs Siemens NX 2606 (Designcenter) on Linux with its own patched build of Wine 11.23. You bring the ZIP with the NX installer and the address of a network licence server, `port@server`. Licence files (`.lic`) and other versions of NX do not work.

Your system's Wine is not touched. Siemens files and the licence check are not changed.

![NX 2606 on Kubuntu 26.04 with a planetary gearbox, an assembly of 24 parts](docs/nx.png)

> **Experimental.** Used on one PC with Kubuntu 26.04 and an NVIDIA graphics card. Also installed three times on a clean Ubuntu 26.04 in a virtual machine without a graphics card, where NX opened, turned and saved an assembly of 172 parts. Work on copies of your parts and keep backups.
>
> **Mostly written by AI.** An AI assistant (Claude) wrote most of this code, including most of the Wine patches. Wine does not accept such code, so none of it is sent there. Everything taken from other people is named in [NOTICE.md](NOTICE.md). The next section says what was tested and what was not.
>
> **Unofficial.** Not affiliated with or endorsed by Siemens. You need your own NX installer and a valid licence; neither is included, and Siemens no longer supports NX with a window on Linux. Check that your licence terms allow this use.

## What works

| Task | Result |
|---|---|
| Sketches, parts, assemblies, drawings | worked, also with parts made on Windows |
| Saving | worked, except that one supplier part with embedded spreadsheets cannot be saved under a new name; saving it in place works |
| STEP, Parasolid, DXF, 3D PDF, import of CATIA V5 | worked |
| Import of IGES | the surfaces do not always become a solid; the Sew command does that |
| Machining, thermal and flow solvers | worked |
| Nastran | worked, but waits a few seconds after each solve |
| Printing | worked with the included PDF printer; real printers are not tested |

"Worked" means that the examples on the test PC ran and their results looked right. Nobody has compared them with NX on Windows, so check important calculations and toolpaths yourself.

Not tested: other distributions and graphics cards, whole working days without a restart, Teamcenter, SpaceMouse, two monitors, acoustics, rotor dynamics, simulation of 3D printing, ship design.

If you try it on another computer, please [say how it went](https://github.com/gloriousbbas/nx-linux/issues/new?template=worked.md), also when everything worked.

## Requirements

- x86-64 processor with SSE4.2 (almost every one since 2011), OpenGL 4 graphics, at least 8 GB of memory (Siemens recommends 32)
- Free disk space: 40 GB for the preset `design`, up to 75 GB for `full`, plus 18 GB for the ZIP itself
- Ubuntu 26.04 or a relative. `start` installs the missing packages. Ubuntu 24.04 and Debian 13 have all of them too, but nobody has tried it there yet. On Fedora and Arch it only names them, you have to find the counterparts yourself
- Python 3.12 or newer. Tested with 3.14
- Linux 6.14 or newer for `ntsync`, which makes NX faster
- The address of your licence server. Whoever gave you NX knows it. On a Windows PC with NX it is in the environment variable `SPLM_LICENSE_SERVER`

## Install

Download "Source code (zip)" of the [latest release](https://github.com/gloriousbbas/nx-linux/releases/latest), unpack it and open a terminal in that folder. If your licence server is only reachable through a VPN, connect it first.

```bash
./nx-linux start
```

It asks for the ZIP, the licence server, the licence bundle (press Enter if you do not know it) and the modules, then for your password, and does everything else: system packages, Wine, the Microsoft components, NX, the menu entry and a short check. It downloads a finished Wine and checks its SHA-256. If there is none for this version of nx-linux, it compiles Wine, which can take an hour or more. If something interrupts it, run the same command again: it continues with the step that was not finished.

`start` shows the terms of [Microsoft Visual C++](https://visualstudio.microsoft.com/license-terms/), .NET Framework (`eula.rtf` inside its installer), [.NET](https://github.com/dotnet/core/blob/main/license-information-windows.md), [WebView2](https://developer.microsoft.com/en-us/microsoft-edge/webview2/) and [Siemens](https://www.siemens.com/sw-terms) and asks you to accept them. Microsoft allows .NET Framework only for people who have a Windows licence.

In the check at the end NX makes a block with rounded edges, compares its volume with the calculated one, makes a drawing, a PDF, a STEP and a Parasolid file, and opens the saved part again. It needs the licence server and does not show the window or the 3D view, so look at those yourself.

Afterwards NX is in your application menu and `.prt` files open with a double click. From the terminal: `./nx-linux run PART.prt`

| Preset | Contents |
|---|---|
| `design` | parts, assemblies, drawings, sheet metal, routing, composites, file exchange |
| `cam` | `design` and machining |
| `sim` | `design`, Simcenter 3D, Nastran, thermal and flow solvers |
| `standard` | what the installer selects by default, plus the solvers of `sim` and Model Based Part Manufacturing |
| `full` | everything, 44 GB |

<details><summary>The same steps one by one</summary>

```bash
./nx-linux doctor                              # shows what is missing
./nx-linux build                               # downloads Wine or compiles it
./nx-linux unpack INSTALLER.zip                # unpacks and checks every file
./nx-linux setup --accept-licenses             # .NET, Visual C++, WebView2 from the installer, fonts, PDF printer
./nx-linux license 29000@SERVER
./nx-linux install INSTALLER.zip --preset design --accept-licenses
./nx-linux try                                 # the check described above
./nx-linux integrate                           # menu entry, the command nx-linux, .prt files open with a double click
```

`--accept-licenses` means that you accept the terms above: Microsoft's in `setup`, those of Siemens in `install`.

</details>

### What it changes on your computer

- `~/.local/share/nx-linux`: Wine, NX with its settings, and the unpacked installer
- System packages and `/etc/modules-load.d/ntsync.conf`, which loads `ntsync` at every start. `start` shows this command before it asks for your password
- The menu entry, the file type `.prt` and the command `~/.local/bin/nx-linux`
- `NX-PDF` in your documents folder: what you print from NX

After the installation you can delete the ZIP. Keep the unpacked installer, `verify` and `add` need it.

`setup` turns off the update service of WebView2 inside this Wine, because it hangs there. WebView2 therefore gets no automatic security updates.

## If something is wrong

| Problem | What helps |
|---|---|
| NX seems to hang at its start picture | The first time NX asks behind it about the Product Excellence Program. Move the picture away or switch windows with Alt+Tab and answer |
| "There are no licenses available" | Check the VPN. Then File > Utilities > Select Bundles, choose your bundles and restart NX |
| Everything is tiny on a 4K screen | Choose the `High Definition` role |
| NX is frozen | `./nx-linux stop` closes it, unsaved work is lost |
| The check at the end failed | When the licence server is reachable: `./nx-linux try` |
| NX behaves strangely or does not start | `./nx-linux doctor` shows what is missing, `./nx-linux diagnose` reads the last logs, `./nx-linux verify` compares NX with the installer |

If you [report a problem](https://github.com/gloriousbbas/nx-linux/issues/new?template=problem.md), first remove your licence server and user name from logs and `config.json`. One person maintains this project, so answers can take a while.

## Other commands

| Command | What it does |
|---|---|
| `verify --repair` | restores damaged NX files from the installer and keeps the replaced ones in `backup` |
| `add FEATURE` | adds a module, for example `FEAT_NXTMG`, the thermal and flow solver |
| `license port@server` | sets another licence server |
| `env NAME=VALUE` | sets a variable for NX, for example `UGII_SITE_DIR=/path` |
| `build --compile` | compiles Wine on your computer instead of downloading it |
| `build --previous` | goes back to the Wine that was installed before the last build |

## Update

Close NX, download the new version and run `./nx-linux start` in its folder. If it needs a new Wine, it asks before it installs one. NX and your settings stay as they are. `./nx-linux --version` shows which version you have.

## Remove

Close NX first.

```bash
./nx-linux integrate --remove
./nx-linux stop
rm -rf ~/.local/share/nx-linux
```

The last command also deletes your NX settings and everything you saved inside that folder. The system packages, `/etc/modules-load.d/ntsync.conf` and your PDFs stay.

## What is in the box

- `nx-linux`, `nxmsi.py`: the program, including the check against the installer
- `build-wine.sh`, `patches/`: Wine 11.23 with fixes for NX. Each patch says what it changes and where it comes from
- `pack-wine.sh`, `wine-ready.txt`: the archives with the finished Wine and the list of them
- `dotnet-loader/`: a small `mscoree.dll` that starts the real .NET Framework instead of Mono
- `tests/`: `python3 -m unittest discover -s tests` runs without NX, `tests/wine/run.sh FOLDER` checks the patched Wine in that folder

## Licence and origins

MIT, except for `patches/`: they are LGPL-2.1-or-later like Wine, and nanosvg in there has the zlib licence. This project builds on Wine and on the work of others, all of them are named in [NOTICE.md](NOTICE.md).

Wine does not accept code written by AI, so please do not send these patches there.
