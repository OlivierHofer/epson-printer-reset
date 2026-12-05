#!/usr/bin/env python3
"""macOS-Oberfläche für L3250 Reset — native Dialoge, Zähler lesen oder resetten."""

from __future__ import annotations

import contextlib
import io
import os
import shlex
import subprocess
import sys
import traceback
from pathlib import Path

RES = Path(__file__).resolve().parent
sys.path.insert(0, str(RES))
sys.path.insert(0, str(RES / "vendor"))

LOG_DIR = Path.home() / "Library" / "Application Support" / "L3250Reset"
DESKTOP = Path.home() / "Desktop"
SELECTED = "L3250"
LANG = "de"
TITLE = "Epson Reset"

STRINGS = {
    "de": {
        "ok": "OK",
        "cancel": "Abbrechen",
        "continue": "Weiter",
        "lang_prompt": "Sprache / Language",
        "model_prompt": "Welches Modell hängt am USB?",
        "m3250": "L3250 (auch L1210)",
        "m3251": "L3251",
        "m121": "L121 (auch L120)",
        "m4160": "L4160 (auch L4150)",
        "usb_intro": (
            "Epson {model} — Restfarbenzähler.\n\n"
            "Drucker einschalten und direkt per USB anschließen "
            "(kein WLAN). Epson-Statusmonitor schließen.\n\n"
            "Beim L4160 fragt macOS oft nach dem Admin-Passwort — "
            "der Druckertreiber gibt den USB-Port sonst nicht frei."
        ),
        "what_to_do": "{model}: Was soll die App tun?",
        "show_counters": "Zähler anzeigen",
        "reset": "Reset",
        "done": "Fertig",
        "copy": "Kopieren",
        "reset_ellipsis": "Reset…",
        "copied": "Zähler in die Zwischenablage kopiert.",
        "reading": "Lese Zähler …",
        "reading_admin": "Lese Zähler (Admin) …",
        "writing": "Schreibe Zähler …",
        "writing_admin": "Schreibe Zähler (Admin) …",
        "counters_title": "{model} — aktuelle Restfarbenzähler\n",
        "copies_line": "{copies} Kopien   ·   {pct}",
        "full": "Voll — E-11 / Service required wahrscheinlich.",
        "warn": "Warnung: bald voll.",
        "ok_level": "Noch unter der Sperre.",
        "read_fail": "Lesen fehlgeschlagen: {err}\n\nLog: {path}",
        "no_output": "Keine Ausgabe.",
        "elevate_body": (
            "macOS blockiert den USB-Port (Fehler 13).\n\n"
            "Typisch beim L4160: der Druckertreiber / CUPS hält das Kabel.\n\n"
            "Als Nächstes kommt die normale macOS-Passwortabfrage. "
            "Damit hält die App CUPS kurz an, spricht den Drucker an, "
            "und gibt den Port danach wieder frei."
        ),
        "elevate_ok": "Passwort eingeben",
        "no_admin": "Ohne Admin-Rechte kommt die App nicht an den USB-Port.",
        "pw_cancel": "Passwort-Dialog abgebrochen.",
        "read_admin_fail": "Lesen mit Admin-Rechten fehlgeschlagen.\n\n{out}\n\nLog auf dem Schreibtisch.",
        "pads_warn": (
            "Zuerst die Restfarbkissen prüfen.\n\n"
            "Der Reset leert die Schwämme NICHT. Sind sie schwarz und nass, "
            "läuft Tinte nach dem Reset in die Elektronik.\n\n"
            "Pads in Ordnung oder getauscht?"
        ),
        "pads_ok": "Ja, weiter",
        "type_reset": "Zum Schreiben genau RESET eingeben (Großbuchstaben).",
        "bad_token": "Abgebrochen — Bestätigung war nicht RESET.",
        "reset_ok": (
            "Zähler geschrieben.\n\n"
            "Jetzt den Drucker am EIN/AUS-Schalter 10 Sekunden aus, "
            "dann wieder an.\n\n"
            "E-11 sollte weg sein. Log liegt auf dem Schreibtisch."
        ),
        "reset_partial": "Nicht vollständig.\n\nLog auf dem Schreibtisch prüfen.",
        "reset_admin_fail": "Reset mit Admin-Rechten nicht vollständig.\n\n{out}\n\nLog auf dem Schreibtisch.",
        "error": "Fehler: {err}\n\nLog: {path}",
        "start_fail": "Start fehlgeschlagen.\n{path}",
        "read_only_marker": "Nur gelesen",
        "counter_marker": "Zähler",
        "keys_missing": (
            "Die EEPROM-Schlüssel für dieses Modell fehlen.\n\n"
            "Dieses Programm enthält keine Epson-Service-Schlüssel. "
            "Kopieren Sie keys.example.json nach "
            "~/.config/epson-printer-reset/keys.json "
            "(oder als keys.json neben l3250_reset.py) "
            "und tragen Sie die Werte für Ihren Drucker ein.\n\n"
            "{detail}"
        ),
    },
    "en": {
        "ok": "OK",
        "cancel": "Cancel",
        "continue": "Continue",
        "lang_prompt": "Language / Sprache",
        "model_prompt": "Which model is on USB?",
        "m3250": "L3250 (also L1210)",
        "m3251": "L3251",
        "m121": "L121 (also L120)",
        "m4160": "L4160 (also L4150)",
        "usb_intro": (
            "Epson {model} — waste ink counters.\n\n"
            "Power the printer on and connect it directly by USB "
            "(not Wi-Fi). Quit Epson Status Monitor.\n\n"
            "On the L4160, macOS often asks for your admin password — "
            "the printer driver will not release the USB port otherwise."
        ),
        "what_to_do": "{model}: What should the app do?",
        "show_counters": "Show counters",
        "reset": "Reset",
        "done": "Done",
        "copy": "Copy",
        "reset_ellipsis": "Reset…",
        "copied": "Counters copied to the clipboard.",
        "reading": "Reading counters …",
        "reading_admin": "Reading counters (admin) …",
        "writing": "Writing counters …",
        "writing_admin": "Writing counters (admin) …",
        "counters_title": "{model} — current waste ink counters\n",
        "copies_line": "{copies} copies   ·   {pct}",
        "full": "Full — E-11 / Service required is likely.",
        "warn": "Warning: almost full.",
        "ok_level": "Still below the lockout.",
        "read_fail": "Read failed: {err}\n\nLog: {path}",
        "no_output": "No output.",
        "elevate_body": (
            "macOS is blocking the USB port (error 13).\n\n"
            "Typical on the L4160: the printer driver / CUPS holds the cable.\n\n"
            "Next you will see the normal macOS password prompt. "
            "The app pauses CUPS, talks to the printer, then releases the port."
        ),
        "elevate_ok": "Enter password",
        "no_admin": "Without admin rights the app cannot open the USB port.",
        "pw_cancel": "Password dialog cancelled.",
        "read_admin_fail": "Admin read failed.\n\n{out}\n\nLog is on the Desktop.",
        "pads_warn": (
            "Check the waste ink pads first.\n\n"
            "The reset does NOT empty the sponges. If they are black and wet, "
            "ink will run into the electronics after the reset.\n\n"
            "Pads OK or replaced?"
        ),
        "pads_ok": "Yes, continue",
        "type_reset": "Type RESET in capitals to write.",
        "bad_token": "Cancelled — confirmation was not RESET.",
        "reset_ok": (
            "Counters written.\n\n"
            "Power the printer off at the switch for 10 seconds, "
            "then on again.\n\n"
            "E-11 should be gone. The log is on the Desktop."
        ),
        "reset_partial": "Not complete.\n\nCheck the log on the Desktop.",
        "reset_admin_fail": "Admin reset was not complete.\n\n{out}\n\nLog is on the Desktop.",
        "error": "Error: {err}\n\nLog: {path}",
        "start_fail": "Launch failed.\n{path}",
        "read_only_marker": "Read only",
        "counter_marker": "Counter",
        "keys_missing": (
            "Printer keys for this model are missing.\n\n"
            "This program does not include Epson service keys. "
            "Copy keys.example.json to "
            "~/.config/epson-printer-reset/keys.json "
            "(or to keys.json next to l3250_reset.py) "
            "and fill in the values for your printer.\n\n"
            "{detail}"
        ),
    },
}


def t(key: str, **kwargs) -> str:
    table = STRINGS.get(LANG) or STRINGS["de"]
    text = table.get(key) or STRINGS["de"][key]
    return text.format(**kwargs) if kwargs else text


def ascript(source: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["osascript", "-"],
        input=source,
        capture_output=True,
        text=True,
    )


def escaped(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", "\\n")
    )


def alert(message: str, title: str = TITLE) -> None:
    ascript(
        f'display dialog "{escaped(message)}" with title "{escaped(title)}" '
        f'buttons {{"OK"}} default button 1'
    )


def confirm(message: str, ok: str | None = None, cancel: str | None = None) -> bool:
    ok = ok or t("continue")
    cancel = cancel or t("cancel")
    r = ascript(
        f'display dialog "{escaped(message)}" with title "{escaped(TITLE)}" '
        f'buttons {{"{escaped(cancel)}", "{escaped(ok)}"}} default button 2'
    )
    if r.returncode != 0:
        return False
    return f"button returned:{ok}" in (r.stdout or "")


def ask_text(message: str, placeholder: str = "") -> str | None:
    r = ascript(
        f'display dialog "{escaped(message)}" with title "{escaped(TITLE)}" '
        f'default answer "{escaped(placeholder)}" '
        f'buttons {{"{escaped(t("cancel"))}", "{escaped(t("ok"))}"}} default button 2'
    )
    if r.returncode != 0:
        return None
    out = r.stdout or ""
    marker = "text returned:"
    if marker not in out:
        return ""
    return out.split(marker, 1)[1].strip()


def choose_from_list(prompt: str, items: list[str], default: str | None = None) -> str | None:
    quoted = ", ".join(f'"{escaped(n)}"' for n in items)
    default_clause = ""
    if default:
        default_clause = f' default items {{"{escaped(default)}"}}'
    r = ascript(
        f'set picked to choose from list {{{quoted}}} with title "{escaped(TITLE)}" '
        f'with prompt "{escaped(prompt)}"{default_clause}\n'
        f'if picked is false then\nreturn "CANCEL"\nend if\n'
        f'return item 1 of picked'
    )
    if r.returncode != 0:
        return None
    out = (r.stdout or "").strip()
    if not out or out == "CANCEL":
        return None
    return out


def buttons(message: str, names: list[str], default: int = 1) -> str | None:
    quoted = ", ".join(f'"{escaped(n)}"' for n in names)
    r = ascript(
        f'display dialog "{escaped(message)}" with title "{escaped(TITLE)}" '
        f'buttons {{{quoted}}} default button {default}'
    )
    if r.returncode != 0:
        return None
    out = r.stdout or ""
    key = "button returned:"
    if key not in out:
        return None
    return out.split(key, 1)[1].split(",")[0].strip()


def notify(message: str) -> None:
    ascript(f'display notification "{escaped(message)}" with title "{escaped(TITLE)}"')


def copy_text(text: str) -> None:
    subprocess.run(["pbcopy"], input=text, text=True, check=False)


def write_log(text: str) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / "last-run.log"
    path.write_text(text, encoding="utf-8")
    try:
        desk = DESKTOP / "L3250-Reset-log.txt"
        desk.write_text(text, encoding="utf-8")
        return desk
    except OSError:
        return path


def load_engine():
    import l3250_reset as eng

    os.environ["L3250_YES"] = "1"
    eng.DEBUG = False
    eng.set_lang(LANG)
    eng.apply_profile(SELECTED)
    return eng


def alert_keys_missing(exc: BaseException) -> None:
    alert(t("keys_missing", detail=str(exc)))


def is_usb_denied(exc: BaseException) -> bool:
    text = str(exc).lower()
    if "access denied" in text or "insufficient permissions" in text or "errno 13" in text:
        return True
    return getattr(exc, "errno", None) in (13, -3)


def privileged_engine(action: str) -> tuple[int, str]:
    """USB-Job als Admin: CUPS anhalten, Engine starten, CUPS wieder laufen lassen."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    script = LOG_DIR / "elevate.sh"
    py = sys.executable
    engine = RES / "l3250_reset.py"
    libusb = os.environ.get("L3250_LIBUSB", "")
    pypath = os.environ.get("PYTHONPATH", str(RES / "vendor"))
    home = str(Path.home())
    body = "\n".join(
        [
            "#!/bin/bash",
            "set -u",
            f"export HOME={shlex.quote(home)}",
            "export L3250_YES=1",
            f"export L3250_LANG={shlex.quote(LANG)}",
            f"export L3250_LIBUSB={shlex.quote(libusb)}",
            f"export PYTHONPATH={shlex.quote(pypath)}",
            "export PYTHONUNBUFFERED=1",
            "export PATH=/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin",
            f"cd {shlex.quote(str(RES))}",
            "killall -STOP cupsd 2>/dev/null || true",
            "trap 'killall -CONT cupsd 2>/dev/null || true' EXIT",
            'killall -9 "Epson Event Manager" "Epson Status Monitor" '
            '"Epson Device Control" "EpsonNet Config" "PrinterProxy" 2>/dev/null || true',
            "sleep 0.4",
            f"{shlex.quote(py)} {shlex.quote(str(engine))} --model {shlex.quote(SELECTED)} --lang {shlex.quote(LANG)} --yes {shlex.quote(action)} --native",
        ]
    )
    script.write_text(body + "\n", encoding="utf-8")
    script.chmod(0o700)
    r = ascript(
        f'set p to "{escaped(str(script))}"\n'
        f'do shell script "/bin/bash " & quoted form of p with administrator privileges'
    )
    out = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    return r.returncode, out


def user_canceled(text: str) -> bool:
    low = text.lower()
    return "user canceled" in low or "benutzer hat abgebrochen" in low


def ask_elevate() -> bool:
    return confirm(t("elevate_body"), ok=t("elevate_ok"))


def dialog_counters(values: dict, eng) -> str:
    lines = [t("counters_title", model=eng.MODEL)]
    for name, raw, pct, vmax in eng.pad_rows(values):
        lines.append(f"{name}")
        lines.append(t("copies_line", copies=eng.fmt_int(raw), pct=eng.fmt_pct(pct)))
        lines.append("")
    worst = max(p for _n, _r, p, _m in eng.pad_rows(values))
    if worst >= 99.5:
        lines.append(t("full"))
    elif worst >= 80:
        lines.append(t("warn"))
    else:
        lines.append(t("ok_level"))
    return "\n".join(lines).strip()


def status_from_log(log: str) -> str:
    marker = t("counter_marker")
    idx = log.find(marker)
    if idx < 0:
        other = "Counter" if marker != "Counter" else "Zähler"
        idx = log.find(other)
    if idx >= 0:
        chunk = log[idx:].strip()
        for stop_word in ("Nur gelesen", "Read only"):
            stop = chunk.find(stop_word)
            if stop > 0:
                chunk = chunk[:stop].strip()
                break
        return t("counters_title", model=SELECTED) + "\n" + chunk
    return log[-1500:] if log else t("no_output")


def do_status() -> str | None:
    notify(t("reading"))
    buf = io.StringIO()
    try:
        eng = load_engine()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            values = eng.read_session_values()
        text = dialog_counters(values, eng)
        log = buf.getvalue() + "\n" + eng.format_counters(values)
        write_log(log)
        return _status_choice(text)
    except SystemExit as exc:
        import l3250_reset as engmod
        path = write_log(buf.getvalue() + f"\n{exc}")
        if isinstance(exc, engmod.KeysMissingError) or isinstance(getattr(exc, "args", [None])[0], engmod.KeysMissingError):
            alert_keys_missing(exc)
            return None
        if is_usb_denied(exc) or is_usb_denied(Exception(str(exc))):
            return _status_elevated()
        alert(t("error", err=exc, path=path))
        return None
    except Exception as exc:
        import l3250_reset as engmod
        if isinstance(exc, engmod.KeysMissingError):
            alert_keys_missing(exc)
            return None
        path = write_log(buf.getvalue() + "\n" + traceback.format_exc())
        if is_usb_denied(exc):
            return _status_elevated()
        alert(t("read_fail", err=exc, path=path))
        return None


def _status_choice(text: str) -> str | None:
    choice = buttons(text, [t("done"), t("copy"), t("reset_ellipsis")], default=1)
    if choice == t("copy"):
        copy_text(text)
        alert(t("copied"))
        return None
    if choice == t("reset_ellipsis"):
        return "reset"
    return None


def _status_elevated() -> str | None:
    if not ask_elevate():
        alert(t("no_admin"))
        return None
    notify(t("reading_admin"))
    code, out = privileged_engine("status")
    write_log(out)
    if code != 0 and user_canceled(out):
        alert(t("pw_cancel"))
        return None
    if code != 0 and t("counter_marker") not in out and "Counter" not in out and "Zähler" not in out:
        alert(t("read_admin_fail", out=out[-800:]))
        return None
    return _status_choice(status_from_log(out))


def do_reset() -> None:
    if not confirm(t("pads_warn"), ok=t("pads_ok")):
        return

    token = ask_text(t("type_reset"))
    if token is None:
        return
    if token.strip() != "RESET":
        alert(t("bad_token"))
        return

    notify(t("writing"))
    buf = io.StringIO()
    try:
        eng = load_engine()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            eng.native_session("reset", eng.KEY_CANDIDATES)
        log = buf.getvalue()
        write_log(log)
        _reset_result(log)
    except SystemExit as exc:
        import l3250_reset as engmod
        path = write_log(buf.getvalue() + f"\n{exc}")
        if isinstance(exc, engmod.KeysMissingError):
            alert_keys_missing(exc)
            return
        if is_usb_denied(exc) or is_usb_denied(Exception(str(exc))):
            _reset_elevated()
            return
        alert(t("error", err=exc, path=path))
    except Exception as exc:
        import l3250_reset as engmod
        if isinstance(exc, engmod.KeysMissingError):
            alert_keys_missing(exc)
            return
        path = write_log(buf.getvalue() + "\n" + traceback.format_exc())
        if is_usb_denied(exc):
            _reset_elevated()
            return
        alert(t("error", err=exc, path=path))


def _reset_result(log: str) -> None:
    if "STATUS: OK" in log:
        alert(t("reset_ok"))
    else:
        alert(t("reset_partial"))


def _reset_elevated() -> None:
    if not ask_elevate():
        alert(t("no_admin"))
        return
    notify(t("writing_admin"))
    code, out = privileged_engine("reset")
    write_log(out)
    if code != 0 and user_canceled(out):
        alert(t("pw_cancel"))
        return
    if "STATUS: OK" in out:
        _reset_result(out)
        return
    alert(t("reset_admin_fail", out=out[-800:]))


def detect_lang() -> str:
    saved = LOG_DIR / "lang.txt"
    try:
        v = saved.read_text(encoding="utf-8").strip().lower()
        if v in ("de", "en"):
            return v
    except OSError:
        pass
    env = (os.environ.get("L3250_LANG") or os.environ.get("LANG") or "").lower()
    if env.startswith("en"):
        return "en"
    r = ascript("return user locale of (get system info)")
    loc = (r.stdout or "").strip().lower()
    if loc.startswith("en"):
        return "en"
    return "de"


def save_lang(name: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    (LOG_DIR / "lang.txt").write_text(name + "\n", encoding="utf-8")
    os.environ["L3250_LANG"] = name


def pick_language() -> bool:
    global LANG
    current = detect_lang()
    LANG = current
    default = 3 if current == "de" else 2
    pick = buttons(t("lang_prompt"), ["Cancel", "English", "Deutsch"], default=default)
    if pick is None or pick == "Cancel":
        return False
    LANG = "en" if pick == "English" else "de"
    save_lang(LANG)
    return True


def wizard() -> None:
    global SELECTED
    if not pick_language():
        return
    pick = choose_from_list(
        t("model_prompt"),
        [t("m3250"), t("m3251"), t("m121"), t("m4160")],
        default=t("m3250"),
    )
    if pick is None:
        return
    if pick.startswith("L121"):
        SELECTED = "L121"
    elif pick.startswith("L4160"):
        SELECTED = "L4160"
    elif pick.startswith("L3251"):
        SELECTED = "L3251"
    else:
        SELECTED = "L3250"

    if not confirm(t("usb_intro", model=SELECTED)):
        return

    choice = buttons(
        t("what_to_do", model=SELECTED),
        [t("cancel"), t("reset"), t("show_counters")],
        default=3,
    )
    if choice is None or choice == t("cancel"):
        return
    if choice == t("show_counters"):
        nxt = do_status()
        if nxt == "reset":
            do_reset()
        return
    if choice == t("reset"):
        do_reset()


def main() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        wizard()
    except Exception:
        path = write_log(traceback.format_exc())
        try:
            alert(t("start_fail", path=path))
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
