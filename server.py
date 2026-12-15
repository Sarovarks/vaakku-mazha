"""Vaakku Mazha - online 2 player race server (WebSocket).

Both players get the same seed, so the same words fall for both. Each
browser runs its own game; the server only relays progress, combo attacks
and who flooded first. It also serves index.html so the Render/Worker
link opens the full game.
"""
import asyncio
import json
import os
import random
import time
from http import HTTPStatus
from pathlib import Path

import websockets
from websockets.datastructures import Headers
from websockets.http11 import Response

PORT = int(os.environ.get("PORT", 8765))
PAGE = Path(__file__).with_name("index.html")
CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I/L look-alikes
MODES = ("sentence", "daily", "tech", "mix")
SPEEDS = ("easy", "medium", "hard")
MAX_PLAYERS = 2
ROOMS = {}


class Room:
    def __init__(self, code, mode, speed):
        self.code, self.mode, self.speed = code, mode, speed
        self.players = []          # [{"ws", "name"}], players[0] is host
        self.playing = False
        self.over = False
        self.game = 0
        self.stats = {}            # name -> latest progress
        self.rematch = set()

    def names(self):
        return [p["name"] for p in self.players]

    def by_ws(self, ws):
        return next((p for p in self.players if p["ws"] is ws), None)

    def unique(self, name):
        base, n = name, 2
        while name in self.names():
            name = f"{base} {n}"
            n += 1
        return name

    def start(self):
        self.game += 1
        self.playing, self.over = True, False
        self.rematch = set()
        self.stats = {n: {"score": 0, "level": 1, "water": 0, "combo": 0, "wpm": 0, "done": 0, "acc": 100}
                      for n in self.names()}
        return {"type": "start", "seed": random.randrange(1, 2**31), "mode": self.mode, "speed": self.speed,
                "players": self.names(), "game": self.game}


async def send(ws, data):
    try:
        await ws.send(json.dumps(data))
    except websockets.ConnectionClosed:
        pass


async def broadcast(room, data, skip=None):
    for p in list(room.players):
        if p["ws"] is not skip:
            await send(p["ws"], data)


async def lobby(room):
    for p in list(room.players):
        await send(p["ws"], {"type": "lobby", "you": p["name"], "code": room.code, "players": room.names(),
                             "host": room.players[0]["name"], "mode": room.mode, "speed": room.speed,
                             "max": MAX_PLAYERS})


async def finish(room, loser, reason):
    if room.over:
        return
    room.over = True
    winner = next((n for n in room.names() if n != loser), None)
    await broadcast(room, {"type": "result", "winner": winner, "loser": loser, "reason": reason, "stats": room.stats})


def clean_stats(raw):
    out = {}
    for k in ("score", "level", "water", "combo", "wpm", "done", "acc"):
        v = raw.get(k, 0) if isinstance(raw, dict) else 0
        out[k] = int(v) if isinstance(v, (int, float)) and 0 <= v < 10**9 else 0
    return out


async def leave(room, ws):
    p = room.by_ws(ws)
    if p is None:
        return
    room.players.remove(p)
    room.rematch.discard(p["name"])
    if not room.players:
        ROOMS.pop(room.code, None)
        return
    if room.playing:
        if not room.over:
            room.stats.setdefault(p["name"], {})
            await finish(room, p["name"], "left")
        await broadcast(room, {"type": "opponent_left", "name": p["name"]})
        room.playing = False                     # room stays open; the client asks for the lobby when ready
    else:
        await lobby(room)


async def handler(ws):
    room = None
    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            kind = msg.get("type")
            name = str(msg.get("name", "Player")).strip()[:16] or "Player"

            if kind == "create" and room is None:
                mode = msg.get("mode") if msg.get("mode") in MODES else "daily"
                speed = msg.get("speed") if msg.get("speed") in SPEEDS else "medium"
                code = "".join(random.choices(CODE_CHARS, k=4))
                while code in ROOMS:
                    code = "".join(random.choices(CODE_CHARS, k=4))
                room = Room(code, mode, speed)
                room.players.append({"ws": ws, "name": name})
                ROOMS[code] = room
                await send(ws, {"type": "welcome", "code": code, "you": name})
                await lobby(room)

            elif kind == "join" and room is None:
                target = ROOMS.get(str(msg.get("code", "")).strip().upper())
                if target is None:
                    await send(ws, {"type": "error", "message": "Ee code-il room illa. Code onnu koodi nokku — "
                                    "server restart aayaal room pokum, appol pudhiya room undaakkanam."})
                elif target.playing:
                    await send(ws, {"type": "error", "message": "Aa room-il race nadakkunnu. Kazhinjittu join cheyyu."})
                elif len(target.players) >= MAX_PLAYERS:
                    await send(ws, {"type": "error", "message": "Room full aanu (2/2)."})
                else:
                    room = target
                    you = room.unique(name)
                    room.players.append({"ws": ws, "name": you})
                    await send(ws, {"type": "welcome", "code": room.code, "you": you})
                    await lobby(room)

            elif room is None:
                continue

            elif kind == "start" and not room.playing:
                if room.players[0]["ws"] is not ws:
                    await send(ws, {"type": "error", "message": "Host-inu mathrame start cheyyaan pattu"})
                elif len(room.players) < 2:
                    await send(ws, {"type": "error", "message": "Opponent join cheyyaan kaathirikku"})
                else:
                    await broadcast(room, room.start())

            elif kind == "progress" and room.playing and not room.over:
                p = room.by_ws(ws)
                if p:
                    room.stats[p["name"]] = clean_stats(msg)
                    await broadcast(room, {"type": "opp", "name": p["name"], **room.stats[p["name"]]}, skip=ws)

            elif kind == "attack" and room.playing and not room.over:
                p = room.by_ws(ws)
                n = msg.get("n") if isinstance(msg.get("n"), int) else 2
                if p:
                    await broadcast(room, {"type": "attack", "from": p["name"], "n": max(1, min(3, n))}, skip=ws)

            elif kind == "board" and room.playing and not room.over:
                p = room.by_ws(ws)
                now = time.monotonic()
                if p and now - p.get("board_at", 0) > 0.15:     # live view of the words on screen
                    p["board_at"] = now
                    out = []
                    for item in (msg.get("w") if isinstance(msg.get("w"), list) else [])[:24]:
                        if isinstance(item, list) and len(item) in (5, 6) and isinstance(item[0], str):
                            try:
                                out.append([item[0][:24], max(0.0, min(1.2, float(item[1]))), max(0.0, min(1.2, float(item[2]))),
                                            item[3] if item[3] in ("", "gold", "slow", "ice", "fire") else "",
                                            max(0, min(24, int(item[4]))),
                                            max(0.0, min(2.0, float(item[5]))) if len(item) == 6 else 0.0])
                            except (TypeError, ValueError):
                                pass
                    await broadcast(room, {"type": "opp_board", "w": out}, skip=ws)

            elif kind == "dead" and room.playing and not room.over:
                p = room.by_ws(ws)
                if p:
                    room.stats[p["name"]] = clean_stats(msg)
                    await finish(room, p["name"], "flood")

            elif kind == "rematch" and room.playing and room.over:
                p = room.by_ws(ws)
                if p and len(room.players) == 2:
                    room.rematch.add(p["name"])
                    if room.rematch >= set(room.names()):
                        await broadcast(room, room.start())
                    else:
                        await broadcast(room, {"type": "rematch_wait", "ready": sorted(room.rematch)})

            elif kind == "lobby_req" and not room.playing:
                await lobby(room)

            elif kind == "leave":
                await leave(room, ws)
                room = None

    except websockets.ConnectionClosed:
        pass
    finally:
        if room is not None:
            await leave(room, ws)


def process_request(connection, request):
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None
    if request.path.split("?")[0] in ("/", "/index.html") and PAGE.exists():
        body = PAGE.read_bytes()
        ctype = "text/html; charset=utf-8"
    else:
        body, ctype = b"ok\n", "text/plain; charset=utf-8"
    headers = Headers({"Content-Type": ctype, "Content-Length": str(len(body)), "Cache-Control": "no-store"})
    return Response(HTTPStatus.OK.value, HTTPStatus.OK.phrase, headers, body)


async def serve(host="0.0.0.0", port=PORT):
    return await websockets.serve(handler, host, port, process_request=process_request)


async def main():
    srv = await serve()
    print(f"Vaakku Mazha server on port {PORT} — http://localhost:{PORT}")
    await srv.wait_closed()


if __name__ == "__main__":
    asyncio.run(main())
