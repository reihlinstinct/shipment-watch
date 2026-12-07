"""Check parcel tracking pages and mail an encrypted note when something changes.

Nothing sensitive is printed. Only counts and the words changed/unchanged.
"""
import hashlib
import json
import os
import re
import smtplib
import subprocess
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path

from playwright.sync_api import sync_playwright

STATE_FILE = Path(os.environ.get("STATE_FILE", "state/state.json.gpg"))
NO_INFO = ("There is no information regarding", "אין מידע")


def gpg_encrypt(data: bytes, passphrase: str) -> bytes:
    with tempfile.NamedTemporaryFile("w", delete=False) as pf:
        pf.write(passphrase)
    try:
        out = subprocess.run(
            ["gpg", "--batch", "--yes", "--pinentry-mode", "loopback",
             "--passphrase-file", pf.name, "--symmetric", "--cipher-algo", "AES256",
             "--output", "-"],
            input=data, capture_output=True, check=True)
        return out.stdout
    finally:
        os.unlink(pf.name)


def gpg_decrypt(data: bytes, passphrase: str) -> bytes:
    with tempfile.NamedTemporaryFile("w", delete=False) as pf:
        pf.write(passphrase)
    try:
        out = subprocess.run(
            ["gpg", "--batch", "--yes", "--pinentry-mode", "loopback",
             "--passphrase-file", pf.name, "--decrypt"],
            input=data, capture_output=True, check=True)
        return out.stdout
    finally:
        os.unlink(pf.name)


def clean(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text).strip()


DIAG = []


def note(site: str, text: str, ok: bool):
    """Record a non-sensitive diagnostic: site, page length, a few keyword flags."""
    low = text.lower()
    flags = [k for k in ("access denied", "captcha", "blocked", "robot", "verify", "forbidden",
                         "detaillierter", "information regarding", "no information") if k in low]
    DIAG.append(f"{site} ok={ok} len={len(text)} flags={','.join(flags) or '-'}")


def read_deutschepost(page, number: str):
    page.goto(f"https://www.deutschepost.de/de/s/sendungsverfolgung.html?piececode={number}",
              wait_until="load", timeout=60000)
    try:
        page.wait_for_function(
            "document.body.innerText.includes('Detaillierter Sendungsverlauf')", timeout=30000)
    except Exception:
        pass
    text = page.inner_text("body")
    note("dp", text, "Detaillierter Sendungsverlauf" in text)
    DIAG.append(f"dp title_len={len(page.title())} http_title_has_post={'post' in page.title().lower()}")
    if "Detaillierter Sendungsverlauf" not in text:
        return None
    part = text.split("Details zu Ihrer Sendung", 1)[-1]
    part = part.split("Benachrichtigungen aktivieren", 1)[0]
    return clean(part)


def read_israelpost(page, number: str):
    page.goto(f"https://israelpost.co.il/itemtrace?itemcode={number}",
              wait_until="load", timeout=60000)
    page.wait_for_timeout(8000)
    text = page.inner_text("body")
    note("ip", text, "Information regarding" in text)
    if any(s in text for s in NO_INFO) or "Information regarding" not in text:
        return None
    part = text.split("Information regarding", 1)[-1]
    part = part.split("Please enter your tracking number", 1)[0]
    return clean(part)


def check(numbers):
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            args=["--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(
            locale="de-DE",
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        for n in numbers:
            parts = []
            for reader in (read_deutschepost, read_israelpost):
                if reader is read_deutschepost and not n.endswith("DE"):
                    continue
                try:
                    r = reader(page, n)
                except Exception as exc:
                    DIAG.append(f"{reader.__name__} exc={type(exc).__name__}")
                    r = None
                if r:
                    parts.append(f"[{reader.__name__}]\n{r}")
            results[n] = "\n\n".join(parts) if parts else None
        browser.close()
    return results


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def send_mail(body: str):
    passphrase = os.environ["MAIL_PASSPHRASE"]
    enc = gpg_encrypt(body.encode(), passphrase)
    msg = EmailMessage()
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = os.environ["MAIL_TO"]
    msg["Subject"] = "Shipment update"
    msg.set_content("Encrypted update attached. Decrypt with gpg.")
    msg.add_attachment(enc, maintype="application", subtype="pgp-encrypted",
                       filename="update.txt.gpg")
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port, timeout=60) as s:
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        s.send_message(msg)


def main():
    numbers = [x.strip() for x in os.environ["SHIPMENTS"].splitlines() if x.strip()]
    state_key = os.environ["STATE_KEY"]
    old = {}
    if STATE_FILE.exists():
        try:
            old = json.loads(gpg_decrypt(STATE_FILE.read_bytes(), state_key))
        except Exception:
            old = {}
    results = check(numbers)
    new = dict(old)
    changes = []
    unknown = 0
    for n, text in results.items():
        if text is None:
            unknown += 1
            continue
        h = digest(text)
        if old.get(n, {}).get("hash") != h:
            changes.append(f"{n}\n{text}")
        new[n] = {"hash": h, "text": text}
    first_run = not old
    for line in DIAG:
        print(line)
    print(f"parcels={len(numbers)} read={len(numbers) - unknown} unknown={unknown} "
          f"changed={len(changes)} first_run={first_run}")
    if changes:
        send_mail("\n\n----\n\n".join(changes))
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_bytes(gpg_encrypt(json.dumps(new).encode(), state_key))
        print("changed")
    else:
        print("unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
