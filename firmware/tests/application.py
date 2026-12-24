"""Essai de l'application (app/) dans Chrome, reliee a une horloge emulee. Les villes, l'heure et la meteo viennent d'Internet.

    uv run --no-project --with playwright --with websockets python firmware/tests/application.py [--images DOSSIER]
"""
import argparse
import asyncio
import functools
import http.server
import json
import pathlib
import subprocess
import sys
import threading
import time

import websockets
from playwright.async_api import async_playwright

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# lettres allumees sur l'apercu : la plus claire de chaque case
DRAWN = """() => {
  const canvas = document.querySelector('#apercu'), draw = canvas.getContext('2d', { willReadFrequently: true }), s = canvas.width / 450, out = [];
  for (let i = 0; i < 110; i++) {
    const x = 84 + 28.2 * (i % 11), y = 86 + 278 / 9 * Math.floor(i / 11), { data } = draw.getImageData((x - 13) * s, (y - 13) * s, 26 * s, 26 * s);
    if (data.some((v, k) => k % 4 === 0 && v > 90)) out.push(i);
  }
  return out;
}"""
failures = []


def check(what: str, ok, more="") -> None:
    print(f"  {'ok   ' if ok else 'ECHEC'}  {what}{f'  {more}' if more else ''}", flush=True)
    if not ok:
        failures.append(what)


async def until(probe, timeout: float = 15):
    """Attend que `probe` donne une valeur vraie ; renvoie la derniere."""
    end = time.monotonic() + timeout
    while not (value := await probe()) and time.monotonic() < end:
        await asyncio.sleep(0.15)
    return value


class Site(http.server.SimpleHTTPRequestHandler):
    """Les fichiers du depot aux adresses ou le site les publie."""
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".wasm": "application/wasm"}

    def translate_path(self, path):
        path = path.split("?")[0].lstrip("/")
        return str((ROOT if path.startswith("app/") else ROOT / "site" / "src") / (path + "index.html" if path.endswith("/") else path))

    def log_message(self, *args):
        pass


class Bridge:
    """L'horloge et les telephones de pont.py."""

    def __init__(self, socket):
        self.socket, self.count, self.waiting, self.pages = socket, 0, {}, []           # un onglet par telephone
        self.pump = asyncio.ensure_future(self._read())

    async def _read(self):
        async for raw in self.socket:
            message = json.loads(raw)
            if "id" in message:
                self.waiting.pop(message["id"]).set_result(raw)
            else:
                asyncio.ensure_future(self.pages[message["phone"]].evaluate("(e) => window.evenement(e)", message))

    async def relay(self, phone: int, order: str) -> str:
        self.count += 1
        answer = self.waiting[self.count] = asyncio.get_running_loop().create_future()
        await self.socket.send(json.dumps({**json.loads(order), "phone": phone, "id": self.count}))
        return await answer

    async def ask(self, op, name=None, text=None):
        answer = json.loads(await self.relay(0, json.dumps({"op": op, "name": name, "text": text})))
        if "error" in answer:
            raise RuntimeError(answer["error"])
        return answer["text"]

    async def has(self, line: str) -> bool:
        return line in (await self.ask("read", "settings")).split("\n")


class App:
    """L'application ouverte dans un onglet, sur son propre telephone."""

    def __init__(self, page, images):
        self.page, self.images = page, images

    async def text(self, selector: str) -> str:
        return await self.page.eval_on_selector(selector, "e => e.textContent")

    async def says(self, selector: str, start: str, timeout: float = 15) -> bool:
        async def probe():
            return (await self.text(selector)).startswith(start)
        return await until(probe, timeout)

    async def tab(self, name: str):
        await self.page.click(f"[data-volet={name}]")

    async def picture(self, name: str):
        if self.images:
            await self.page.screenshot(path=self.images / f"{name}.png")


async def story(bridge: Bridge, open_app):
    app = await open_app()
    page = app.page

    print("appairage")
    await page.click("#relier")
    check("la page annonce le code", await app.says("#etat", "Appairage", 8))
    await app.picture("appairage")
    check("reliee", await app.says("#etat", "Reliée", 30))

    print("horloge neuve")
    check("la page propose les reseaux", await until(lambda: page.locator("#reseaux button").count(), 10) == 3)
    await app.picture("reseaux")
    check("le telephone donne l'heure", await app.says("#source", "Heure donnée par le téléphone."))
    await page.click("#reseaux button >> nth=0")
    await page.fill("#cle", "court")
    await page.click("#rejoindre")
    check("un mot de passe trop court ne part pas", await page.is_visible("#acces"))
    await page.fill("#cle", "un bon mot de passe")
    await page.click("#rejoindre")
    check("Wi-Fi relie", await app.says("#wifi", "Reliée à « Maison ».", 25))
    check("heure d'Internet", await app.says("#source", "Heure réglée par Internet.", 30))
    await app.picture("horloge")

    print("reglages")
    await app.tab("affichage")
    await page.check("[value=ffdcae]")

    async def warm():
        red, _, blue, white = max(await bridge.ask("image"), key=max)
        return red > 30 and white > 20 and blue < 0.2 * red
    check("la couleur change sur les LED", await until(warm, 6))
    await page.check("[value=fixe]")
    box = await page.locator("[name=bright]").bounding_box()
    await page.mouse.move(box["x"] + 20, box["y"] + 15)
    await page.mouse.down()
    for k in range(30):
        await page.mouse.move(box["x"] + 20 + 5 * k, box["y"] + 15)
        await asyncio.sleep(0.016)
    await page.mouse.up()
    level = await page.input_value("[name=bright]")
    check("un curseur laisse sa derniere valeur", await until(lambda: bridge.has(f"bright={level}"), 5), level)
    await app.picture("affichage")
    await page.check("[name=lang][value=en]")
    check("langue", await until(lambda: bridge.has("lang=en"), 5))

    async def same():
        lit = [i for i, color in enumerate((await bridge.ask("image"))[:110]) if max(color) > 12]
        return lit and lit == await page.evaluate(DRAWN)
    check("l'apercu montre les lettres que les LED eclairent", await until(same, 5))
    await page.check("[name=lang][value=fr]")
    await bridge.ask("press", 1, 0.15)

    async def moved():
        return await page.input_value("[name=bright]") != level
    check("un appui sur le bouton lumiere se voit dans la page", await until(moved, 6))
    await app.tab("heures")
    await page.select_option("[name=zone]", "America/New_York")
    check("fuseau", await until(lambda: bridge.has("tz=EST5EDT,M3.2.0,M11.1.0"), 5))
    await page.select_option("[name=zone]", "Europe/Paris")
    await page.fill("[name=from]", "22:30")
    check("heures calmes", await until(lambda: bridge.has("from=1350"), 5))
    await app.picture("heures")
    await app.tab("horloge")
    await page.fill("[name=name]", "Horloge du salon d’été")
    await page.keyboard.press("Enter")
    check("nom, ramene a 24 octets", await until(lambda: bridge.has("name=Horloge du salon d’ét"), 5) and await app.text("#nom") == "Horloge du salon d’ét")

    print("meteo")
    await app.tab("meteo")
    await page.type("#ville", "Lyon", delay=60)
    check("recherche de ville", await until(lambda: page.locator("#villes button").count(), 8))
    await app.picture("villes")
    await page.click("#villes button >> nth=0")
    check("releve affiche", await app.says("#temps", "Temps actuel", 30), await app.text("#temps"))
    await page.click("text=Orage")
    await asyncio.sleep(0.5)
    images = {str(await bridge.ask("image")) for _ in range(14)}
    check("l'essai d'un orage anime les LED", len(images) > 5)
    await app.picture("orage")

    print("coupures")
    await page.evaluate("window.lien = 'known'")
    await bridge.ask("disconnect")
    check("liaison perdue", await app.says("#etat", "Liaison perdue", 5))
    await app.tab("affichage")
    await page.check("[value=eef4ff]")
    check("elle reprend d'elle-meme", await app.says("#etat", "Reliée", 25))
    check("le reglage change entre-temps arrive", await until(lambda: bridge.has("color=eef4ff"), 5))
    await page.evaluate("window.coupure = true")
    await page.check("[value=ffdcae]")
    check("une coupure pendant l'envoi", await app.says("#etat", "Liaison perdue", 5) and await app.says("#etat", "Reliée", 25))
    check("le reglage repart avec la liaison", await until(lambda: bridge.has("color=ffdcae"), 5))
    await app.tab("horloge")
    await page.click("#tout-effacer")
    check("tout effacer coupe la liaison", await app.says("#etat", "Liaison perdue", 8))
    await page.evaluate("window.lien = ''")
    check("l'horloge redevenue neuve s'appaire a nouveau", await app.says("#etat", "Reliée", 40) and await until(lambda: bridge.has("color=fff3e2"), 5))

    print("second telephone")
    other = await open_app()
    await other.page.click("#relier")
    check("refuse, avec la marche a suivre", await other.says("#conseil", "L’horloge n’a pas accepté"))
    await other.picture("refus")
    await bridge.ask("press", 12, 3.3)
    await other.page.evaluate("window.lien = 'mac'")
    await other.page.click("#relier")
    check("accepte apres 5 et 60, meme si la lecture echoue pendant l'appairage", await other.says("#etat", "Reliée", 30))
    check("une horloge deja reglee ouvre sur Affichage", await other.page.is_visible("#affichage"))
    for tab in (app, other):
        faults = await tab.page.evaluate("window.fautes")
        check("une operation Bluetooth a la fois", not faults, " | ".join(faults))


def ready(clock: subprocess.Popen) -> bool:
    for line in clock.stdout:
        if line.startswith("pont ouvert"):
            return True
        print(line, end="")
    return False


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", type=pathlib.Path)
    args = ap.parse_args()
    if args.images:
        args.images.mkdir(parents=True, exist_ok=True)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    clock = subprocess.Popen([sys.executable, HERE.parent / "tools" / "construire.py", "--pont"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    if not ready(clock):
        return clock.wait() or 1
    errors = []
    async with async_playwright() as p, websockets.connect("ws://127.0.0.1:5561", max_size=None) as socket:
        bridge = Bridge(socket)
        browser = await p.chromium.launch(channel="chrome")
        context = await browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, service_workers="block", locale="fr-FR", timezone_id="Europe/Paris")

        async def open_app() -> App:
            page = await context.new_page()
            bridge.pages.append(page)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
            await page.expose_function("pont", functools.partial(bridge.relay, len(bridge.pages) - 1))
            await page.add_init_script(path=str(HERE / "bluetooth.js"))
            await page.goto(f"http://127.0.0.1:{server.server_port}/app/")
            await page.wait_for_selector("#relier")
            return App(page, args.images)

        try:
            await story(bridge, open_app)
        except Exception as e:
            check(f"l'essai s'est interrompu : {type(e).__name__} {e}", False)
        check("aucune erreur dans la page", not errors, " | ".join(errors[:3]))
        await browser.close()
    print(clock.stdout.read(), end="")
    print(f"{len(failures)} echec(s)")
    return 1 if failures else clock.wait()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
