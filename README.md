# shipment-watch

Checks the public tracking pages for a few parcels from GitHub Actions.
The intended schedule is every three hours, but automatic runs are paused
pending verified provider authentication. Manual dispatch is reserved for a
separately reviewed recovery.
When the status of any parcel changes, it sends one encrypted email. Otherwise it stays silent.

This repo is public, so it holds no personal data. Tracking numbers, mail settings and keys
are Actions secrets. Logs print only "changed" or "unchanged" and counts, never numbers or status text.

## How it works

1. `SHIPMENTS` (secret) lists the tracking numbers, one per line.
2. Headless Chromium reads the public Deutsche Post and Israel Post pages for each number.
3. The status text is hashed together with its event lines and compared with the previous state.
   The previous state is stored encrypted (`gpg`, AES-256, key in `STATE_KEY`) on the `state` branch.
4. On a change, the full status is written to a file, encrypted with `MAIL_PASSPHRASE`
   (AES-256 `gpg`), and sent as an attachment. The subject and body are generic.
5. The new encrypted state is committed to the `state` branch.

If a page shows "no information" or fails to load, the run counts it as unknown and keeps the old
state. It never sends mail for that.

## Secrets

| Secret | Content |
|---|---|
| `SHIPMENTS` | tracking numbers, one per line |
| `STATE_KEY` | passphrase for the stored state |
| `MAIL_PASSPHRASE` | passphrase for the encrypted mail attachment |
| `SMTP_HOST`, `SMTP_PORT` | for example `smtp.gmail.com`, `465` |
| `SMTP_USER`, `SMTP_PASS` | sender account and an app password |
| `MAIL_TO` | recipient address |

## Reading a mail

Save the attachment and run `gpg --decrypt update.txt.gpg`. Enter `MAIL_PASSPHRASE` when asked.

## Cost

Public repos get free Actions minutes. A run takes a few minutes. The intended
three-hour schedule would run eight times per day; while paused, there are no
scheduled watch runs.
