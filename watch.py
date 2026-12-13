"""Check parcel tracking via the 17TRACK API and mail an encrypted note on changes.

Nothing sensitive is printed. Diagnostics are aggregate counts.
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
AUTH_CODES = {-18010001, -18010002, -18010004, -18010005}


class ProviderUnavailable(Exception):
    pass


class ProviderAuthError(ProviderUnavailable):
    pass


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
    token = os.environ.get("TRACK17_TOKEN")
    if not token:
        raise ProviderAuthError
    try:
        r = requests.post(
            API + path,
            headers={"17token": token, "Content-Type": "application/json"},
            json=payload, timeout=60)
        if r.status_code in (401, 403):
            raise ProviderAuthError
        r.raise_for_status()
        body = r.json()
    except (requests.RequestException, ValueError):
        raise ProviderUnavailable from None
    if not isinstance(body, dict) or type(body.get("code")) is not int:
        raise ProviderUnavailable
    if body["code"] in AUTH_CODES:
        raise ProviderAuthError
    if body["code"] != 0:
        raise ProviderUnavailable
    return body


def summarize(item: dict) -> str:
    ti = item.get("track_info")
    if not isinstance(ti, dict):
        return ""
    latest = ti.get("latest_status")
    status = latest.get("status") if isinstance(latest, dict) else None
    ev = ti.get("latest_event")
    if not isinstance(ev, dict):
        ev = {}
    parts = [status, ev.get("time_iso"), ev.get("location"), ev.get("description")]
    return clean(" | ".join(p.strip() for p in parts if isinstance(p, str) and p.strip()))


def check(numbers):
    payload = [{"number": n} for n in numbers]
    results = dict.fromkeys(numbers)
    if not numbers:
        return results
    try:
        api_post("/register", payload)
    except ProviderAuthError:
        raise
    except ProviderUnavailable:
        # A transient registration failure need not block existing registrations.
        pass
    for attempt in (1, 2):
        try:
            resp = api_post("/gettrackinfo", payload)
            data = resp.get("data")
            accepted = data.get("accepted") if isinstance(data, dict) else None
            if not isinstance(accepted, list):
                raise ProviderUnavailable
        except ProviderAuthError:
            raise
        except ProviderUnavailable:
            accepted = []
        for item in accepted:
            if not isinstance(item, dict):
                continue
            number = item.get("number")
            if isinstance(number, str) and number in results:
                summary = summarize(item)
                if summary:
                    results[number] = summary
        if all(results.values()):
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
    numbers = list(dict.fromkeys(
        x.strip() for x in os.environ.get("SHIPMENTS", "").splitlines() if x.strip()))
    state_key = os.environ["STATE_KEY"]
    old = {}
    if STATE_FILE.exists():
        try:
            old = json.loads(gpg_decrypt(STATE_FILE.read_bytes(), state_key))
        except Exception:
            old = {}
    auth_failure = 0
    try:
        results = check(numbers)
    except ProviderAuthError:
        auth_failure = 1
        results = dict.fromkeys(numbers)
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
    read = len(numbers) - unknown
    print(f"parcels={len(numbers)} read={read} unknown={unknown} "
          f"changed={len(changes)} auth_failure={auth_failure}")
    if auth_failure or not read:
        return 1
    if changes:
        try:
            encrypted = gpg_encrypt(json.dumps(new).encode(), state_key)
            send_mail("\n\n----\n\n".join(changes))
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            STATE_FILE.write_bytes(encrypted)
        except (KeyError, ValueError, OSError, subprocess.SubprocessError, smtplib.SMTPException):
            print("output_failures=1")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
