"""Prete l'horloge emulee et ses telephones virtuels a un navigateur, par WebSocket : voir application.py.

Un message JSON par ordre : {"id", "phone", "op", ...}. La reponse porte le meme "id", avec "text" ou "error" ; ce qui
arrive sans avoir ete demande porte "event" et "phone".
"""
import asyncio
import json

import websockets
from bumble.core import ProtocolError

UNPAIRED = 5                                                # erreur ATT : la liaison n'est pas appairee


async def serve(clock, phones, port: int = 5561):
    """Rend la main quand le navigateur s'en va."""
    over = asyncio.Event()

    async def session(socket):
        pairing = {}

        async def tell(**message):
            try:
                await socket.send(json.dumps(message))
            except websockets.ConnectionClosed:
                pass

        def event(n, name, **more):
            asyncio.ensure_future(tell(event=name, phone=n, **more))

        async def read(n, name, bond):
            phone = phones[n]
            try:
                return bytes(await phone.values[name].read_value()).decode()
            except ProtocolError as e:
                if e.error_code != UNPAIRED:
                    raise
                if bond == "mac":                           # macOS : la lecture echoue, l'appairage se fait a cote
                    if n not in pairing or pairing[n].done():
                        pairing[n] = asyncio.ensure_future(phone.pair())
                    raise
                if not await (phone.resume() if bond == "known" else phone.pair()):
                    raise                                   # Android : le systeme demande le code, puis refait la lecture
                return bytes(await phone.values[name].read_value()).decode()

        async def obey(order):
            n, op, name, text = order["phone"], order["op"], order.get("name"), order.get("text")
            phone = phones[n]
            if op == "connect":
                await phone.connect(await phone.find())
                phone.connection.on("disconnection", lambda *_: event(n, "gone"))
            elif op == "disconnect":
                await phone.leave()
            elif op == "read":
                return await read(n, name, order.get("bond"))
            elif op == "write":
                await phone.values[name].write_value(text.encode(), with_response=True)
            elif op == "notify":
                await phone.values["state"].subscribe(lambda value: event(n, "value", text=bytes(value).decode()))
            elif op == "press":
                await clock.press(name, text)
            elif op == "image":
                return (await clock.image())[1]

        async def answer(order):
            try:
                await tell(id=order["id"], text=await obey(order))
            except (Exception, asyncio.CancelledError) as e:                   # la liaison s'est coupee, ou l'horloge a refuse
                await tell(id=order["id"], error=f"{type(e).__name__} {e}")

        async for message in socket:
            asyncio.ensure_future(answer(json.loads(message)))
        over.set()

    async with websockets.serve(session, "0.0.0.0", port):
        print("pont ouvert", flush=True)
        await over.wait()
