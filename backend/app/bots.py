"""AI participants. To use an LLM later: subclass Bot, implement next_message/vote
(both async, so they may call an API), and return it from make_bot().
Bots go through exactly the same Game.post / Game.cast_vote paths as humans."""
import random
from collections import Counter
from dataclasses import dataclass


@dataclass
class Context:
    slot: int               # the bot's own slot
    round: int
    players: list[int]
    messages: list[dict]    # all messages so far: {round, slot, text, ts}


class Bot:
    def delay(self) -> float:
        """Seconds to wait before the next chat message."""
        return random.uniform(3, 14)

    async def next_message(self, ctx: Context) -> str | None:
        raise NotImplementedError

    async def vote(self, ctx: Context) -> int:
        raise NotImplementedError


OPENERS = ["hi all", "hello", "hey everyone", "hi, how should we do this?", "hey", "hi :)", "ok, so we pick one of us?"]
ROUND2 = ["ok round two", "alright, second round", "so, thoughts after the first vote?", "round 2, did anyone change their mind?",
          "that vote was split, wasn't it"]
GENERIC = ["who wants to be decision maker?", "i don't mind who it is honestly",
           "should we just pick whoever talks most?", "let's not overthink it",

           "anyone have a strong preference?", "i'd pick someone who replies quickly", "fine with whatever the majority says",
           "maybe we should each say why we'd be good at it", "not sure it matters much tbh", "quick decision then?"]
MENTION = ["i'd go with {p}", "{p} seems fine to me", "maybe {p}? no strong feelings",
           "i agree with {p}", "what do you think about {p}?"]
REPLY = ["good question, not sure", "hmm hard to say", "i was wondering the same", "no idea, you?", "depends what the next task is"]


class RuleBasedBot(Bot):
    def __init__(self, slot: int):
        self.slot = slot
        self.said: set[str] = set()

    async def next_message(self, ctx: Context) -> str | None:
        cur = [m for m in ctx.messages if m["round"] == ctx.round]
        mine = [m for m in cur if m["slot"] == self.slot]
        others = [m for m in cur if m["slot"] != self.slot]
        if not mine:
            pool = OPENERS if ctx.round == 1 else ROUND2
        elif others and others[-1]["text"].endswith("?") and random.random() < 0.7:
            pool = REPLY
        elif random.random() < 0.6:
            p = random.choice([s for s in ctx.players if s != self.slot])
            pool = [t.format(p=f"Player {chr(65 + p)}") for t in MENTION]
        else:
            pool = GENERIC
        text = random.choice([t for t in pool if t not in self.said] or pool)
        self.said.add(text)
        return text

    async def vote(self, ctx: Context) -> int:
        counts = Counter(m["slot"] for m in ctx.messages if m["round"] == ctx.round)
        # Weighted by how much each player has said, with a floor so every player can get votes.
        # Not tied to any hidden knowledge of who is human.
        weights = [1 + counts.get(s, 0) for s in ctx.players]
        return random.choices(ctx.players, weights=weights)[0]


def make_bot(slot: int) -> Bot:
    return RuleBasedBot(slot)
