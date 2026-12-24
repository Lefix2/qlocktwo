"""Essai de bout en bout, sans horloge : le programme entier tourne dans QEMU et des telephones virtuels (Bumble) l'utilisent.
Le code d'appairage et l'heure sont lus sur l'image envoyee aux LED, comme on les lirait sur la facade.

    python firmware/tools/construire.py --essai

construit la version emulee et lance ce fichier dans le conteneur, avec le dossier de construction. Avec --pont, l'horloge
et les telephones se laissent conduire par un navigateur au lieu de derouler l'essai.
"""
import argparse
import asyncio
import datetime as dt
import glob
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zoneinfo

from bumble import hci
from bumble.controller import Controller
from bumble.core import UUID, AdvertisingData, ProtocolError
from bumble.device import Device, Peer
from bumble.hci import Address
from bumble.host import Host
from bumble.keys import MemoryKeyStore
from bumble.link import LocalLink
from bumble.pairing import PairingConfig, PairingDelegate
from bumble.transport import open_transport
from bumble.transport.common import AsyncPipeSink

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import gen_tables  # noqa: E402

HCI_PORT = 5562
LIGHT, ONE, FIVE, SIXTY = 1, 2, 4, 8                        # boutons
SERVICE = "56060f40-29e1-4b59-b899-4340dd451354"
NAMES = {"settings": 1, "state": 2, "command": 3, "networks": 4}
SMALL = ["7 5 5 5 7", "2 6 2 2 7", "7 1 7 4 7", "7 1 7 1 7", "5 5 7 1 1", "7 4 7 1 7", "7 4 7 5 7", "7 1 1 1 1", "7 5 7 5 7", "7 5 7 1 7"]
LANGS = {lang["code"]: lang for lang in gen_tables.languages()}
ORDER = gen_tables.led_order()
PARIS = zoneinfo.ZoneInfo("Europe/Paris")
results = []


def check(what: str, ok: bool, more: str = "") -> bool:
    results.append((what, bool(ok)))
    print(f"  {'ok   ' if ok else 'ECHEC'}  {what}{'  ' + more if more else ''}", flush=True)
    return bool(ok)


class Antenna(Controller):
    """La radio de l'horloge : le controleur virtuel de Bumble, plus les commandes qui lui manquent."""

    # la liaison virtuelle ne reconnait un emetteur qu'a cette adresse, alors que l'horloge emploie son adresse publique
    random_address = property(lambda self: self.public_address, lambda self, value: None)
    push = None

    def send_hci_packet(self, packet):
        """Le port serie de QEMU garde parfois les derniers octets recus jusqu'aux suivants : un paquet vide les pousse."""
        super().send_hci_packet(packet)
        if self.push:
            self.push.cancel()
        empty = hci.HCI_Number_Of_Completed_Packets_Event(connection_handles=[0xEFF], num_completed_packets=[0])
        self.push = asyncio.get_running_loop().call_later(0.02, super().send_hci_packet, empty)

    def on_hci_read_remote_version_information_command(self, command):
        self._send_hci_command_status(hci.HCI_COMMAND_STATUS_PENDING, command.op_code)
        self.send_hci_packet(hci.HCI_Read_Remote_Version_Information_Complete_Event(
            status=0, connection_handle=command.connection_handle, version=13, manufacturer_name=0xFFFF, subversion=0))

    def on_hci_le_set_data_length_command(self, command):
        return hci.HCI_StatusAndConnectionHandleReturnParameters(hci.HCI_ErrorCode.SUCCESS, command.connection_handle)

    def on_hci_le_remove_device_from_resolving_list_command(self, command):
        self.send_hci_packet(hci.HCI_Command_Complete_Event(
            num_hci_command_packets=1, command_opcode=command.op_code, return_parameters=hci.HCI_StatusReturnParameters(status=hci.HCI_ErrorCode.SUCCESS)))


class Clock:
    """L'horloge : le programme dans QEMU, vu par son port serie."""

    async def start(self, flash: pathlib.Path):
        qemu = shutil.which("qemu-system-xtensa") or glob.glob("/opt/esp/tools/qemu-xtensa/*/qemu/bin/qemu-system-xtensa")[0]
        self.process = await asyncio.create_subprocess_exec(
            qemu, "-nographic", "-machine", "esp32s3", "-drive", f"file={flash},if=mtd,format=raw", "-nic", "user,model=open_eth", "-monitor", "none",
            "-serial", "stdio", "-serial", f"tcp:127.0.0.1:{HCI_PORT},server,nowait", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        self.log, self.news = [], asyncio.Event()
        self.reader = asyncio.create_task(self._read())

    async def plug_radio(self, radio: LocalLink):
        self.port = await open_transport(f"tcp-client:127.0.0.1:{HCI_PORT}")
        self.antenna = Antenna("horloge", host_source=self.port.source, host_sink=self.port.sink, link=radio, public_address="24:0A:C4:00:00:01")

    async def unplug_radio(self, radio: LocalLink):
        if self.antenna.push:
            self.antenna.push.cancel()
        radio.remove_controller(self.antenna)
        await self.port.close()

    async def _read(self):
        while line := await self.process.stdout.readline():
            self.log.append(line.decode(errors="replace").rstrip())
            self.news.set()

    async def wait(self, pattern: str, timeout: float = 10, since: int = 0) -> re.Match:
        end = time.monotonic() + timeout
        while True:
            for line in self.log[since:]:
                if m := re.search(pattern, line):
                    return m
            self.news.clear()
            await asyncio.wait_for(self.news.wait(), max(end - time.monotonic(), 0.01))

    async def send(self, line: str):
        self.process.stdin.write((line + "\n").encode())
        await self.process.stdin.drain()

    async def press(self, buttons: int, seconds: float = 0.15):
        await self.send(f"b {buttons}")
        await asyncio.sleep(seconds)
        await self.send("b 0")
        await asyncio.sleep(0.15)

    async def image(self) -> tuple[bool, list[tuple[int, int, int, int]]]:
        """LED sous tension ou non, puis (rouge, vert, bleu, blanc) de chaque case et de chaque point."""
        since = len(self.log)
        await self.send("f")
        m = await self.wait(r"^IMAGE (\d) ([0-9a-f]{912})$", since=since)
        raw = bytes.fromhex(m[2])
        return m[1] == "1", [(raw[4 * led + 1], raw[4 * led], raw[4 * led + 2], raw[4 * led + 3]) for led in ORDER]

    async def lit(self) -> set[int]:
        return {i for i, led in enumerate((await self.image())[1]) if max(led) > 12}

    async def shows(self, lang: str, hour: int, minute: int, timeout: float = 5) -> bool:
        """Vrai des que les lettres et les points donnent exactement cette heure."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if await self.lit() == cells(lang, hour, minute):
                return True
            await asyncio.sleep(0.2)
        return False

    async def code(self) -> int:
        """Le code a six chiffres, lu sur les lettres."""
        for _ in range(40):
            lit = await self.lit()
            digits = [SMALL.index(s) if (s := " ".join(str(sum(4 >> c for c in range(3) if (top + r) * 11 + left + c in lit)) for r in range(5))) in SMALL else None
                      for top in (0, 5) for left in (0, 4, 8)]
            if None not in digits:
                return int("".join(map(str, digits)))
            await asyncio.sleep(0.1)
        raise TimeoutError("aucun code affiche")


def cells(lang: str, hour: int, minute: int) -> set[int]:
    words = LANGS[lang]["words"]
    text = {p for i in LANGS[lang]["phrases"][hour * 12 + minute // 5] for p in range(words[i & 0x7F][0], sum(words[i & 0x7F]))}
    return text | {110 + k for k in range(minute % 5)}


class Phone(PairingDelegate):
    """Un telephone : il ne connait de l'horloge que ce que dit la radio, et tape le code qu'on lui donne."""

    def __init__(self, radio: LocalLink, number: int, read_code):
        super().__init__(PairingDelegate.DISPLAY_OUTPUT_AND_KEYBOARD_INPUT)
        address = ":".join([f"C{number}"] * 6)
        controller = Controller(f"telephone {number}", link=radio, public_address=address)
        self.device = Device(name=f"telephone {number}", address=Address(address), host=Host(controller, AsyncPipeSink(controller)))
        self.device.keystore = MemoryKeyStore()
        self.device.pairing_config_factory = lambda _: PairingConfig(
            sc=True, mitm=True, bonding=True, delegate=self, identity_address_type=PairingConfig.AddressType.RANDOM)
        self.read_code, self.connection, self.heard, self.gone = read_code, None, [], asyncio.Event()

    async def get_number(self) -> int | None:
        return await self.read_code()

    async def find(self) -> Address:
        found = asyncio.get_running_loop().create_future()

        def on_advertisement(a):
            if UUID(SERVICE) in (a.data.get(AdvertisingData.COMPLETE_LIST_OF_128_BIT_SERVICE_CLASS_UUIDS) or []) and not found.done():
                found.set_result(a.address)

        self.device.on("advertisement", on_advertisement)
        await self.device.start_scanning()
        try:
            return await asyncio.wait_for(found, 10)
        finally:
            await self.device.stop_scanning()

    async def connect(self, address: Address, mtu: int | None = 517):
        await self.find()                                   # la liaison virtuelle, elle, n'attend pas que l'horloge s'annonce
        self.gone.clear()
        self.connection = await self.device.connect(address)
        self.connection.on("disconnection", lambda *_: self.gone.set())
        self.peer = Peer(self.connection)
        if mtu:
            await self.peer.request_mtu(mtu)
        await self.peer.discover_services()
        await self.peer.discover_characteristics()
        self.values = {k: self.peer.get_characteristics_by_uuid(UUID(SERVICE.replace("0f40", f"0f4{v}")))[0] for k, v in NAMES.items()}

    async def read(self, name: str) -> dict[str, str]:
        text = bytes(await self.values[name].read_value()).decode()
        return dict(line.split("=", 1) for line in text.splitlines()) if name != "networks" else text.splitlines()

    async def write(self, name: str, text: str) -> bool:
        try:
            await self.values[name].write_value(text.encode(), with_response=True)
            return True
        except ProtocolError:
            return False

    async def until(self, timeout: float = 20, **wanted) -> dict[str, str]:
        """Lit l'etat jusqu'a ce qu'il contienne ces valeurs."""
        end = time.monotonic() + timeout
        while True:
            state = await self.read("state")
            if all(state.get(k) == v for k, v in wanted.items()) or time.monotonic() > end:
                return state
            await asyncio.sleep(0.3)

    async def pair(self) -> bool:
        return await self._try(self.connection.pair())

    async def resume(self) -> bool:
        """Reprend une liaison chiffree avec les cles deja echangees."""
        return await self._try(self.connection.encrypt())

    async def _try(self, action) -> bool:
        try:
            await asyncio.wait_for(action, 20)
            return True
        except (Exception, asyncio.CancelledError):         # refus, ou liaison coupee par l'horloge
            return False

    async def leave(self):
        if not self.gone.is_set():
            await self.connection.disconnect()


async def story(clock: Clock, radio: LocalLink, internet: bool):
    one, two, idle = (Phone(radio, n, clock.code) for n in (1, 2, 3))
    for phone in (one, two, idle):
        await phone.device.power_on()

    print("premier demarrage")
    frames = [await clock.lit() for _ in range(8) if not await asyncio.sleep(0.15)]
    check("heure inconnue : les quatre points clignotent", {110, 111, 112, 113} in frames and set() in frames)
    address = await one.find()
    check("l'horloge s'annonce, avec son nom", b"\x08\x09Horloge" in bytes(clock.antenna.le_legacy_advertiser.scan_response_data))

    print("appairage")
    await idle.connect(address)                             # celui-ci ne fera rien : l'horloge doit le congedier
    idle_since = time.monotonic()
    await one.connect(address)
    try:
        await one.read("settings")
        refused = False
    except ProtocolError as e:
        refused = e.error_code == 5                         # authentification insuffisante
    check("sans appairage, rien n'est lisible", refused and not await one.write("command", "test=leds"))
    one.read_code, right = (lambda: wrong_code(clock)), one.read_code
    check("un code faux est refuse", not await one.pair())
    await asyncio.sleep(1)
    await one.leave()
    one.read_code = right
    await one.connect(address)
    check("le code lu sur les lettres appaire le telephone", await one.pair() and one.connection.is_encrypted and one.connection.authenticated)
    state = await one.until(phones="1")
    check("l'horloge compte un telephone", state["phones"] == "1", f"{state}")
    await one.values["state"].subscribe(lambda v: one.heard.append(bytes(v).decode()))

    print("reglages")
    settings = await one.read("settings")
    check("les reglages se lisent", settings["lang"] == "fr" and settings["tz"].startswith("CET") and len(settings) == 18)
    check("une valeur impossible est refusee", not await one.write("settings", "bright=50\nlang=zz") and (await one.read("settings"))["bright"] == "0")
    check("un reglage s'enregistre", await one.write("settings", "show=off\nbright=80\nnight=same\nname=Salon") and (await one.read("settings"))["bright"] == "80")

    print("heure et boutons")
    noon = dt.datetime(2026, 12, 24, 16, 17, 20, tzinfo=PARIS)
    await one.write("command", f"time={int(noon.timestamp() * 1000)}")
    check("le telephone met l'horloge a l'heure", await clock.shows("fr", 16, 17))
    await clock.press(FIVE)
    check("bouton 5 : cinq minutes de plus", await clock.shows("fr", 16, 22))
    await clock.press(ONE)
    check("bouton 1 : une minute de plus", await clock.shows("fr", 16, 23))
    one.heard.clear()
    await clock.press(LIGHT)
    check("bouton lumiere : 60 %, et le telephone est prevenu", (await one.read("settings"))["bright"] == "60" and "settings" in one.heard, f"{one.heard}")
    await clock.press(LIGHT | SIXTY, 3.3)
    await clock.press(LIGHT)                                # langue suivante
    await clock.press(LIGHT)
    await clock.press(SIXTY)
    check("lumiere + 60 maintenus : choix de la langue", (await one.read("settings"))["lang"] == "en" and await clock.shows("en", 16, 23), (await one.read("settings"))["lang"])
    await clock.press(LIGHT, 3.3)
    await asyncio.sleep(0.4)
    check("lumiere maintenu : secondes en grands chiffres", len(await clock.lit() & set(range(11, 88))) > 12 and not await clock.lit() & set(range(0, 11)))
    await clock.press(ONE)
    await one.write("settings", "lang=fr")
    check("retour a l'heure", await clock.shows("fr", 16, 23))

    print("animations")
    await one.write("command", "try=storm,100,30,0,0,20")
    seen = [await clock.lit() for _ in range(25) if not await asyncio.sleep(0.12)]
    text = cells("fr", 16, 23)
    check("orage : d'autres lettres s'eclairent, l'heure reste", all(text <= s or len(text - s) == 0 for s in seen) and len(set(map(frozenset, seen))) > 8, f"{max(map(len, seen))} cases au plus")
    await one.write("command", "try=none,0,0,0,0,0")
    check("puis tout redevient calme", await clock.shows("fr", 16, 23))

    print("second telephone")
    await two.connect(address)
    check("appairage ferme : refuse, sans code affiche", not await two.pair() and await clock.shows("fr", 16, 23))
    await asyncio.wait_for(two.gone.wait(), 5)
    await clock.press(FIVE | SIXTY, 3.3)
    await asyncio.sleep(0.6)
    mark = {i for i, (r, g, b, w) in enumerate((await clock.image())[1]) if b > max(r, w, 5)}
    check("5 + 60 maintenus : le signe Bluetooth, en bleu", {5, 16, 49, 60, 93} <= mark and len(mark) == 19, f"{sorted(mark)}")
    await two.connect(address, mtu=None)                    # petits paquets : la lecture se fait en plusieurs morceaux
    check("le second telephone s'appaire", await two.pair() and (await two.until(phones="2"))["phones"] == "2")
    check("lecture en morceaux identique", await two.read("settings") == await one.read("settings"))
    long = "place=" + "é" * 20 + "\nzone=" + "z" * 40 + "\nname=" + "n" * 24
    one.heard.clear()
    check("ecriture en morceaux, l'autre telephone est prevenu", await two.write("settings", long) and (await one.read("settings"))["place"] == "é" * 20 and "settings" in one.heard)
    await two.write("settings", "place=\nzone=Europe/Paris\nname=Salon")
    await two.leave()

    print("Wi-Fi")
    one.heard.clear()
    await one.write("command", "scan=1")
    await asyncio.sleep(1)
    networks = await one.read("networks")
    check("liste des reseaux", len(networks) == 3 and networks[1] == "-61,1,Voisin = 2" and "networks" in one.heard, f"{networks}")
    await one.write("command", "wifi=absent\npass=motdepasse")
    check("reseau introuvable", (await one.until(wifi="absent"))["wifi"] == "absent")
    await one.write("command", "wifi=Maison\npass=mauvais mot de passe")
    check("mot de passe refuse", (await one.until(wifi="refused"))["wifi"] == "refused")
    check("mot de passe trop court", not await one.write("command", "wifi=Maison\npass=court"))
    await one.write("command", "wifi=Maison\npass=un bon mot de passe")
    state = await one.until(wifi="on")
    check("relie", state["wifi"] == "on" and state["ssid"] == "Maison")
    check("le mot de passe ne se relit pas", "bon mot" not in str(state) + str(await one.read("settings")) + "\n".join(clock.log))
    if internet:
        state = await one.until(source="internet", timeout=30)
        now = dt.datetime.now(PARIS)
        check("l'heure vient d'Internet", state["source"] == "internet" and abs(int(state["time"]) - time.time()) <= 2, f"ecart {int(state['time']) - time.time():+.1f} s")
        check("et s'affiche", await clock.shows("fr", now.hour, now.minute, 65))
        await one.write("settings", "zone=Australia/Lord_Howe\ntz=<+1030>-10:30<+11>-11,M10.1.0,M4.1.0")
        there = dt.datetime.now(zoneinfo.ZoneInfo("Australia/Lord_Howe"))
        check("un autre fuseau", await clock.shows("fr", there.hour, there.minute, 10), f"{there:%H:%M}")
        await one.write("settings", "zone=Europe/Paris\ntz=CET-1CEST,M3.5.0,M10.5.0/3")
        await one.write("command", "time=1767225600000")
        await asyncio.sleep(0.5)
        check("le telephone ne la derange plus", abs(int((await one.read("state"))["time"]) - time.time()) <= 2)
        await one.write("settings", "show=always\nlat=48.86\nlon=2.35")
        end = time.monotonic() + 40
        while "code" not in (state := await one.read("state")) and time.monotonic() < end:
            await asyncio.sleep(0.5)
        check("la meteo arrive", "code" in state and -60 < float(state["temp"]) < 60, " ".join(f"{k}={state.get(k)}" for k in ("code", "temp", "wind", "day")))
        await one.write("settings", "show=off")
        await asyncio.sleep(1)
        check("animations coupees : plus de meteo", "code" not in await one.until(timeout=12, code=None))

    print("telephone muet")
    left = 60 - (time.monotonic() - idle_since)
    try:
        await asyncio.wait_for(idle.gone.wait(), max(left, 1))
    except asyncio.TimeoutError:
        pass
    check("une liaison sans appairage est coupee", idle.gone.is_set())

    print("redemarrage")
    await one.write("settings", "night=off\nfrom=0\nto=1439\nbright=40")
    await asyncio.sleep(3)
    check("heures calmes, LED eteintes : alimentation coupee", (await clock.image())[0] is False or not await asyncio.sleep(3) and (await clock.image())[0] is False)
    await clock.press(ONE)
    check("un appui rallume l'heure", (await clock.image())[0] is True)
    await one.write("settings", "night=same")
    await asyncio.sleep(2.6)
    await one.leave()
    since = len(clock.log)
    await clock.unplug_radio(radio)                         # sinon le port serie de QEMU se bloque pendant le redemarrage
    await clock.send("r")
    await clock.wait(r"app_main\(\)", 20, since)
    await clock.plug_radio(radio)
    await clock.wait(r"« Salon », 2 telephone", 25, since)
    await one.connect(address)
    resumed = await one.resume()
    settings, state = await one.read("settings"), await one.read("state")
    check("telephone reconnu, reglages gardes", resumed and settings["bright"] == "40" and settings["name"] == "Salon" and state["phones"] == "2")
    # le compteur de QEMU qui sert de puce derive un peu pendant un redemarrage
    check("la puce a garde l'heure", state["source"] in ("chip", "internet") and (not internet or abs(int(state["time"]) - time.time()) <= 5), f"{state['source']}, ecart {int(state['time']) - time.time():+.1f} s")

    print("oubli")
    await one.write("command", "forget=all")
    await asyncio.wait_for(one.gone.wait(), 5)
    await one.connect(address)
    check("apres « tout oublier », le telephone n'est plus reconnu", not await one.resume())
    since = len(clock.log)
    await clock.send("m")
    memory = (await clock.wait(r"^MEMOIRE (.*)", since=since))[1].split()
    margins = dict(m.split("=") for m in memory[2:])
    check("chaque tache garde une marge de pile", len(margins) >= 5 and all(int(v) >= 700 for v in margins.values()), " ".join(memory))


async def wrong_code(clock: Clock) -> int:
    return (await clock.code() + 1) % 1000000


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("build", type=pathlib.Path)
    ap.add_argument("--sans-internet", action="store_true")
    ap.add_argument("--pont", action="store_true")
    args = ap.parse_args()
    clock = Clock()
    with tempfile.TemporaryDirectory() as tmp:
        flash = pathlib.Path(tmp) / "flash.bin"
        subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32s3", "merge-bin", "--pad-to-size", "8MB", "-o", str(flash), "@flash_args"], cwd=args.build, check=True, stdout=subprocess.DEVNULL)
        await clock.start(flash)
        try:
            await clock.wait(r"app_main\(\)", 20)
            radio = LocalLink()
            await clock.plug_radio(radio)
            await clock.wait(r"« Horloge », 0 telephone", 20)
            if args.pont:
                import pont

                async def typed() -> int:                   # le temps de recopier six chiffres
                    await asyncio.sleep(3)
                    return await clock.code()
                phones = [Phone(radio, n, typed) for n in (1, 2)]
                for phone in phones:
                    await phone.device.power_on()
                await pont.serve(clock, phones)
            else:
                await story(clock, radio, not args.sans_internet)
        except Exception as e:
            check(f"l'essai s'est interrompu : {type(e).__name__} {e}", False)
            import traceback
            traceback.print_exc()
        finally:
            clock.process.kill()
            await clock.process.wait()
            crashes = [line for line in clock.log if re.search(r"Guru|abort\(\)|assert|Backtrace|task_wdt|stack overflow", line)]
            check("aucun plantage", not crashes, " | ".join(crashes[:3]))
            pathlib.Path(args.build / "journal.txt").write_text("\n".join(clock.log), encoding="utf-8")
    bad = [what for what, ok in results if not ok]
    print(f"{len(results)} controles, {len(bad)} echec(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
