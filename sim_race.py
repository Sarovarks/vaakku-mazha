"""Headless check of the Vaakku Mazha race server: python sim_race.py ."""
import asyncio, json, socket, sys
async def main(d):
    sys.path.insert(0, d); import server, websockets
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    await server.serve("127.0.0.1", port); url = f"ws://127.0.0.1:{port}"
    res = []
    def check(l, ok): res.append(ok); print(("PASS " if ok else "FAIL ") + l)
    class C:
        def __init__(s, ws): s.ws, s.q = ws, asyncio.Queue(); asyncio.create_task(s.r())
        async def r(s):
            try:
                async for m in s.ws: await s.q.put(json.loads(m))
            except Exception: pass
        async def send(s, **m): await s.ws.send(json.dumps(m))
        async def wait(s, t, f=lambda m: True):
            while True:
                m = await asyncio.wait_for(s.q.get(), 5)
                if m["type"] == t and f(m): return m
    a, b, c = [C(await websockets.connect(url)) for _ in range(3)]
    await a.send(type="create", name="Sarovar", mode="tech", speed="hard")
    code = (await a.wait("welcome"))["code"]
    await b.send(type="join", name="Shravan", code=code.lower())
    lob = await a.wait("lobby", lambda m: len(m["players"]) == 2)
    check("lobby has both", lob["players"] == ["Sarovar", "Shravan"] and lob["mode"] == "tech")
    await c.send(type="join", name="Anu", code=code)
    check("third refused", "full" in (await c.wait("error"))["message"])
    await b.send(type="start"); check("guest can't start", "Host" in (await b.wait("error"))["message"])
    await a.send(type="start")
    sa, sb = await a.wait("start"), await b.wait("start")
    check("same seed", sa["seed"] == sb["seed"] and sa["speed"] == "hard")
    await a.send(type="progress", score=120, level=2, water=1, combo=5, wpm=40, done=12, acc=97)
    o = await b.wait("opp"); check("progress relayed", o["name"] == "Sarovar" and o["score"] == 120 and o["water"] == 1)
    await a.send(type="attack", n=2); at = await b.wait("attack"); check("attack relayed", at["n"] == 2 and at["from"] == "Sarovar")
    await b.send(type="dead", score=90, level=2, water=5, combo=0, wpm=30, done=9, acc=90)
    r = await a.wait("result"); check("flood → other wins", r["winner"] == "Sarovar" and r["loser"] == "Shravan" and r["stats"]["Shravan"]["water"] == 5)
    await a.send(type="rematch"); await b.wait("rematch_wait"); await b.send(type="rematch")
    s2 = await a.wait("start"); check("rematch new game", s2["game"] == 2)
    await b.ws.close()
    r = await a.wait("result"); check("leaving mid-race = loss", r["winner"] == "Sarovar" and r["reason"] == "left")
    await a.wait("opponent_left")
    await a.send(type="lobby_req"); lob = await a.wait("lobby"); check("back to room", lob["players"] == ["Sarovar"])
    d2 = C(await websockets.connect(url)); await d2.send(type="join", name="Anu", code=code)
    lob = await a.wait("lobby", lambda m: len(m["players"]) == 2); check("new friend can join", lob["players"][1] == "Anu")
    print(f"{res.count(True)}/{len(res)} passed"); return 0 if all(res) else 1
sys.exit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else ".")))
