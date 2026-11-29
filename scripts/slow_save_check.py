import asyncio, json, httpx, websockets, sys, time, sqlite3
port=int(sys.argv[1]); db=sys.argv[2]
async def main():
    async with httpx.AsyncClient() as c:
        t=(await c.post(f"http://127.0.0.1:{port}/api/join")).json()["token"]
    w=await websockets.connect(f"ws://127.0.0.1:{port}/ws?token={t}")
    while True:
        s=json.loads(await w.recv())
        if s["phase"]=="vote": break
    t0=time.time(); sent=False; first_res=None
    while True:
        try: s=json.loads(await asyncio.wait_for(w.recv(),0.1))
        except asyncio.TimeoutError: s={"phase":"vote"}
        if not sent and time.time()-t0>=2.7:
            await w.send(json.dumps({"type":"vote","candidate":1})); sent=True; tv=time.time()-t0
        if s["phase"]!="vote" and first_res is None:
            first_res=time.time()-t0
            rows=sqlite3.connect(db).execute("select count(*) from votes").fetchone()[0]
            res=s.get("results",{}).get("1")
            print("vote sent at %.1fs after vote start; phase '%s' at %.1fs; DB vote rows at that moment: %s; round-1 counts %s; my_votes %s"%(tv,s["phase"],first_res,rows,res,s.get("my_votes")))
        if s.get("phase")=="done" or s.get("winner") is not None: break
    time.sleep(0.2)
    print("final DB vote rows:",sqlite3.connect(db).execute("select count(*) from votes").fetchone()[0],"winner",s.get("winner"))
asyncio.run(main())
