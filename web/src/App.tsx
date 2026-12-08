import React, { useEffect, useRef, useState } from "react";
import { parseSseChunk, type Quelle } from "./chatStream";

interface Anfrage {
  id: string;
  betreff: string;
  text: string;
  kategorie: string;
  prioritaet: string;
  status: string;
}

interface Freigabe {
  id: string;
  anfrage_id: string;
  aktion: string;
  entwurf: string;
  begruendung: string;
  status: string;
}

export function App() {
  const [tab, setTab] = useState<"anfragen" | "chat" | "freigaben">("anfragen");
  const [anfragen, setAnfragen] = useState<Anfrage[]>([]);
  const [freigaben, setFreigaben] = useState<Freigabe[]>([]);
  const [frage, setFrage] = useState("");
  const [chatAntwort, setChatAntwort] = useState("");
  const [chatStatus, setChatStatus] = useState("");
  const [quellen, setQuellen] = useState<Quelle[]>([]);
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  const datenLaden = () => {
    fetch("/api/anfragen").then((r) => r.json()).then(setAnfragen).catch(() => {});
    fetch("/api/freigaben").then((r) => r.json()).then(setFreigaben).catch(() => {});
  };

  useEffect(() => {
    datenLaden();
  }, []);

  async function chatSenden(e: React.FormEvent) {
    e.preventDefault();
    if (!frage.trim() || laeuft) return;
    setLaeuft(true);
    setFehler("");
    setChatAntwort("");
    setQuellen([]);
    setChatStatus("Verbinde mit FlowDesk…");

    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nachrichten: [{ rolle: "kunde", text: frage }] }),
        signal: ctrl.signal,
      });
      if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const teile = buf.split("\n\n");
        buf = teile.pop() || "";
        for (const t of teile) {
          const ev = parseSseChunk(t);
          if (!ev) continue;
          if (ev.typ === "status" && ev.text) setChatStatus(ev.text);
          if (ev.typ === "token" && ev.text) setChatAntwort((prev) => prev + ev.text);
          if (ev.typ === "quellen" && ev.quellen) setQuellen(ev.quellen);
          if (ev.typ === "done") setChatStatus("Antwort abgeschlossen.");
        }
      }
    } catch (err: any) {
      if (err?.name === "AbortError") setChatStatus("Ausgabe abgebrochen.");
      else setFehler("Verbindung zum FlowDesk-Backend fehlgeschlagen.");
    } finally {
      setLaeuft(false);
    }
  }

  async function entscheiden(id: string, status: "freigegeben" | "abgelehnt") {
    await fetch(`/api/freigaben/${id}/entscheiden`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    datenLaden();
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div>
          <span className="kicker">NORDWERK SERVICE GMBH · KI ADVANCED II</span>
          <h1>FlowDesk Service-Plattform</h1>
        </div>
        <nav className="tabs" aria-label="Hauptnavigation">
          <button className={tab === "anfragen" ? "active" : ""} onClick={() => setTab("anfragen")}>Anfragen ({anfragen.length})</button>
          <button className={tab === "chat" ? "active" : ""} onClick={() => setTab("chat")}>KI-Chat & Wissen</button>
          <button className={tab === "freigaben" ? "active" : ""} onClick={() => setTab("freigaben")}>Freigaben ({freigaben.filter((f) => f.status === "offen").length})</button>
        </nav>
      </header>

      <main className="content">
        {tab === "anfragen" && (
          <section className="grid">
            {anfragen.map((a) => (
              <article key={a.id} className="card">
                <div className="meta-row">
                  <span className="badge">{a.id}</span>
                  <span className={`prio prio-${a.prioritaet}`}>{a.prioritaet}</span>
                </div>
                <h3>{a.betreff}</h3>
                <p>{a.text}</p>
              </article>
            ))}
          </section>
        )}

        {tab === "chat" && (
          <section className="card">
            <div className="ai-notice">Hinweis gemäß EU AI Act (Art. 50): Du sprichst mit einem KI-gestützten Service-Assistenten. Alle Fachangaben werden mit Quellen belegt.</div>
            <form onSubmit={chatSenden} className="chat-form">
              <input
                value={frage}
                onChange={(e) => setFrage(e.target.value)}
                placeholder="Stelle eine Fachfrage (z. B. Was bedeutet Störungscode WP-E04?)"
                aria-label="Deine Frage an FlowDesk"
              />
              <button type="submit" disabled={laeuft}>Fragen</button>
              {laeuft && <button type="button" className="stop" onClick={() => abortRef.current?.abort()}>Stopp</button>}
            </form>
            {chatStatus && <p className="status">{chatStatus}</p>}
            {fehler && <p className="error" role="alert">{fehler}</p>}
            {chatAntwort && <div className="answer">{chatAntwort}</div>}
            {quellen.length > 0 && (
              <div className="sources">
                <strong>Belegte Quellen:</strong>
                <ul>
                  {quellen.map((q) => (
                    <li key={q.nr}>[{q.nr}] {q.titel} <code>({q.quelle})</code></li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        {tab === "freigaben" && (
          <section className="grid">
            {freigaben.length === 0 && <p className="status">Aktuell liegen keine offenen Freigaben vor.</p>}
            {freigaben.map((f) => (
              <article key={f.id} className="card">
                <div className="meta-row">
                  <span className="badge">{f.id} · {f.aktion}</span>
                  <span className="status">{f.status}</span>
                </div>
                <p><strong>Begründung:</strong> {f.begruendung}</p>
                <pre className="code">{f.entwurf}</pre>
                {f.status === "offen" && (
                  <div className="actions">
                    <button onClick={() => entscheiden(f.id, "freigegeben")}>Freigeben</button>
                    <button className="stop" onClick={() => entscheiden(f.id, "abgelehnt")}>Ablehnen</button>
                  </div>
                )}
              </article>
            ))}
          </section>
        )}
      </main>
    </div>
  );
}
