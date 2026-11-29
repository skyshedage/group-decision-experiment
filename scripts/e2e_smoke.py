import asyncio, json, httpx, websockets, sys
async def player(name, port, out):
    async with httpx.AsyncClient() as c:
        tok=(await c.post(f"http://127.0.0.1:{port}/api/join")).json()["token"]
    seen=set(); last=None
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws?token={tok}") as ws:
        async for raw in ws:
            s=json.loads(raw); last=s
            key=(s["phase"],s["round"])
            if key not in seen:
                seen.add(key); out.append((name,s["phase"],s["round"]))
                if s["phase"]=="chat":
                    await ws.send(json.dumps({"type":"chat","text":f"Hi from {name}, I suggest Player B"}))
                if s["phase"]=="vote":
                    await ws.send(json.dumps({"type":"vote","candidate":1}))
            if s["phase"] in("final","aborted"): break
    return last
async def main(port,n):
    out=[]
    res=await asyncio.gather(*[player(f"h{i}",port,out) for i in range(n)])
    print(out[:12]); l=res[0]
    print("winner",l["winner"],"totals",l["totals"],"msgs",len(l["messages"]))
    print(json.dumps(l)[:400])
    assert "kind" not in json.dumps(l) and '"ai"' not in json.dumps(l).lower()
asyncio.run(main(int(sys.argv[1]),int(sys.argv[2])))
