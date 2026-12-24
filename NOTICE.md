# Licences and origins

| Part | Licence | Origin |
|---|---|---|
| Everything not listed below | MIT, see `LICENSE` | written for this project |
| `patches/*.patch` | LGPL-2.1-or-later, see `LICENSES/LGPL-2.1.txt` | changes to [Wine](https://www.winehq.org) |
| `patches/0003`: `d2d1svg.idl` and the object in `svg.c` | LGPL-2.1-or-later | the newer Wine source, Copyright 2025-2026 Jeff Smith |
| `patches/nanosvg` | zlib, see the top of each file | [nanosvg](https://github.com/memononen/nanosvg), Copyright 2013-14 Mikko Mononen, taken unchanged from the Debian package 0.0~git20251121.5cefd98. `nanosvgrast.h` there contains a change by FLTK, marked at its top |
| `patches/0001`, parts of `patches/0002` | MIT, see below | [wine4ug](https://github.com/V-Conet/wine4ug) by V-Conet, commit `60860955bc0a` |

wine4ug states the MIT licence in its README, without a copyright line or a text of its own. The text that applies to these parts is the one in `LICENSE`, with V-Conet as the copyright holder.

[solid-edge-wine-fixes](https://github.com/JustNotesa/solid-edge-wine-fixes) solved two of the same problems before, with other code. Nothing was copied from there.

Not included in this repository: the Wine 11.23 source code (LGPL-2.1-or-later). `build-wine.sh` downloads it from dl.winehq.org.

The archives with a finished Wine contain Wine with these patches, nanosvg, `dotnet-loader` and `pdfprinter.c`, and the licence texts in `wine/licences`. The complete source code is offered next to each of them.

Nothing from Siemens or Microsoft is included. Their components are installed from the installer you already have, under their own terms.

Siemens, NX, Designcenter, Simcenter and Parasolid are trademarks of Siemens. Windows, .NET, Visual C++ and WebView2 are trademarks of Microsoft. This project is not affiliated with or endorsed by either company.
