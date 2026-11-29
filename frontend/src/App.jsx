import { useCallback, useEffect, useRef, useState } from "react";

const TOKEN_KEY = "token";
const TITLES = { chat: "Discussion", vote: "Vote", results: "Results" };
const label = (s, slot) => s.players.find((p) => p.slot === slot).label;

function useCountdown(deadline) {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    const tick = () => setLeft(deadline ? Math.max(0, Math.ceil((deadline - Date.now()) / 1000)) : 0);
    tick();
    const id = setInterval(tick, 250);
    return () => clearInterval(id);
  }, [deadline]);
  return left;
}

function useGame() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY));
  const [state, setState] = useState(null);
  const wsRef = useRef(null);

  const leave = useCallback(() => {
    sessionStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setState(null);
  }, []);

  const join = useCallback(async () => {
    const r = await fetch("/api/join", { method: "POST" });
    if (!r.ok) throw new Error("join failed");
    const { token } = await r.json();

    sessionStorage.setItem(TOKEN_KEY, token);
    setToken(token);
  }, []);

  useEffect(() => {
    if (!token) return;
    let stop = false, retry;
    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${proto}://${location.host}/ws?token=${token}`);
      wsRef.current = ws;
      ws.onmessage = (e) => {
        const s = JSON.parse(e.data);
        // convert server deadline to local clock to be robust against clock skew
        setState({ ...s, deadline: Date.now() + (s.ends_at - s.server_time) * 1000 });
      };
      ws.onclose = (e) => {
        if (stop) return;
        if (e.code === 4401) leave(); // unknown token (e.g. backend restarted)
        else retry = setTimeout(connect, 1000);
      };
    };
    connect();
    return () => { stop = true; clearTimeout(retry); wsRef.current?.close(); };
  }, [token, leave]);

  const send = (msg) => wsRef.current?.readyState === 1 && wsRef.current.send(JSON.stringify(msg));
  return { token, state, join, leave, send };
}

function Counts({ s, counts }) {
  const max = Math.max(1, ...Object.values(counts));

  return (
    <ul className="counts">
      {s.players.map((p) => (
        <li key={p.slot}>
          <span>{p.label}{p.slot === s.you && " (you)"}</span>
          <div className="bar"><div style={{ width: `${(counts[p.slot] / max) * 100}%` }} /></div>
          <b>{counts[p.slot]}</b>
        </li>
      ))}
    </ul>
  );
}

function Chat({ s, send }) {
  const [text, setText] = useState("");
  const listRef = useRef(null);
  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [s.messages.length]);
  const submit = (e) => {
    e.preventDefault();
    if (text.trim()) { send({ type: "chat", text }); setText(""); }
  };
  return (
    <>
      <div className="messages" ref={listRef}>
        {s.messages.map((m, i) => (
          <div key={i}>
            {(i === 0 || s.messages[i - 1].round !== m.round) && <div className="divider">Round {m.round}</div>}
            <div className={"msg" + (m.slot === s.you ? " me" : "")}>
              <b>{label(s, m.slot)}{m.slot === s.you && " (you)"}</b> {m.text}
            </div>

          </div>
        ))}
      </div>
      <form className="composer" onSubmit={submit}>
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={280}
               placeholder="Type a message…" autoFocus />
        <button type="submit">Send</button>
      </form>
      {s.early?.enabled && (
        <button className="secondary" disabled={s.early.mine} onClick={() => send({ type: "end_chat" })}>
          {s.early.mine ? "Waiting for the others to agree…" : "End discussion and go to voting"}
        </button>
      )}
    </>
  );
}

function Vote({ s, send }) {
  const mine = s.my_votes[s.round];
  return (
    <>
      <p>Who should be the Decision Maker? (You may vote for yourself.)</p>
      <div className="choices">
        {s.players.map((p) => (
          <button key={p.slot} disabled={mine !== undefined} className={mine === p.slot ? "picked" : ""}
                  onClick={() => send({ type: "vote", candidate: p.slot })}>
            {p.label}{p.slot === s.you && " (you)"}
          </button>
        ))}
      </div>
      {mine !== undefined && <p>Vote cast. Waiting for the others…</p>}
    </>
  );
}

function Final({ s, leave }) {
  return (

    <>
      <h2>{label(s, s.winner)} is elected Decision Maker{s.winner === s.you && " — that's you!"}</h2>
      {Object.keys(s.results).map((r) => (
        <div key={r}><h3>Round {r} votes</h3><Counts s={s} counts={s.results[r]} /></div>
      ))}
      <h3>Total over all rounds</h3>
      <Counts s={s} counts={s.totals} />
      <button onClick={leave}>Play again</button>
    </>
  );
}

export default function App() {
  const { token, state: s, join, leave, send } = useGame();
  const [joining, setJoining] = useState(false);  // block double clicks: each POST reserves a slot
  const left = useCountdown(s?.deadline);
  const timed = s && TITLES[s.phase];

  let body;
  if (!token) {
    body = (
      <>
        <p>You will take part in an anonymous group discussion and vote.</p>
        <button disabled={joining} onClick={() => { setJoining(true); join().catch(() => alert("Could not join, please retry.")).finally(() => setJoining(false)); }}>Join experiment</button>
      </>
    );
  } else if (!s) body = <p>Connecting…</p>;
  else if (s.phase === "waiting") body = <p>Waiting for the other participants to join…</p>;
  else if (s.phase === "aborted") body = <><p>This session ended unexpectedly.</p><button onClick={leave}>Back</button></>;
  else if (s.phase === "chat") body = <Chat s={s} send={send} />;
  else if (s.phase === "vote") body = <Vote s={s} send={send} />;
  else if (s.phase === "results") {
    body = (

      <>
        <h2>Round {s.round} results</h2>
        <Counts s={s} counts={s.results[s.round]} />
        <p>Next round starts in {left}s.</p>
      </>
    );
  } else if (s.phase === "final") body = <Final s={s} leave={leave} />;

  return (
    <main>
      <h1>Group Decision Experiment</h1>
      {s && s.phase !== "waiting" && (
        <div className="status">
          <span>You are <b>{label(s, s.you)}</b></span>
          {timed && <span>Round {s.round}/{s.rounds} · {TITLES[s.phase]} · {left}s</span>}
        </div>
      )}
      {body}
    </main>
  );
}
