"""Zero-dependency smoke checks for Ridge PWA."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import re
import threading
import urllib.request

ROOT = Path(__file__).resolve().parent.parent


def check_manifest() -> list[str]:
    manifest_path = ROOT / "manifest.webmanifest"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in ("name", "short_name", "start_url", "display", "icons"):
        assert data.get(key), f"manifest missing {key}"
    icons = []
    for icon in data["icons"]:
        src = icon["src"]
        assert (ROOT / src).is_file(), f"missing manifest icon: {src}"
        icons.append(src)
    return icons


def check_sw(app_v: str) -> list[str]:
    sw_path = ROOT / "sw.js"
    text = sw_path.read_text(encoding="utf-8")
    assert len(text.strip()) > 0, "sw.js is empty"
    m_cache = re.search(r"const\s+CACHE\s*=\s*'([^']+)'", text)
    assert m_cache, "sw.js missing CACHE constant"
    expected = f"ridge-{app_v}"
    assert m_cache.group(1) == expected, f"sw.js CACHE={m_cache.group(1)!r} != {expected!r}"
    m_assets = re.search(r"const\s+ASSETS\s*=\s*\[(.*?)\];", text, re.S)
    assert m_assets, "sw.js missing ASSETS array"
    assets = re.findall(r"'([^']+)'", m_assets.group(1))
    assert "./index.html" in assets, "sw.js ASSETS missing ./index.html"
    for item in assets:
        if item == "./":
            continue
        rel = item.lstrip("./")
        assert (ROOT / rel).is_file(), f"sw.js missing asset file: {rel}"
    for hook in ("install", "activate", "fetch"):
        assert f"addEventListener('{hook}'" in text, f"sw.js missing {hook} handler"
    return assets


def check_index() -> str:
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    m_v = re.search(r"const\s+APP_V\s*=\s*'([^']+)'", html)
    assert m_v, "index.html missing APP_V"
    assert "const KIT_VERSION = '" in html, "index.html missing KIT_VERSION"
    assert "serviceWorker.register('./sw.js', { updateViaCache: 'none' })" in html, "index.html missing sw.js registration"
    assert "Update ready" in html, "index.html missing update-ready banner"

    # Guard against iOS Safari auto-zoom on editable inputs (< 16px)
    input_rules = [
        ("base", r"input,\s*select,\s*textarea\s*\{[^}]*font-size:\s*(\d+(?:\.\d+)?)px"),
        ("sets", r"\.excard\s+\.sets\s+input\s*\{[^}]*font-size:\s*(\d+(?:\.\d+)?)px"),
        ("stepper", r"\.stp\s+input\s*\{[^}]*font-size:\s*(\d+(?:\.\d+)?)px"),
    ]
    for label, pat in input_rules:
        m = re.search(pat, html)
        assert m, f"missing CSS rule for {label} input"
        size = float(m.group(1))
        assert size >= 16, f"{label} input font-size is {size}px (< 16px causes iOS zoom)"

    # Confirm no unguarded external CDN dependencies
    assert "https://fonts.googleapis.com" not in html, "unexpected external font dependency"

    # Batch 1 regression guards
    assert "const setScore =" in html, "missing setScore helper for weighted topSet/progress"
    assert "restSec: 90" in html, "restSec should live in DEFAULTS for backup/restore"
    for dead in ("const FULL_DEFAULT =", "const saveSleep =", "const setCfgKey =", "root.insertBefore(calCard"):
        assert dead not in html, f"removed duplicate/fragile code still present: {dead}"
    assert "I copied it" in html, "missing fallback backup confirmation button"

    # Batch 2 regression guards
    assert "foldCard('routine'" in html, "Routine card should be folded by default"
    assert "foldCard('profile'" in html, "Body profile should be a folded section in Review"
    assert "saveCfg({ fold: f })" in html, "fold state should persist in settings"
    assert "Quick add" not in html, "redundant Quick add block should be removed from Gym"

    # Batch 3 regression guards
    assert "'PR'" in html, "missing PR badge in Gym"
    assert "Pain logged 2 sessions in a row" in html, "missing consecutive pain alert in Gym"
    assert "state.revRange" in html, "missing 7d/30d/90d/Year toggle in Review"
    assert "ridge-summary-" in html, "missing redacted monthly summary JSON export"
    assert "foldCard('bodymonths'" in html, "missing monthly body snapshots card"

    # v49 UI + Gym logger guards
    for token in ("class: 'gring'", "class: 'gstats'", "class: 'card donecard", "function burst(", "targetpill", "@keyframes viewIn", "prefers-reduced-motion"):
        assert token in html, f"missing v49 UI upgrade token: {token}"

    # v50 Clean Editorial + Muscle Map + Hevy logger guards
    for token in ("font-family:'Outfit'", "function muscleMap(", "class: 'mmap", "class: 'prevbtn", "state.gymMode", "class: 'gclock"):
        assert token in html, f"missing v50 upgrade token: {token}"

    # v51 Today tab editorial polish guards
    for token in ("class: 'qstrip'", "class: 'qtap'", "class: 'slotic'", "class: 'qdot ", "class: 'tic "):
        assert token in html, f"missing v51 Today upgrade token: {token}"

    # v52 Food tab guards
    for token in ("class: 'mbar'", "state.foodSort"):
        assert token in html, f"missing v52 Food upgrade token: {token}"

    # v53 Body tab guards
    assert 'id="wgrad"' in html, "missing shaded gradient area in weight trend"
    assert "Add height in Review" in html, "missing Body profile redirect when height unset"
    # v54 Review + photo relock guards
    assert "PHOTO_OPEN = false; removeSheet();" in html, "open photo sheet should close on relock"
    assert "locked ? null : h('button', { class: 'btn small primary', onclick: () => file.click() }" in html, "+ Add should hide while photos are locked"

    # v55 Morning friction, rest day, Why I train, kgStep, public-repo cleanup
    for token in ("function startQuick10(", "function whySheet(", "restDay", "kgStep", "heightCm: null", "How did your joints feel?"):
        assert token in html, f"missing v55 token: {token}"
    for leaked in ("heightCm: 183", "knees and feet"):
        assert leaked not in html, f"personal default still present: {leaked}"
    return m_v.group(1)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def check_http_serve(paths: list[str]) -> None:
    handler = partial(_QuietHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for p in paths:
            url = f"http://127.0.0.1:{port}/{p.lstrip('./')}"
            with urllib.request.urlopen(url, timeout=5) as resp:
                body = resp.read()
                assert resp.status == 200, f"GET {url} returned {resp.status}"
                assert len(body) > 0, f"GET {url} returned empty body"
    finally:
        server.shutdown()
        server.server_close()


def main() -> None:
    icons = check_manifest()
    app_v = check_index()
    assets = check_sw(app_v)
    check_http_serve(sorted(set(assets + ["./manifest.webmanifest", *icons])))
    print(f"OK: Ridge {app_v} ({len(assets)} cached assets, {len(icons)} manifest icons, HTTP 200)")


if __name__ == "__main__":
    main()
