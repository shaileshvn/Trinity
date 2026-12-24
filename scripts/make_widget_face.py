"""Film the humanoid's head for the floating widget and the dashboard.

    python scripts/make_widget_face.py [http://localhost:5173]

Needs the HUD running and Edge. Writes one loop per mood to src/trinity/widget_face/ and
the dashboard's to frontend/public/. Each loop runs forward, then back, so it never jumps.
"""

import base64
import io
import sys
from pathlib import Path

from PIL import Image, ImageStat
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VIEW, SIZE, FRAMES = 900, 320, 16
MOODS = {"idle": "idle", "hearing": "listening", "thinking": "thinking", "speaking": "speaking"}
SHOT = """() => new Promise(done => requestAnimationFrame(() => {
  const c = document.getElementById('c'), s = document.createElement('canvas');
  s.width = s.height = %d;
  const h = c.height, side = h * .56;
  s.getContext('2d').drawImage(c, c.width / 2 - side / 2, h * .115, side, side, 0, 0, s.width, s.height);
  done(s.toDataURL('image/png'));
}))""" % SIZE


def main() -> None:
    url = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5173") + "/sentinel/index.html"
    out = ROOT / "src/trinity/widget_face"
    out.mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True, args=["--enable-gpu", "--ignore-gpu-blocklist"])
        page = b.new_page(viewport={"width": VIEW, "height": VIEW})
        page.goto(url)
        page.wait_for_function("window.Sentinel && Sentinel.debug.contours", timeout=90000)
        page.wait_for_timeout(6000)
        for name, state in MOODS.items():
            page.evaluate("s => Sentinel.setState(s)", state)
            page.wait_for_timeout(2500)
            shots = []
            while len(shots) < FRAMES:
                raw = base64.b64decode(page.evaluate(SHOT).split(",", 1)[1])
                shot = Image.open(io.BytesIO(raw)).convert("RGB")
                if sum(ImageStat.Stat(shot).mean) > 30:  # now and then it catches an empty one
                    shots.append(shot)
                page.wait_for_timeout(60)
            loop = shots + shots[-2:0:-1]
            args = {"save_all": True, "append_images": loop[1:], "duration": 70, "loop": 0, "quality": 78, "method": 4}
            loop[0].save(out / f"{name}.webp", **args)
            if name == "speaking":
                loop[0].save(ROOT / "frontend/public/trinity-face.webp", **args)
            print(name, len(loop), (out / f"{name}.webp").stat().st_size // 1024, "KB")
        b.close()


if __name__ == "__main__":
    main()
