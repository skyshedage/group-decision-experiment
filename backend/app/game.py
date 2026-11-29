import asyncio
import logging
import random
import secrets
import time
from collections import defaultdict
from dataclasses import asdict

from sqlalchemy import delete, update

from . import models
from .bots import Context, make_bot
from .config import PLAYERS, Config
from .db import SessionLocal
from .voting import count_votes, elect

log = logging.getLogger("game")
SLOTS = list(range(PLAYERS))
MAX_LEN = 280
CHAT_COOLDOWN = 1.0  # seconds between messages from one participant
SEND_TIMEOUT = 2.0   # a slow socket must not stall the game loop
VOTE_SAVE_GRACE = 3.0  # after the vote deadline, wait this long for votes that are still being saved


async def _save(*objs):
    async with SessionLocal() as s:
        s.add_all(objs)
        await s.commit()


async def _discard_vote(sid: int, rnd: int, slot: int):
    try:
        async with SessionLocal() as s:
            await s.execute(delete(models.Vote).where(models.Vote.session_id == sid,
                                                      models.Vote.round == rnd,
                                                      models.Vote.voter_slot == slot))
            await s.commit()
    except Exception:
        log.exception("could not remove a late vote")


async def _set_status(sid: int, status: str, winner: int | None = None):
    async with SessionLocal() as s:
        await s.execute(update(models.GameSession).where(models.GameSession.id == sid)
                        .values(status=status, winner_slot=winner))
        await s.commit()



class Game:
    """One session. Server-authoritative: phases and timers live here, clients only render."""

    def __init__(self, cfg: Config, sid: int):
        self.cfg, self.id = cfg, sid
        kinds = ["human"] * cfg.humans + ["ai"] * cfg.ais
        random.shuffle(kinds)  # which slots are AI is random -> slot gives no hint
        self.free = [s for s, k in enumerate(kinds) if k == "human"]
        self.bots = {s: make_bot(s) for s, k in enumerate(kinds) if k == "ai"}
        self.conns: dict[int, set] = defaultdict(set)
        self.messages: list[dict] = []
        self.votes: dict[int, dict[int, int]] = {}  # round -> voter -> candidate
        self.revealed: list[int] = []               # rounds whose counts are visible
        self.phase, self.round, self.ends_at = "waiting", 0, 0.0
        self.winner, self.totals = None, None
        self.all_voted = asyncio.Event()
        self.inflight = 0  # vote saves in progress
        self.claims: dict[int, set[int]] = {}  # round -> voters with a vote being saved or saved
        self.vote_open = False    # new votes accepted
        self.vote_sealed = True   # votes saved from now on are not counted
        self.idle = asyncio.Event()
        self.idle.set()
        self.task = None
        self.last_post: dict[int, float] = {}
        self.human_slots = set(self.free)
        self.early: set[int] = set()
        self.chat_done = asyncio.Event()

    @classmethod
    async def create(cls, cfg: Config) -> "Game":
        row = models.GameSession(status="waiting", config=asdict(cfg))
        await _save(row)
        g = cls(cfg, row.id)
        await _save(*[models.Participant(session_id=g.id, slot=s, kind="ai") for s in g.bots])
        return g

    async def add_human(self) -> tuple[int, str]:
        slot = self.free.pop(random.randrange(len(self.free)))
        token = secrets.token_urlsafe(16)
        await _save(models.Participant(session_id=self.id, slot=slot, kind="human", token=token))

        return slot, token

    # ---- what clients see (deliberately contains nothing about human/AI) ----
    def snapshot(self, slot: int) -> dict:
        return {
            "you": slot, "phase": self.phase, "round": self.round, "rounds": self.cfg.rounds,
            "players": [{"slot": s, "label": f"Player {chr(65 + s)}"} for s in SLOTS],
            "server_time": time.time(), "ends_at": self.ends_at,
            "messages": self.messages,
            "my_votes": {str(r): v[slot] for r, v in self.votes.items() if slot in v},
            "results": {str(r): count_votes(self.votes[r], SLOTS) for r in self.revealed},
            "totals": self.totals, "winner": self.winner,
            # only this participant's own state; counts would reveal how many humans there are
            "early": {"enabled": self.cfg.early_vote, "mine": slot in self.early},
        }

    async def broadcast(self):
        async def push(slot, sockets, ws):
            try:
                await asyncio.wait_for(ws.send_json(self.snapshot(slot)), SEND_TIMEOUT)
            except Exception:
                sockets.discard(ws)

        await asyncio.gather(*[push(slot, sockets, ws)
                               for slot, sockets in list(self.conns.items())
                               for ws in list(sockets)])

    # ---- actions (same path for humans and bots) ----
    async def handle(self, slot: int, data):
        if not isinstance(data, dict) or slot not in SLOTS:
            return
        if data.get("type") == "chat":
            await self.post(slot, str(data.get("text", "")))
        elif data.get("type") == "end_chat":
            await self.end_chat(slot)
        elif data.get("type") == "vote":
            await self.cast_vote(slot, data.get("candidate"))

    async def post(self, slot: int, text: str):

        text = text.strip()[:MAX_LEN]
        now = time.time()
        if self.phase != "chat" or not text or now - self.last_post.get(slot, 0) < CHAT_COOLDOWN:
            return
        self.last_post[slot] = now
        msg = {"round": self.round, "slot": slot, "text": text, "ts": now}
        try:  # persist first: memory and database must not disagree
            await _save(models.Message(session_id=self.id, round=self.round, slot=slot, text=text))
        except Exception:
            log.exception("could not save message")
            return
        self.messages.append(msg)
        await self.broadcast()

    async def end_chat(self, slot: int):
        """Early end of a discussion round: only when enabled in config.yml and every human agrees."""
        if not self.cfg.early_vote or self.phase != "chat" or slot not in self.human_slots:
            return
        self.early.add(slot)
        if self.early >= self.human_slots:
            self.chat_done.set()
        await self.broadcast()

    async def cast_vote(self, slot: int, cand):
        """A vote is counted only after it was saved, and only while the round is still being counted.
        So a counted vote is always a stored vote."""
        rnd = self.round
        votes = self.votes.get(rnd, {})
        claims = self.claims.setdefault(rnd, set())
        # type check: JSON true/false would otherwise pass as 1/0
        if (self.phase != "vote" or not self.vote_open or type(cand) is not int or cand not in SLOTS
                or slot in votes or slot in claims):
            return  # first vote counts, votes are final
        claims.add(slot)  # claim before awaiting so a double send cannot vote twice
        self.inflight += 1
        self.idle.clear()
        try:
            await _save(models.Vote(session_id=self.id, round=rnd, voter_slot=slot, candidate_slot=cand))
        except Exception:
            log.exception("could not save vote")
            claims.discard(slot)  # nothing was stored and nothing is counted: let the participant retry
            return
        finally:
            self.inflight -= 1
            if self.inflight == 0:
                self.idle.set()
        if self.round == rnd and not self.vote_sealed:
            votes[slot] = cand
            if len(votes) == PLAYERS:
                self.all_voted.set()
            await self.broadcast()
        else:  # saved too late to be counted: remove it so the stored votes match the results
            log.warning("vote of slot %s saved after the round was tallied; removing it", slot)
            await _discard_vote(self.id, rnd, slot)

    # ---- game loop ----
    async def set_phase(self, phase: str, seconds: float):
        self.phase = phase
        self.ends_at = time.time() + seconds if seconds else 0.0
        await self.broadcast()

    def ctx(self, slot: int) -> Context:
        return Context(slot, self.round, SLOTS, list(self.messages))

    async def run(self):
        try:
            await _set_status(self.id, "running")
            for r in range(1, self.cfg.rounds + 1):
                self.round = r
                self.votes[r] = {}

                await self.chat_phase()
                await self.vote_phase()
                self.revealed.append(r)
                if r < self.cfg.rounds:  # intermediate feedback
                    await self.set_phase("results", self.cfg.results_seconds)
                    await asyncio.sleep(self.cfg.results_seconds)
            result = elect(self.votes, SLOTS)
            self.winner, self.totals = result.winner, result.totals
            await _set_status(self.id, "finished", self.winner)
            await self.set_phase("final", 0)
        except Exception:
            log.exception("game %s crashed", self.id)
            self.phase = "aborted"
            await _set_status(self.id, "aborted")
            await self.broadcast()

    async def chat_phase(self):
        self.early.clear()
        self.chat_done.clear()
        await self.set_phase("chat", self.cfg.round_seconds)
        tasks = [asyncio.create_task(self.bot_chat(s)) for s in self.bots]
        try:
            await asyncio.wait_for(self.chat_done.wait(), self.cfg.round_seconds)
        except asyncio.TimeoutError:
            pass  # normal case: the timer ran out
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def vote_phase(self):
        self.all_voted.clear()
        self.vote_open, self.vote_sealed = True, False
        await self.set_phase("vote", self.cfg.vote_seconds)
        tasks = [asyncio.create_task(self.bot_vote(s)) for s in self.bots]
        try:
            await asyncio.wait_for(self.all_voted.wait(), self.cfg.vote_seconds)
        except asyncio.TimeoutError:
            pass  # missing votes = abstentions
        self.vote_open = False  # the deadline: no new votes
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # a vote accepted just before the deadline may still be writing to the database: give it a
        # bounded time, so that it is both stored and counted
        if self.inflight:
            try:
                await asyncio.wait_for(self.idle.wait(), VOTE_SAVE_GRACE)
            except asyncio.TimeoutError:
                log.warning("vote save still running after the grace period; it will not be counted")
        self.vote_sealed = True

    async def bot_chat(self, slot: int):
        bot = self.bots[slot]
        while True:
            await asyncio.sleep(bot.delay())
            try:
                text = await bot.next_message(self.ctx(slot))
                if text:
                    await self.post(slot, text)
            except Exception:
                log.exception("bot %s failed", slot)

    async def bot_vote(self, slot: int):
        await asyncio.sleep(random.uniform(0.5, max(1.0, 0.6 * self.cfg.vote_seconds)))
        try:
            await self.cast_vote(slot, await self.bots[slot].vote(self.ctx(slot)))
        except Exception:
            log.exception("bot %s vote failed", slot)


class Manager:
    """Matchmaking: one open waiting room at a time; it closes when all human slots are filled."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.lock = asyncio.Lock()
        self.waiting: Game | None = None
        self.tokens: dict[str, tuple[Game, int]] = {}


    async def leave(self, token: str):
        """Waiting room only: a participant who closes the page before the game starts frees the slot."""
        async with self.lock:
            entry = self.tokens.get(token)
            if not entry:
                return
            game, slot = entry
            if game is not self.waiting or game.phase != "waiting" or game.conns.get(slot):
                return
            del self.tokens[token]
            game.free.append(slot)
            async with SessionLocal() as s:
                await s.execute(delete(models.Participant).where(
                    models.Participant.session_id == game.id, models.Participant.token == token))
                await s.commit()

    async def join(self) -> str:
        async with self.lock:
            if self.waiting is None:
                self.waiting = await Game.create(self.cfg)
            game = self.waiting
            slot, token = await game.add_human()
            self.tokens[token] = (game, slot)
            if not game.free:  # all human slots filled -> start
                self.waiting = None
                game.task = asyncio.create_task(game.run())
            return token
