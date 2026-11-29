# Group Decision Experiment

Anonymous 3-player experiment: waiting room → N timed chat rounds → a vote after each round →
Decision Maker elected after the last round. Participants (humans or rule-based bots) are shown
as Player A/B/C with identical styling; nothing in any API response reveals who is an AI.

## Run

```bash
docker compose up --build
```

Open http://localhost:3000 (one browser tab/window per human; use a private window or another
browser per participant, since the session token lives in `sessionStorage`).

Reset the database completely: `docker compose down -v`.

## Switch configurations

Edit `config.yml`, then `docker compose restart backend` (config is read at backend start; the
file is bind-mounted, no rebuild needed).

| Scenario          | `humans` | `ais` |
|-------------------|---------:|------:|
| 3 humans          | 3        | 0     |
| 2 humans + 1 AI   | 2        | 1     |
| 1 human + 2 AI    | 1        | 2     |

Other keys: `rounds` (default 2), `round_seconds` (60), `vote_seconds` (20, max time to vote; ends
early when all voted), `results_seconds` (8, intermediate results display). `humans + ais` must be 3.

## Tests


```bash
docker compose run --rm backend pytest
# or locally:  cd backend && pip install -r requirements.txt && pytest
```

Local dev without Docker: run Postgres, `DATABASE_URL=postgresql+asyncpg://app:app@localhost:5432/app
CONFIG_PATH=../config.yml uvicorn app.main:app` in `backend/`, and `npm install && npm run dev` in `frontend/`.

## Rules

- Each participant votes for exactly one of the 3 players; self-votes are allowed. Votes are final.
- After every non-final round, vote counts are shown to everyone (intermediate feedback).
- **Decision Maker** = most votes in the **final round**. Tie-break 1: highest sum of votes over
  **all rounds**. Tie-break 2: **lowest player id** (Player A = 0 < B = 1 < C = 2).
  Implemented in `backend/app/voting.py` (pure functions, covered by `tests/test_voting.py`).
- A participant who does not vote within `vote_seconds` abstains (counts for nobody).

## Structure

```
backend/app/config.py   config.yml loading + validation
backend/app/voting.py   tally + election/tie-break (pure)
backend/app/bots.py     Bot interface + RuleBasedBot (replace make_bot() to use an LLM)
backend/app/game.py     Game (phases, timers, persistence, snapshots) + Manager (waiting room)
backend/app/main.py     FastAPI: POST /api/join, WS /ws?token=...
backend/app/models.py   sessions, participants, messages, votes
frontend/src/App.jsx    whole UI (waiting → chat → vote → results → final)
```

Protocol: client sends `{"type":"chat","text":...}` / `{"type":"vote","candidate":0..2}`; server
pushes a full per-player state snapshot after every change (and on reconnect).


## Design decisions / trade-offs

- **Anonymity:** `kind` (human/ai) exists only in the DB and server memory. Snapshots contain only
  player labels, messages, counts. Which slot is AI is shuffled per session. The waiting room shows
  no counts ("waiting for participants") so it can't leak how many humans are expected. Bots post
  through the same `post`/`cast_vote` code path as humans. Remaining tells (typing speed/timing
  patterns, bot phrasing) are out of scope for this assessment.
- **Server-authoritative game loop:** one asyncio task per session owns phases and timers; clients
  only render, and compute countdowns from the server's remaining time (no clock-sync issues).
- **State in memory + persisted to Postgres:** low latency and simple code; every session,
  participant, message and vote is written to the DB. Trade-off: a backend restart can't resume
  a running game (such sessions are marked `aborted` on startup), and the backend must run as a
  single worker. Scaling out would need Redis pub/sub or similar plus state reloading.
- **Full snapshots instead of diffs:** trivial to reason about, supports reconnect for free;
  wasteful at scale but irrelevant for 3 players.
- **Auth:** none; an opaque random token (from `/api/join`, kept in `sessionStorage`) identifies a
  participant. Fine for an experiment, not for production.
- **Matchmaking:** one global waiting room at a time; the session starts when all human slots are filled.
- **Bots:** rule-based (random intervals 3-14 s, template messages, votes weighted by how much each
  player has written). `Bot` has async `next_message`/`vote`, so an LLM bot is a drop-in subclass.
- **Schema:** `create_all` at startup instead of migrations (Alembic would be the next step).
  Messages/votes reference `(session_id, slot)` rather than participant rows to keep queries simple.
- **Rate limiting:** only a 1 message/second cooldown per participant (no per-IP limits).
- **Bots can be recognised by behaviour** (rule-based, no LLM); the server only guarantees that no human/AI flag is ever sent to a browser.
- **Not done (time box):** profanity filtering, tests for the WebSocket layer,
  cleanup of finished games from memory, i18n.

## Addition beyond the brief: end the discussion early

The brief only asks for discussion rounds of about a minute. On request, there is an optional button "End discussion and go to voting" (`early_vote: true` in `config.yml`, on by default; `false` gives the timer only).
- The timer is unchanged. The button can only end a round sooner, never extend it.
- A round ends early only when **every human** participant has clicked it. AI players never click. One human alone in a 1 human + 2 AI session ends it with one click.
- Participants only see their own click state ("Waiting for the others to agree"), not how many others clicked, so the button does not reveal how many participants are human.
- It ends the discussion only, then the normal vote follows. It does not end or abort the experiment.

## Known limits and decisions (added after review)

- **AI participants are rule-based, not an LLM.** They use phrase pools, reply to questions, mention players and vote with weights based on how much each player talked. This satisfies "AI agent" as a configurable participant type and keeps the project runnable without an API key, but it will probably not fool a careful human, so for research use the bots would need to be replaced. `bots.py` has one place (`make_bot`) to plug in an LLM bot.
- **Waiting room:** a slot is reserved when a participant joins. If their connection closes before the game starts, the slot is freed (so reloading the page in the waiting room means joining again). A participant who joined but never opened the socket keeps the slot until backend restart.
- **Disconnects during a game:** the game continues; the participant can reconnect with the same browser tab. Missing votes count as abstentions.
- **Restart:** state is in memory (one worker). A backend restart aborts unfinished sessions; finished results stay in PostgreSQL.
- **WebSocket token** is in the query string for simplicity. Fine locally, not for production.
- **Tests:** `cd backend && pytest` (voting, config, bots). `scripts/e2e_smoke.py <port> <humans>` plays a full game against a running backend.
- **What was run:** pytest, the backend against real PostgreSQL 16, and the UI in a browser. `docker compose up --build` was not run by the author's build environment. The candidate ran it on Windows with Docker Desktop: it built, started, and one 3-human game reached the final result (`docs/screenshots/windows-docker-final-result.jpg`). The mixed human/AI conditions and the 60 s rounds are not verified under Docker.
