# Ridge

Private, local-first food, gym, steps and physio log. One static page, no server, no login.

- Built on universe kit v0.4 (storage and encrypted backup code are copied into `index.html`).
- Data lives only in the browser's on-device database (`universe-health`). It is never in this repo.
- Installable on a phone (manifest) and works offline (`sw.js`). When you change `index.html`, bump `CACHE` in `sw.js`.

## Run locally
    python3 -m http.server 8000   # then open http://localhost:8000

## Smoke check
    python3 tests/smoke.py

## Host
Any static host works. Give this app its own address (not a path under another app's address),
so its stored data stays separate from the other apps.
