#!/usr/bin/env python3
# L3250 / L3251 / L121 / L4160 Reset — Restfarbenzähler (Waste Ink Pad Counter) auf 0.
#
# Spricht den Drucker über USB an (nicht WLAN), öffnet den IEEE-1284.4-Kanal
# "EPSON-CTRL" und schreibt die EEPROM-Resetwerte.
#
# EEPROM read/write keys are not included. Supply them in a local keys.json
# (see keys.example.json and the README).
#
# Erst die physischen Restfarbkissen prüfen / tauschen, dann resetten.
#
# Nutzung:
#   python3 l3250_reset.py --model L3250 status
#   python3 l3250_reset.py --model L121 reset
#   python3 l3250_reset.py --model L3251 reset
#
# Windows: als Administrator, Drucker per USB, Zadig-WinUSB auf dem
#          Interface "EPSON Utility" (VID 04B8).
# Linux:   udev-Regel für idVendor 04b8, oder sudo.
# macOS:   brew install libusb. Manche Modelle (L4160) brauchen Admin-Rechte,
#          weil CUPS den USB-Port hält.

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import time
from pathlib import Path
from typing import Optional

VERSION = "2.8"
EPSON_VID = 0x04B8
ADDR_LEN = 2

# Address layout and pad counter maps only. Model-specific EEPROM keys are
# loaded at runtime from a user-supplied keys.json — they are not shipped
# with this program.
PROFILES = {
    "L3250": {
        "model": "L3250",
        "reset": {
            28: 0,
            52: 0,
            53: 0,
            54: 94,
            55: 94,
            255: 94,
            47: 0,
            48: 0,
            49: 0,
            50: 0,
            51: 0,
            252: 0,
            253: 0,
            254: 0,
        },
        "counters": [
            ("Haupt-Pad", 48, 49, 6345),
            ("Platen-Pad", 50, 51, 3416),
            ("Tinten-System", 252, 253, 1300),
        ],
        "scratch": 28,
    },
    "L121": {
        "model": "L121",
        "reset": {
            24: 0,
            25: 0,
            30: 0,
            28: 0,
            29: 0,
            46: 94,
        },
        "counters": [
            ("Haupt-Pad", 24, 25, 6207),
        ],
        "scratch": 28,
    },
    "L4160": {
        "model": "L4160",
        "reset": {
            28: 0,
            52: 0,
            53: 0,
            54: 94,
            55: 94,
            47: 0,
            48: 0,
            49: 0,
            50: 0,
            51: 0,
        },
        "counters": [
            ("Haupt-Pad", 48, 49, 10913),
            ("Platen-Pad", 50, 51, 1631),
        ],
        "scratch": 28,
    },
}

PROFILES["L3251"] = {
    **PROFILES["L3250"],
    "model": "L3251",
    "reset": dict(PROFILES["L3250"]["reset"]),
    "counters": list(PROFILES["L3250"]["counters"]),
}

# If a model has no own keys.json entry, try this family profile.
KEY_FALLBACKS = {
    "L3251": "L3250",
}

ALIASES = {
    "L3250": "L3250",
    "L3251": "L3251",
    "L3256": "L3250",
    "L1210": "L3250",
    "L1216": "L3250",
    "L1218": "L3250",
    "L1219": "L3250",
    "L121": "L121",
    "L120": "L121",
    "L4160": "L4160",
    "L4161": "L4160",
    "L4162": "L4160",
    "L4165": "L4160",
    "L4166": "L4160",
    "L4168": "L4160",
    "L4150": "L4160",
    "L4156": "L4160",
}

MODEL = "L3250"
RKEY = 0
KEY_CANDIDATES: list[bytes] = []
RESET_MAP = dict(PROFILES["L3250"]["reset"])
COUNTERS = list(PROFILES["L3250"]["counters"])
SCRATCH_ADDR = PROFILES["L3250"]["scratch"]
LANG = "de"
PAD_LABELS_EN = {
    "Haupt-Pad": "Main pad",
    "Platen-Pad": "Platen pad",
    "Tinten-System": "Ink system",
}
CMD_READ = 0x41
CMD_WRITE = 0x42
D4_CMDS = {
    "Init": 0,
    "OpenChannel": 1,
    "CloseChannel": 2,
    "Credit": 3,
    "CreditRequest": 4,
    "Exit": 8,
    "GetSocketID": 9,
}

DEBUG = False

_PLACEHOLDER_RKEYS = {0}
_PLACEHOLDER_WKEYS = {
    b"XXXXXXXX",
    b"xxxxxxxx",
    b"YYYYYYYY",
    b"yyyyyyyy",
    b"00000000",
    bytes(8),
}


class KeysMissingError(RuntimeError):
    """Raised when the user has not supplied EEPROM keys for the model."""


def keys_search_paths() -> list[Path]:
    paths: list[Path] = []
    env = os.environ.get("EPSON_PRINTER_RESET_KEYS") or os.environ.get("L3250_KEYS")
    if env:
        paths.append(Path(env).expanduser())
    here = Path(__file__).resolve().parent
    paths.append(here / "keys.json")
    paths.append(Path.home() / ".config" / "epson-printer-reset" / "keys.json")
    return paths


def find_keys_file() -> Optional[Path]:
    for path in keys_search_paths():
        if path.is_file():
            return path
    return None


def _parse_rkey(raw) -> int:
    if isinstance(raw, bool):
        raise ValueError(f"cannot parse rkey {raw!r}")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if text.lower().startswith("0x"):
            value = int(text, 16)
        elif any(c in " \t" for c in text):
            parts = text.split()
            if len(parts) != 2 or any(len(p) != 2 for p in parts):
                raise ValueError(f"rkey {raw!r} must be two hex bytes, e.g. '00 00'")
            value = (int(parts[0], 16) << 8) | int(parts[1], 16)
        elif text.isdigit():
            value = int(text, 10)
        elif all(c in "0123456789abcdefABCDEF" for c in text) and 1 <= len(text) <= 4:
            value = int(text, 16)
        else:
            raise ValueError(f"cannot parse rkey {raw!r}")
    else:
        raise ValueError(f"cannot parse rkey {raw!r}")
    if not 0 <= value <= 0xFFFF:
        raise ValueError(f"rkey {raw!r} is out of range for a 16-bit value")
    return value


def _parse_write_key(raw) -> bytes:
    if isinstance(raw, bytes):
        key = raw
    elif isinstance(raw, str):
        text = raw.strip()
        compact = text.replace(" ", "")
        looks_hex = (
            " " in text or (len(compact) == 16 and all(c in "0123456789abcdefABCDEF" for c in compact))
        )
        if looks_hex:
            if len(compact) != 16 or any(c not in "0123456789abcdefABCDEF" for c in compact):
                raise ValueError(
                    f"write key {raw!r} must be 8 ASCII characters or 8 hex bytes"
                )
            key = bytes.fromhex(compact)
        else:
            key = text.encode("ascii")
    else:
        raise ValueError(f"cannot parse write key {raw!r}")
    if len(key) != 8:
        raise ValueError(f"write key must be exactly 8 bytes, got {raw!r}")
    return key


def keys_missing_message(model: str) -> str:
    paths = "\n".join(f"  {p}" for p in keys_search_paths())
    if LANG == "en":
        return (
            f"Printer keys for model {model} were not found.\n"
            "This program does not include Epson EEPROM service keys. "
            "Copy keys.example.json to one of these locations and fill in "
            "the rkey and write_keys for your printer:\n"
            f"{paths}\n"
            "See the 'Printer keys' section in the README."
        )
    return (
        f"Drucker-Schlüssel für Modell {model} wurden nicht gefunden.\n"
        "Dieses Programm enthält keine Epson-EEPROM-Service-Schlüssel. "
        "Kopieren Sie keys.example.json an einen dieser Orte und tragen Sie "
        "rkey und write_keys für Ihren Drucker ein:\n"
        f"{paths}\n"
        "Siehe den Abschnitt 'Printer keys' in der README."
    )


def _norm_model_name(name: str) -> str:
    return name.strip().upper().replace(" ", "").replace("-", "")


def _lookup_model_entry(data: dict, canonical: str, raw: str) -> Optional[dict]:
    wanted = []
    for name in (raw, canonical, KEY_FALLBACKS.get(canonical, "")):
        if name:
            wanted.append(_norm_model_name(name))
    for name in wanted:
        for key, value in data.items():
            if not isinstance(key, str) or key.startswith("_"):
                continue
            if _norm_model_name(key) == name and isinstance(value, dict):
                return value
    return None


def load_model_keys(
    canonical: str, raw: str, need_write: bool = True
) -> tuple[int, list[bytes]]:
    path = find_keys_file()
    if path is None:
        raise KeysMissingError(keys_missing_message(canonical))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KeysMissingError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise KeysMissingError(f"{path} must contain a JSON object keyed by model name.")
    entry = _lookup_model_entry(data, canonical, raw)
    if not isinstance(entry, dict):
        raise KeysMissingError(keys_missing_message(canonical))
    try:
        rkey = _parse_rkey(entry["rkey"])
    except (KeyError, ValueError) as exc:
        raise KeysMissingError(
            f"{path}: missing or invalid 'rkey' for {canonical}: {exc}"
        ) from exc
    write_raw = entry.get("write_keys", entry.get("keys", []))
    if write_raw is None:
        write_raw = []
    if not isinstance(write_raw, list):
        raise KeysMissingError(f"{path}: 'write_keys' for {canonical} must be a list.")
    try:
        write_keys = [_parse_write_key(item) for item in write_raw]
    except ValueError as exc:
        raise KeysMissingError(f"{path}: invalid write key for {canonical}: {exc}") from exc

    if rkey in _PLACEHOLDER_RKEYS:
        raise KeysMissingError(
            f"{path}: rkey for {canonical} is still the placeholder. "
            "Replace it with the 16-bit value for your printer."
        )
    real_keys = [k for k in write_keys if k not in _PLACEHOLDER_WKEYS]
    if need_write and not real_keys:
        raise KeysMissingError(
            f"{path}: write_keys for {canonical} are missing or still placeholders. "
            "Replace them with the 8-byte keys for your printer."
        )
    return rkey, real_keys


def apply_profile(name: str, need_write: bool = True) -> str:
    """Setzt Modell, Keys und EEPROM-Karte. Gibt den kanonischen Namen zurück."""
    global MODEL, RKEY, KEY_CANDIDATES, RESET_MAP, COUNTERS, SCRATCH_ADDR
    raw = name.strip().upper().replace(" ", "").replace("-", "")
    key = ALIASES.get(raw, raw)
    if key not in PROFILES:
        known = ", ".join(sorted(set(ALIASES)))
        raise SystemExit(f"Unbekanntes Modell {name!r}. Bekannt: {known}")
    p = PROFILES[key]
    MODEL = p["model"]
    RESET_MAP = dict(p["reset"])
    COUNTERS = list(p["counters"])
    SCRATCH_ADDR = int(p["scratch"])
    RKEY, KEY_CANDIDATES = load_model_keys(key, raw, need_write=need_write)
    return MODEL


def set_lang(name: str) -> str:
    global LANG
    raw = (name or "de").strip().lower()
    LANG = "en" if raw.startswith("en") else "de"
    os.environ["L3250_LANG"] = LANG
    return LANG


def pad_label(name: str) -> str:
    if LANG == "en":
        return PAD_LABELS_EN.get(name, name)
    return name


def dlog(msg: str) -> None:
    if DEBUG:
        print(f"  [debug] {msg}", file=sys.stderr)


def _shift(c: int) -> int:
    return ((c >> 1) & 0x7F) | ((c << 7) & 0x80)


def eeprom_payload(cmd: int, addr: int, value: Optional[int] = None, key: Optional[bytes] = None) -> bytes:
    inner = struct.pack("<H", RKEY)
    inner += bytes([cmd, (~cmd) & 0xFF, _shift(cmd)])
    inner += struct.pack("<H", addr) if ADDR_LEN == 2 else bytes([addr & 0xFF])
    if cmd == CMD_WRITE:
        if value is None:
            raise ValueError("write needs a value")
        if key is None:
            if not KEY_CANDIDATES:
                raise KeysMissingError(keys_missing_message(MODEL))
            key = KEY_CANDIDATES[0]
        inner += bytes([value & 0xFF]) + key
    return b"||" + struct.pack("<H", len(inner)) + inner


def alt_write_payload(addr: int, value: int, key: bytes) -> bytes:
    """reinkpy |B-Rahmen ohne rkey — Fallback, falls der ||-Pfad den Key schluckt."""
    payload = struct.pack("<HB", addr, value & 0xFF) + key
    return b"|B" + struct.pack("<H", len(payload)) + payload


class UsbBulk:
    def __init__(self, dev, ep_in, ep_out, iface):
        self.dev = dev
        self.ep_in = ep_in
        self.ep_out = ep_out
        self.iface = iface
        self.buf = bytearray()

    def write(self, data: bytes) -> None:
        dlog(f"OUT {data[:80].hex()}{'…' if len(data) > 80 else ''}")
        try:
            self.dev.write(self.ep_out.bEndpointAddress, data, timeout=4000)
        except Exception as exc:
            if usb_denied(exc):
                raise permission_error(exc)
            raise

    def read(self, n: int, timeout: int = 4000) -> bytes:
        while len(self.buf) < n:
            try:
                chunk = bytes(self.dev.read(self.ep_in.bEndpointAddress, 512, timeout=timeout))
            except Exception as exc:
                if usb_denied(exc):
                    raise permission_error(exc)
                raise
            if not chunk:
                time.sleep(0.05)
                continue
            self.buf.extend(chunk)
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def drain(self) -> None:
        try:
            while True:
                chunk = bytes(self.dev.read(self.ep_in.bEndpointAddress, 512, timeout=80))
                if not chunk:
                    break
                dlog(f"drain {chunk[:40].hex()}")
        except Exception:
            pass
        self.buf.clear()


class D4:
    def __init__(self, io: UsbBulk):
        self.io = io
        self.credits = {0: 1}
        self.mtu = {0: 64}
        self.rx: dict[int, list] = {}

    def _pack(self, psid: int, payload: bytes, ssid: Optional[int] = None, credit: int = 1, eom: bool = True) -> bytes:
        if ssid is None:
            ssid = psid
        control = 2 if eom else 0
        length = 6 + len(payload)
        return struct.pack(">BBHBB", psid, ssid, length, credit, control) + payload

    def write_packet(self, psid: int, payload: bytes, **kw) -> None:
        self.io.write(self._pack(psid, payload, **kw))
        if self.credits.get(psid, 0):
            self.credits[psid] -= 1

    def _read_one(self, timeout: int = 4000):
        header = self.io.read(6, timeout=timeout)
        psid, ssid, length, credit, control = struct.unpack(">BBHBB", header)
        payload = self.io.read(max(0, length - 6), timeout=timeout) if length > 6 else b""
        self.credits[psid] = self.credits.get(psid, 0) + credit
        dlog(f"IN  sid={psid}/{ssid} cred={credit} {payload[:48].hex()}")
        return psid, ssid, payload, credit, control

    def read_packet(self, want_sid: Optional[int] = None, timeout: int = 4000):
        if want_sid is not None:
            q = self.rx.get(want_sid) or []
            if q:
                return q.pop(0)
        deadline = time.monotonic() + timeout / 1000.0
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("D4-Timeout beim Lesen")
            remain = max(50, int((deadline - time.monotonic()) * 1000))
            pkt = self._read_one(timeout=remain)
            psid = pkt[0]
            if want_sid is None or psid == want_sid:
                return pkt
            self.rx.setdefault(psid, []).append(pkt)

    def command(self, name: str, payload: bytes = b"") -> bytes:
        cmd = D4_CMDS[name]
        self.write_packet(0, bytes([cmd]) + payload)
        _psid, _ssid, resp, _c, _ctrl = self.read_packet(want_sid=0)
        if not resp:
            raise RuntimeError(f"leere D4-Antwort auf {name}")
        if resp[0] == 0x7F:
            raise RuntimeError(f"D4-Fehler bei {name}: {resp.hex()}")
        if resp[0] != (cmd | 0x80):
            raise RuntimeError(f"unerwartete Antwort auf {name}: {resp.hex()}")
        return resp[2:]

    def enter(self) -> None:
        self.io.drain()
        try:
            self.io.write(b"\x00\x00\x00\x1b\x01@EJL 1284.4\n@EJL\n@EJL\n")
            time.sleep(0.15)
            self.io.drain()
        except Exception:
            pass
        try:
            self.credits[0] = 1
            self.command("Init", b"\x10")
            return
        except Exception:
            self.io.drain()
            self.credits[0] = 1
            self.command("Init", b"\x10")

    def open_ctrl(self) -> int:
        sid = self.command("GetSocketID", b"EPSON-CTRL")[0]
        req = struct.pack(">BBHHHH", sid, sid, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF)
        resp = self.command("OpenChannel", req)
        _psid, _ssid, mtu, _max_credit, credit = struct.unpack(">BBHHH", resp[:8])
        self.mtu[sid] = mtu
        self.credits[sid] = credit
        if self.credits[sid] < 1:
            self.credit_request(sid)
        return sid

    def credit(self, sid: int, amount: int = 1) -> None:
        self.command("Credit", struct.pack(">BBH", sid, sid, amount))

    def credit_request(self, sid: int, amount: int = 0x100) -> int:
        resp = self.command("CreditRequest", struct.pack(">BBH", sid, sid, amount))
        _a, _b, got = struct.unpack(">BBH", resp[:4])
        self.credits[sid] = self.credits.get(sid, 0) + got
        return got

    def ensure_credit(self, sid: int) -> None:
        if self.credits.get(sid, 0) < 1:
            for _ in range(8):
                if self.credit_request(sid) >= 1:
                    return
                time.sleep(0.1)
            raise RuntimeError("kein D4-Credit vom Drucker")

    def xfer(self, sid: int, payload: bytes) -> bytes:
        self.ensure_credit(sid)
        self.write_packet(sid, payload)
        self.credit(sid, 1)
        _psid, _ssid, resp, _c, _ctrl = self.read_packet(want_sid=sid)
        return resp

    def close(self, sid: int) -> None:
        try:
            self.command("CloseChannel", bytes([sid, sid]))
        except Exception:
            pass
        try:
            self.command("Exit")
        except Exception:
            pass


def usb_denied(exc: BaseException) -> bool:
    text = str(exc).lower()
    if "access denied" in text or "insufficient permissions" in text or "eacces" in text:
        return True
    return getattr(exc, "errno", None) in (13, -3)


def permission_error(exc: BaseException | None = None) -> PermissionError:
    msg = (
        "USB Access denied (Errno 13): macOS / der Druckertreiber hält den Port. "
        "Epson-Statusmonitor schließen, dann mit Admin-Rechten nochmal."
    )
    err = PermissionError(msg)
    if exc is not None:
        err.__cause__ = exc
    return err


def find_backend():
    import usb.backend.libusb1
    import usb.core

    bundled = os.environ.get("L3250_LIBUSB")
    if bundled and os.path.exists(bundled):
        backend = usb.backend.libusb1.get_backend(find_library=lambda _name: bundled)
        if backend is not None:
            return backend

    backend = usb.backend.libusb1.get_backend()
    if backend is None:
        try:
            import libusb_package

            backend = libusb_package.get_libusb1_backend()
        except Exception:
            backend = None
    if backend is None:
        sys.exit(
            "libusb nicht gefunden.\n"
            "  macOS:   brew install libusb\n"
            "  Linux:   sudo apt install libusb-1.0-0\n"
            "  Windows: pip install libusb-package  und WinUSB per Zadig"
        )
    return backend


def pick_interface(dev):
    import usb.util

    cfg = dev.get_active_configuration()
    utility = printer = vendor = None
    print("USB-Interfaces:")
    for ifc in cfg:
        if ifc.bAlternateSetting != 0:
            continue
        eps = list(ifc.endpoints())
        ep_in = next((e for e in eps if e.bEndpointAddress & 0x80 and (e.bmAttributes & 3) == 2), None)
        ep_out = next((e for e in eps if not (e.bEndpointAddress & 0x80) and (e.bmAttributes & 3) == 2), None)
        try:
            label = usb.util.get_string(dev, ifc.iInterface) if ifc.iInterface else ""
        except Exception:
            label = ""
        print(
            f"  if#{ifc.bInterfaceNumber} class=0x{ifc.bInterfaceClass:02X} "
            f"{label or '-'}  bulk={'ja' if ep_in and ep_out else 'nein'}"
        )
        if not ep_in or not ep_out:
            continue
        if ifc.bInterfaceClass == 0x06:
            continue
        slot = (ifc, ep_in, ep_out, label or "")
        if ifc.bInterfaceClass == 0xFF and "Utility" in (label or ""):
            utility = slot
        elif ifc.bInterfaceClass == 0x07 and printer is None:
            printer = slot
        elif ifc.bInterfaceClass == 0xFF and vendor is None:
            vendor = slot
    choice = utility or printer or vendor
    if not choice:
        sys.exit("kein nutzbares USB-Interface (EPSON Utility oder Printer). Imaging/Scanner wird übersprungen.")
    return cfg, choice


def open_device():
    import usb.core
    import usb.util

    backend = find_backend()
    try:
        devs = list(usb.core.find(find_all=True, idVendor=EPSON_VID, backend=backend))
    except Exception as exc:
        if usb_denied(exc):
            raise permission_error(exc)
        raise
    if not devs:
        sys.exit("kein Epson-USB-Gerät (VID 04B8). Kabel? Eingeschaltet? Nicht über WLAN.")

    last_perm: BaseException | None = None
    last_err: BaseException | None = None
    for dev in devs:
        try:
            return _open_one(dev)
        except PermissionError as exc:
            last_perm = exc
        except Exception as exc:
            if usb_denied(exc):
                last_perm = exc
            else:
                last_err = exc
                print(f"USB-Gerät 0x{getattr(dev, 'idProduct', 0):04X} übersprungen: {exc}")
    if last_perm is not None:
        raise last_perm if isinstance(last_perm, PermissionError) else permission_error(last_perm)
    if last_err is not None:
        raise last_err
    sys.exit("kein nutzbares Epson-USB-Gerät.")


def _open_one(dev):
    import usb.core
    import usb.util

    product = ""
    try:
        product = usb.util.get_string(dev, dev.iProduct) or ""
    except Exception as exc:
        if usb_denied(exc):
            raise permission_error(exc)
        product = getattr(dev, "product", "") or ""
    print(f"USB: {product or 'EPSON'}  idProduct=0x{dev.idProduct:04X}")
    if product and MODEL not in product and os.environ.get("L3250_YES") != "1":
        print(f"Warnung: Produktstring ist nicht eindeutig {MODEL}: {product!r}")
        print("Abbruch, wenn das nicht dein Modell ist. Weiter mit ENTER, sonst Strg+C.")
        try:
            input()
        except EOFError:
            sys.exit("abgebrochen")
    try:
        if dev.is_kernel_driver_active(0):
            try:
                dev.detach_kernel_driver(0)
            except Exception:
                pass
    except Exception:
        pass
    try:
        dev.set_configuration()
    except Exception as exc:
        if usb_denied(exc):
            raise permission_error(exc)
    dev.default_timeout = 4000
    cfg, (ifc, ep_in, ep_out, label) = pick_interface(dev)
    print(f"Nutze: {label or ifc.bInterfaceClass}  EP_OUT=0x{ep_out.bEndpointAddress:02X}  EP_IN=0x{ep_in.bEndpointAddress:02X}")
    try:
        usb.util.claim_interface(dev, ifc.bInterfaceNumber)
    except Exception as exc:
        print(f"claim_interface: {exc} (auf Windows oft WinUSB/Zadig nötig)")
        if usb_denied(exc):
            raise permission_error(exc)
    return dev, UsbBulk(dev, ep_in, ep_out, ifc), product


def parse_read(resp: bytes, addr: int) -> int:
    text = resp.decode("ascii", errors="ignore")
    m = re.search(r"EE:([0-9A-Fa-f]{6})", text)
    if m:
        packed = bytes.fromhex(m.group(1))
        _pos, val = struct.unpack(">HB", packed[:3])
        return val
    if ":NA;" in text:
        raise RuntimeError(f"EEPROM-Read {addr:#x} abgelehnt: {text.strip()!r}")
    raise RuntimeError(f"keine EE:-Antwort für {addr:#x}: {resp!r}")


def read_byte(d4: D4, sid: int, addr: int) -> int:
    return parse_read(d4.xfer(sid, eeprom_payload(CMD_READ, addr)), addr)


def write_byte(d4: D4, sid: int, addr: int, value: int, key: bytes, alt: bool = False) -> bytes:
    pkt = alt_write_payload(addr, value, key) if alt else eeprom_payload(CMD_WRITE, addr, value, key)
    resp = d4.xfer(sid, pkt)
    text = resp.decode("ascii", errors="ignore")
    print(f"    reply {addr:#05x}={value} key={key!r}  {text.strip()!r}")
    if ":NA;" in text:
        raise RuntimeError(f"Drucker hat Write abgelehnt (:NA;) — Key {key!r}")
    if resp[:1] == b"\x7f":
        raise RuntimeError(f"EEPROM-Write {addr:#x}={value} abgelehnt: {resp.hex()}")
    return resp


def try_reinkpy() -> bool:
    try:
        import reinkpy  # type: ignore
    except Exception:
        return False
    print("reinkpy gefunden — nutze die getestete Engine.")
    p = reinkpy.Device.from_usb(manufacturer="EPSON")
    e = p.epson
    try:
        e.configure(MODEL)
    except Exception:
        e.configure()
    if hasattr(e, "reset_waste"):
        e.reset_waste()
        print("STATUS: OK (reinkpy.reset_waste)")
        return True
    raise RuntimeError("reinkpy ohne reset_waste()")


def print_map(values: dict[int, int]) -> None:
    print("\nEEPROM  aktuell  Ziel")
    for addr, target in RESET_MAP.items():
        cur = values.get(addr)
        cur_s = f"{cur:5d}" if cur is not None else "    ?"
        print(f" {addr:#05x}   {cur_s}   {target:3d}")
    print()
    print(format_counters(values))
    print()


def u16(values: dict[int, int], lo: int, hi: int) -> int:
    return int(values.get(lo, 0)) | (int(values.get(hi, 0)) << 8)


def fmt_int(n: int) -> str:
    if LANG == "en":
        return f"{n:,}"
    return f"{n:,}".replace(",", ".")


def fmt_pct(p: float) -> str:
    if LANG == "en":
        return f"{p:.1f} %"
    return f"{p:.1f}".replace(".", ",") + " %"


def pad_rows(values: dict[int, int]) -> list[tuple[str, int, float, int]]:
    rows = []
    for name, lo, hi, vmax in COUNTERS:
        raw = u16(values, lo, hi)
        pct = min(999.9, (raw / vmax) * 100.0) if vmax else 0.0
        rows.append((pad_label(name), raw, pct, vmax))
    return rows


def format_counters(values: dict[int, int]) -> str:
    if LANG == "en":
        lines = ["Counter          Copies      max      %"]
    else:
        lines = ["Zähler            Kopien      von      %"]
    worst = 0.0
    for name, raw, pct, vmax in pad_rows(values):
        worst = max(worst, pct)
        lines.append(f"{name:<16} {fmt_int(raw):>8} {fmt_int(vmax):>7}  {fmt_pct(pct):>8}")
    if LANG == "en":
        if worst >= 99.5:
            lines.append("Status: full — E-11 / Service required likely.")
        elif worst >= 80:
            lines.append("Status: warning, almost full.")
        else:
            lines.append("Status: still below the lockout.")
    else:
        if worst >= 99.5:
            lines.append("Status: voll — E-11 / Service required wahrscheinlich.")
        elif worst >= 80:
            lines.append("Status: Warnung, bald voll.")
        else:
            lines.append("Status: noch unter der Sperre.")
    return "\n".join(lines)


de_int = fmt_int
de_pct = fmt_pct


def read_session_values() -> dict[int, int]:
    _dev, io, _product = open_device()
    d4 = D4(io)
    print("D4-Sitzung …")
    d4.enter()
    sid = d4.open_ctrl()
    print(f"EPSON-CTRL Socket {sid}")
    try:
        return {addr: read_byte(d4, sid, addr) for addr in RESET_MAP}
    finally:
        d4.close(sid)


def probe_key(d4: D4, sid: int, key: bytes, alt: bool) -> bool:
    original = read_byte(d4, sid, SCRATCH_ADDR)
    probe = (original + 1) & 0xFF
    try:
        write_byte(d4, sid, SCRATCH_ADDR, probe, key, alt=alt)
    except Exception as exc:
        dlog(f"write exception for {key!r}: {exc}")
        return False
    time.sleep(0.12)
    got = read_byte(d4, sid, SCRATCH_ADDR)
    if got == probe:
        write_byte(d4, sid, SCRATCH_ADDR, original, key, alt=alt)
        time.sleep(0.05)
        return True
    return False


def confirm_key(d4: D4, sid: int, keys: list[bytes]) -> tuple[bytes, bool]:
    original = read_byte(d4, sid, SCRATCH_ADDR)
    print(f"Scratch {SCRATCH_ADDR:#x} = {original}")
    seen: list[tuple[bytes, bool]] = []
    for alt in (False, True):
        mode = "alt-|B" if alt else "||+rkey"
        for key in keys:
            if (key, alt) in seen:
                continue
            seen.append((key, alt))
            print(f"  teste Key {key!r}  ({mode}) …")
            if probe_key(d4, sid, key, alt):
                print(f"Write-Key bestätigt: {key!r}  ({mode})")
                return key, alt
    raise RuntimeError(
        "Kein Write-Key hat den Scratch-Byte verändert. "
        "USB sitzt, Lesen geht, Schreiben nicht. "
        "Häufig: falsches Interface (Zadig auf 'EPSON Utility', nicht Scanner) "
        "oder neuere Firmware. Nochmal mit --debug starten."
    )


def native_session(action: str, keys: list[bytes]) -> None:
    _dev, io, _product = open_device()
    d4 = D4(io)
    print("D4-Sitzung …")
    d4.enter()
    sid = d4.open_ctrl()
    print(f"EPSON-CTRL Socket {sid}")
    try:
        values = {}
        for addr in RESET_MAP:
            values[addr] = read_byte(d4, sid, addr)
        print_map(values)
        print(format_counters(values))
        if action == "status":
            print("Read only, nothing written." if LANG == "en" else "Nur gelesen, nichts geschrieben.")
            return
        key, alt = confirm_key(d4, sid, keys)
        ok = 0
        for addr, target in RESET_MAP.items():
            write_byte(d4, sid, addr, target, key, alt=alt)
            time.sleep(0.06)
            got = read_byte(d4, sid, addr)
            mark = "OK" if got == target else f"FAIL (las {got})"
            print(f"  write {addr:#05x} <- {target:3d}  [{mark}]")
            if got == target:
                ok += 1
        print(f"\n{ok}/{len(RESET_MAP)} Writes verifiziert.")
        if ok != len(RESET_MAP):
            sys.exit("nicht alle Writes bestätigt — Drucker nicht power-cyclen, Log prüfen.")
        print("STATUS: OK")
        if LANG == "en":
            print("Now power the printer off at the switch for 10 seconds, then on again.")
        else:
            print("Jetzt Drucker am EIN/AUS-Schalter 10 Sekunden aus, dann wieder an.")
    finally:
        d4.close(sid)


def dry_run() -> None:
    if not KEY_CANDIDATES:
        raise KeysMissingError(keys_missing_message(MODEL))
    key = KEY_CANDIDATES[0]
    print(f"DRY-RUN {MODEL}  v{VERSION}")
    print(f"rkey=0x{RKEY:04X}  wkey={key!r}  writes={len(RESET_MAP)}")
    for addr, val in RESET_MAP.items():
        pkt = eeprom_payload(CMD_WRITE, addr, val, key)
        print(f"  {addr:#05x} <- {val:3d}  {pkt.hex()}")
    print("USB wurde nicht angesprochen.")


def main() -> None:
    global DEBUG
    parser = argparse.ArgumentParser(description="Epson Restfarbenzähler (L3250 / L3251 / L121 / L4160) auf 0 setzen")
    parser.add_argument("action", nargs="?", default="reset", choices=["reset", "status"])
    parser.add_argument("--model", default="L3250", help="L3250, L3251, L121 (auch L120) oder L4160 (auch L4150)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--native", action="store_true", help="reinkpy überspringen")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--lang", default=os.environ.get("L3250_LANG", "de"), help="de or en")
    parser.add_argument("--yes", action="store_true", help="ohne Rückfrage RESET (GUI/Starter)")
    parser.add_argument("--wkey", help="Write-Key erzwingen (8 Zeichen), sonst Autoprobe")
    args = parser.parse_args()
    DEBUG = bool(args.debug)
    set_lang(args.lang)
    need_write = bool(args.dry_run or args.action == "reset") and not args.wkey
    try:
        apply_profile(args.model, need_write=need_write)
    except KeysMissingError as exc:
        sys.exit(str(exc))
    if args.yes:
        os.environ["L3250_YES"] = "1"

    if args.dry_run:
        dry_run()
        return

    keys = KEY_CANDIDATES[:]
    if args.wkey:
        raw = args.wkey.encode("ascii")
        if len(raw) != 8:
            sys.exit("--wkey muss genau 8 ASCII-Zeichen haben")
        keys = [raw] + [k for k in keys if k != raw]

    print("=" * 60)
    print(f"  {MODEL} Reset {VERSION}  —  Restfarbenzähler")
    if keys:
        wkey = keys[0].decode("ascii", errors="replace")
        print(f"  rkey=0x{RKEY:04X}  write key loaded ({len(keys)} candidate(s))")
    else:
        print(f"  rkey=0x{RKEY:04X}  (read only, no write key needed)")
    print("  Reset leert die Schwämme NICHT. Pads zuerst warten.")
    print("=" * 60)

    if args.action == "reset" and os.environ.get("L3250_YES") != "1":
        print('\nZum Bestätigen genau RESET eingeben (oder "n" zum Abbruch).')
        try:
            token = input("> ").strip()
        except EOFError:
            token = ""
        if token != "RESET":
            sys.exit("abgebrochen")

    if not args.native:
        try:
            if try_reinkpy():
                print("Jetzt Drucker am EIN/AUS-Schalter 10 Sekunden aus, dann wieder an.")
                return
        except Exception as exc:
            print(f"reinkpy fehlgeschlagen ({exc}) — wechsle auf native D4-Engine.")

    native_session(args.action, keys)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nabgebrochen")
    except KeysMissingError as exc:
        sys.exit(str(exc))
    except PermissionError as exc:
        sys.exit(str(exc))
