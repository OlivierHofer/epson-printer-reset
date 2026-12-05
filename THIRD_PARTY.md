# Third-party software

This repository includes the following third-party components. They are not
covered by the MIT license that applies to Olivier Hofer's original source
(`app.py`, `l3250_reset.py`, and the macOS launcher).

## PyUSB 1.3.1

- License: BSD 3-Clause (see `licenses/pyusb-BSD-3-Clause.txt` and `vendor/pyusb-1.3.1.dist-info/LICENSE`)
- Upstream: https://github.com/pyusb/pyusb
- Location: `vendor/`

## libusb 1.x

- License: GNU Lesser General Public License v2.1 (see `licenses/libusb-LGPL-2.1.txt`)
- Upstream: https://github.com/libusb/libusb
- Location: prebuilt macOS dylibs in `lib/arm64` and `lib/x86_64`, copied from a Homebrew build of libusb (`@@HOMEBREW_PREFIX@@/opt/libusb`). They are unmodified binaries.
- You may replace these dylibs with any compatible libusb 1.x build. On a Mac with Homebrew you can also install libusb yourself (`brew install libusb`) and run the CLI without the bundled copies.

The optional `reinkpy` package is not bundled. If it is installed in the
environment, the CLI will try it first and then fall back to the built-in
IEEE-1284.4 engine.
