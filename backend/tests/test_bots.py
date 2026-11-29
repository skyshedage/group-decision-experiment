import asyncio

from app.bots import Context, RuleBasedBot


def test_bot_votes_for_valid_slot_and_speaks():
    bot = RuleBasedBot(1)
    ctx = Context(1, 1, [0, 1, 2], [{"round": 1, "slot": 0, "text": "hi", "ts": 0.0}])
    assert asyncio.run(bot.vote(ctx)) in (0, 1, 2)
    assert asyncio.run(bot.next_message(ctx))
