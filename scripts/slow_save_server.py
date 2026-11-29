"""Test helper: run the backend with slow vote saves.
VOTE_SAVE_DELAY=1.0 PYTHONPATH=scripts DATABASE_URL=sqlite+aiosqlite:///./slow.db CONFIG_PATH=scripts/slow_save.yml \
  uvicorn slow_save_server:app --port 8000   (run from backend/)
then: python scripts/slow_save_check.py 8000 ./slow.db
Expect with a 1.0 s delay: results appear about 1 s after the deadline and all 3 votes are in the database.
With a 5.0 s delay the 3 s wait times out (a warning is logged) and the game goes on.
"""
import os, asyncio
import app.game as g
from app import models
_orig = g._save
D = float(os.environ.get("VOTE_SAVE_DELAY", "0"))
async def slow(*objs):
    if any(isinstance(o, models.Vote) for o in objs) and D:
        await asyncio.sleep(D)
    return await _orig(*objs)
g._save = slow
from app.main import app
