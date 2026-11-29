"""A counted vote must be a stored vote, also when saving is slow or fails (no database needed)."""
import asyncio

import pytest

from app import game as g
from app.config import Config


def make_game(monkeypatch, save, grace=3.0):
    stored, discarded = [], []

    async def fake_save(*objs):
        await save(objs, stored)

    async def fake_discard(sid, rnd, slot):
        discarded.append(slot)
        stored[:] = [v for v in stored if v[0] != slot]

    monkeypatch.setattr(g, "_save", fake_save)
    monkeypatch.setattr(g, "_discard_vote", fake_discard)
    monkeypatch.setattr(g, "VOTE_SAVE_GRACE", grace)
    game = g.Game(Config(humans=3, ais=0, rounds=1, vote_seconds=1), 1)
    game.round = 1
    game.votes[1] = {}
    return game, stored, discarded


def counted(game):
    return dict(game.votes[1])


def test_vote_is_counted_only_after_it_was_saved(monkeypatch):
    async def save(objs, stored):
        await asyncio.sleep(0.2)
        stored.append((objs[0].voter_slot, objs[0].candidate_slot))

    async def main():
        game, stored, _ = make_game(monkeypatch, save)
        phase = asyncio.create_task(game.vote_phase())
        await asyncio.sleep(0.05)
        voting = asyncio.create_task(game.cast_vote(0, 1))
        await asyncio.sleep(0.05)
        assert counted(game) == {}  # still saving, not counted yet
        await voting
        assert counted(game) == {0: 1} and stored == [(0, 1)]
        await phase

    asyncio.run(main())


def test_failed_save_is_not_counted_and_can_be_retried(monkeypatch):
    calls = []

    async def save(objs, stored):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("db down")
        stored.append((objs[0].voter_slot, objs[0].candidate_slot))

    async def main():
        game, stored, _ = make_game(monkeypatch, save)
        phase = asyncio.create_task(game.vote_phase())
        await asyncio.sleep(0.05)
        await game.cast_vote(0, 2)
        assert counted(game) == {} and stored == []
        await game.cast_vote(0, 2)  # retry works
        assert counted(game) == {0: 2} and stored == [(0, 2)]
        await phase

    asyncio.run(main())


def test_vote_saving_across_the_deadline_is_waited_for(monkeypatch):
    """Regression: the wait must be in the vote phase. Without it the results are built before the save ends."""
    async def save(objs, stored):
        await asyncio.sleep(0.5)
        stored.append((objs[0].voter_slot, objs[0].candidate_slot))

    async def main():
        game, stored, _ = make_game(monkeypatch, save)
        phase = asyncio.create_task(game.vote_phase())
        await asyncio.sleep(0.8)
        voting = asyncio.create_task(game.cast_vote(1, 0))  # 0.2 s before the 1 s deadline
        await phase  # returns only after the save finished (about 1.3 s)
        assert counted(game) == {1: 0} and stored == [(1, 0)]
        await voting

    asyncio.run(main())


def test_vote_not_accepted_after_the_deadline(monkeypatch):
    async def save(objs, stored):
        stored.append((objs[0].voter_slot, objs[0].candidate_slot))

    async def main():
        game, stored, _ = make_game(monkeypatch, save)
        await game.vote_phase()  # nobody voted, deadline passes
        await game.cast_vote(0, 1)
        assert counted(game) == {} and stored == []

    asyncio.run(main())


def test_vote_too_slow_for_the_grace_period_is_removed_again(monkeypatch):
    async def save(objs, stored):
        await asyncio.sleep(0.6)
        stored.append((objs[0].voter_slot, objs[0].candidate_slot))

    async def main():
        game, stored, discarded = make_game(monkeypatch, save, grace=0.1)
        phase = asyncio.create_task(game.vote_phase())
        await asyncio.sleep(0.9)
        voting = asyncio.create_task(game.cast_vote(2, 2))
        await phase  # grace of 0.1 s runs out before the save ends
        assert counted(game) == {}  # not counted ...
        await voting
        assert stored == [] and discarded == [2]  # ... and not left in the database either

    asyncio.run(main())
