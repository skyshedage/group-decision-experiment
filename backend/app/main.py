import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import update

from . import models
from .config import load_config
from .db import Base, SessionLocal, engine
from .game import Manager

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as s:  # live state is in memory, so unfinished sessions can't be resumed
        await s.execute(update(models.GameSession)
                        .where(models.GameSession.status.in_(["waiting", "running"]))
                        .values(status="aborted"))
        await s.commit()
    app.state.manager = Manager(load_config())
    yield


app = FastAPI(lifespan=lifespan)


@app.get("/api/health")
async def health():

    return {"ok": True}


@app.post("/api/join")
async def join(request: Request):
    return {"token": await request.app.state.manager.join()}


@app.websocket("/ws")
async def ws(websocket: WebSocket, token: str = ""):
    await websocket.accept()
    entry = websocket.app.state.manager.tokens.get(token)
    if not entry:
        await websocket.close(code=4401)
        return
    game, slot = entry
    game.conns[slot].add(websocket)
    try:
        await websocket.send_json(game.snapshot(slot))  # full state on (re)connect
        while True:
            await game.handle(slot, await websocket.receive_json())
    except (WebSocketDisconnect, ValueError, RuntimeError):
        pass
    finally:
        game.conns[slot].discard(websocket)
        await websocket.app.state.manager.leave(token)
