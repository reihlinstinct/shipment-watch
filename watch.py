"""Check parcel tracking via the 17TRACK API and mail an encrypted note on changes.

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
import time
from email.message import EmailMessage
from pathlib import Path

import requests

STATE_FILE = Path(os.environ.get("STATE_FILE", "state/state.json.gpg"))
API = "https://api.17track.net/track/v2.4"
DIAG = []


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


def api_post(path: str, payload) -> dict:
    r = requests.post(
        API + path,
        headers={"17token": os.environ["TRACK17_TOKEN"],
                 "Content-Type": "application/json"},
        json=payload, timeout=60)
    DIAG.append(f"api {path} http={r.status_code}")
    r.raise_for_status()
    body = r.json()
    DIAG.append(f"api {path} code={body.get('code')}")
    return body


def summarize(item: dict) -> str:
    ti = item.get("track_info") or {}
    status = (ti.get("latest_status") or {}).get("status") or ""
    ev = ti.get("latest_event") or {}
    parts = [status, ev.get("time_iso") or "", ev.get("location") or "",
             ev.get("description") or ""]
    return clean(" | ".join(p for p in parts if p))


def check(numbers):
    try:
        api_post("/register", [{"number": n} for n in numbers])
    except Exception as exc:
        DIAG.append(f"register exc={type(exc).__name__}")
    results = {n: None for n in numbers}
    for attempt in (1, 2):
        try:
            resp = api_post("/gettrackinfo", [{"number": n} for n in numbers])
        except Exception as exc:
            DIAG.append(f"gettrackinfo exc={type(exc).__name__}")
            break
        accepted = ((resp.get("data") or {}).get("accepted")) or []
        bynum = {i.get("number"): i for i in accepted if i.get("number")}
        missing = [n for n in numbers if not summarize(bynum.get(n) or {})]
        for n in numbers:
            s = summarize(bynum.get(n) or {})
            if s:
                results[n] = s
        DIAG.append(f"missing={len(missing)} attempt={attempt}")
        if not missing:
            break
        if attempt == 1:
            time.sleep(45)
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
