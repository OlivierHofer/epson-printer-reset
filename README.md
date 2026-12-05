# Epson Printer Reset

<p align="center">
  <img src="resources/AppIcon.png" width="128" height="128" alt="Epson Printer Reset icon">
</p>

<p align="center">
  <strong>Read and reset waste ink pad counters on selected Epson EcoTank printers, over USB, on macOS.</strong><br>
  Version 2.8 · English and German interface
</p>

A small, native-feeling macOS utility (plus a command-line tool) for Epson EcoTank models that report a full waste-ink pad and stop printing (often with an E-11 / “Service required” message). It talks to the printer over a direct USB cable, reads the pad counters, and can write the published EEPROM reset values so the printer will print again.

This project was built with [Grok](https://grok.com).

## Supported printers

| Model | Also works as | Notes |
| --- | --- | --- |
| **L3250** | L1210 | Default profile |
| **L3251** | — | Same counter map as L3250 |
| **L121** | L120 | |
| **L4160** | L4150 | macOS may ask for an admin password so CUPS can release the USB port |

The printer must be **on and connected by USB**. Wireless / Wi-Fi connections are not supported.

## Disclaimer

**Use this software at your own risk. There is no warranty of any kind.**

- Resetting the counter does **not** empty or replace the physical waste-ink pads (sponges). If the pads are saturated, ink can overflow into the electronics after a reset. Inspect or replace the pads first.
- This is unofficial software, not affiliated with, endorsed by, or supported by Seiko Epson Corporation.
- Using it may void the printer’s warranty. Only use it on a printer you own.
- You are responsible for complying with local law and with the terms that apply to your printer.

## Requirements

- macOS 11 or later (Intel or Apple Silicon)
- Python 3.9 or later (python.org or Homebrew). On first launch the app can also download a standalone Python 3.12 runtime (~25 MB, once).
- A USB cable to the printer
- [libusb](https://libusb.info) — bundled in the macOS app; or install it yourself with `brew install libusb`

## Printer keys

Epson EEPROM read/write keys are **not included** in this repository. You must supply the keys for your own printer.

1. Copy [`keys.example.json`](keys.example.json) to either:
   - `keys.json` in the same folder as `l3250_reset.py`, or
   - `~/.config/epson-printer-reset/keys.json`
2. Replace the placeholder values (`"00 00"`, `"XXXXXXXX"`) with the `rkey` and `write_keys` for your model. `rkey` is a 16-bit value written as two hex bytes, most significant byte first, or as `0x0000`. `write_keys` are 8-character ASCII strings (or 8 hex bytes).
3. `keys.json` is gitignored and must never be committed.

Without a keys file the app and the command-line tool exit with an error instead of talking to the printer. If `L3251` has no own block, the `L3250` entry is used.

You can also point to a keys file with the `EPSON_PRINTER_RESET_KEYS` or `L3250_KEYS` environment variable, or pass a single write key to the CLI with `--wkey` (8 ASCII characters).

## Install and run on macOS

### Option A — application bundle

From a checkout of this repository:

```bash
chmod +x scripts/pack-macos-app.sh
scripts/pack-macos-app.sh
```

This writes `dist/L3250 Reset.app`. Then:

1. Right-click **L3250 Reset** → **Open** → **Open**. Gatekeeper warns because the app is unsigned; that is expected.
2. Choose Deutsch or English, then the printer model.
3. Choose **Show counters** or **Reset**. Keep the printer on and connected by USB.
4. If macOS asks for an admin password (typical on the L4160), allow it. The app only pauses CUPS so it can claim the USB port, then starts CUPS again.
5. A reset asks you to type `RESET` in capital letters to confirm. After a successful write, power the printer off for 10 seconds, then back on.

A short first-run note is in [`docs-first-run.txt`](docs-first-run.txt).

### Option B — command line

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# if libusb is not on the default path:
# export L3250_LIBUSB=/opt/homebrew/lib/libusb-1.0.dylib

python3 l3250_reset.py --model L3250 status
python3 l3250_reset.py --model L3250 reset
```

Other models: `--model L3251`, `L121`, or `L4160`. Add `--lang en` or `--lang de`. The CLI also runs on Linux (udev rule for `idVendor=04b8`, or `sudo`) and on Windows (run as Administrator; use Zadig WinUSB on the “EPSON Utility” interface).

## What it does

The tool opens the printer’s IEEE-1284.4 `EPSON-CTRL` channel over USB (vendor ID `04B8`), reads the waste-ink EEPROM addresses for the selected model, and can write the published reset values. It does not send jobs over the network and does not change firmware.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` | macOS interface (native dialogs, English / German) |
| `l3250_reset.py` | USB / EEPROM engine and CLI |
| `macos/` | App launcher, `Info.plist`, first-launch helper |
| `resources/` | App icon |
| `lib/` | Bundled libusb dylibs (arm64 and x86_64) |
| `vendor/` | Vendored [PyUSB](https://github.com/pyusb/pyusb) 1.3.1 |
| `scripts/pack-macos-app.sh` | Builds the `.app` bundle |

## License

The original source in this repository is released under the [MIT License](LICENSE). Copyright © 2026 Olivier Hofer.

Bundled third-party components have their own licenses (BSD 3-Clause for PyUSB, LGPL-2.1 for libusb). See [THIRD_PARTY.md](THIRD_PARTY.md).
