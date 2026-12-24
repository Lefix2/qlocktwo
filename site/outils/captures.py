"""Image fixe de la scene : apercu du README, des liens partages, et repli des navigateurs sans WebGL.

    cd mech && uv run python -m qlockmech site && cd ..
    uv run --no-project --with playwright python site/outils/captures.py

Ouvre la page construite (site/dist) dans Chrome et ecrit site/src/assets/apercu.jpg. A relancer quand
l'aspect de l'horloge change.
"""
import base64
import functools
import http.server
import pathlib
import threading

from playwright.sync_api import sync_playwright

SITE = pathlib.Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 1600, 840
POSE = {"az": 33, "el": 3, "at": [0, 0, 0.03], "view": 0.62, "sx": 0.47, "sy": 0.5, "room": -97, "off": {}, "spread": 0}
SHOOT = """async ([w, h, pose]) => {
  const { createScene, WHITE } = await import('./scene.js'), { loadMoteur } = await import('./app/moteur.js'), moteur = await loadMoteur();
  const data = await (await fetch('./assets/horloge.json')).json(), canvas = document.createElement('canvas');
  const scene = await createScene(canvas, data, new URL('./assets/', location.href).href);
  scene.resize(w, h, 1);
  moteur.apply('color=' + WHITE);
  moteur.time(10, 12, 0);
  for (let k = 0; k < 20; k++) scene.setLight(moteur.render(0.1));
  scene.render(pose);
  return canvas.toDataURL('image/jpeg', 0.88);
}"""


class Quiet(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".webp": "image/webp", ".wasm": "application/wasm"}

    def log_message(self, *args):
        pass


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE / "dist")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--ignore-gpu-blocklist"])
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
        data = page.evaluate(SHOOT, [WIDTH, HEIGHT, POSE])
        browser.close()
    out = SITE / "src" / "assets" / "apercu.jpg"
    out.write_bytes(base64.b64decode(data.split(",")[1]))
    print(f"{out.relative_to(SITE.parent)} : {WIDTH} x {HEIGHT}, {out.stat().st_size / 1024:.0f} kio")


if __name__ == "__main__":
    main()
