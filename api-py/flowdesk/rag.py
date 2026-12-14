"""Tag 06 & Tag 11: Retrieval-Augmented Generation (RAG) – Chunking, Hybrid-Suche, Auto-Reindex & Streaming-Chat."""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import llm

REPO_ROOT = Path(__file__).resolve().parents[2]

RAG_SYSTEM_PROMPT = (
    "Du beantwortest Fachfragen der Nordwerk Service GmbH ausschließlich anhand der nummerierten Wissensabschnitte. "
    "Zitiere deine Quellen mit [1], [2] usw. Erfinde niemals Fakten außerhalb der Abschnitte."
)
KEIN_BELEG_TEXT = (
    "Dazu steht leider nichts in der Nordwerk-Wissensbasis. Bitte wende dich direkt an unser Service-Team."
)


def text_chunken(text: str, titel: str, chunk_groesse: int = 550, ueberlappung: int = 80) -> list[str]:
    sauber = text.strip()
    if len(sauber) <= chunk_groesse:
        return [f"{titel}\n{sauber}"]
    chunks: list[str] = []
    start = 0
    while start < len(sauber):
        ende = min(len(sauber), start + chunk_groesse)
        teil = sauber[start:ende].strip()
        if teil:
            chunks.append(f"{titel}\n{teil}")
        if ende >= len(sauber):
            break
        start = max(ende - ueberlappung, start + 1)
    return chunks


def kosinus_aehnlichkeit(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def wissensbasis_indexieren(
    conn: sqlite3.Connection,
    wissen_dir: Path | None = None,
    *,
    chunk_groesse: int = 550,
    ueberlappung: int = 80,
) -> int:
    ordner = wissen_dir or (REPO_ROOT / "data" / "wissen")
    conn.execute("DELETE FROM wissen_chunks")
    eintraege: list[tuple[str, str, int, str]] = []
    for md in sorted(ordner.glob("*.md")):
        raw = md.read_text(encoding="utf-8")
        first = raw.splitlines()[0].lstrip("# ").strip() if raw.splitlines() else md.stem
        for idx, chunk in enumerate(text_chunken(raw, first, chunk_groesse=chunk_groesse, ueberlappung=ueberlappung), 1):
            eintraege.append((md.name, first, idx, chunk))

    if not eintraege:
        conn.commit()
        return 0

    vektoren = llm.embeddings_erzeugen([e[3] for e in eintraege])
    for (quelle, titel, abschnitt, chunk), vec in zip(eintraege, vektoren):
        conn.execute(
            "INSERT INTO wissen_chunks (quelle, titel, abschnitt, text, embedding_json) VALUES (?, ?, ?, ?, ?)",
            (quelle, titel, abschnitt, chunk, json.dumps(vec)),
        )
    conn.commit()
    return len(eintraege)


def _norm_umlaute(text: str) -> str:
    out = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        out = out.replace(a, b)
    return out


def _schluesselwort_bonus(frage: str, text: str) -> float:
    codes = re.findall(r"\b[A-Za-z]{2,4}-[A-Za-z0-9]{2,6}\b", frage)
    bonus = 0.0
    t_low = text.lower()
    t_norm = _norm_umlaute(text)
    for code in codes:
        if code.lower() in t_low:
            bonus += 0.45
    stopp = {"oder", "kann", "wird", "eine", "einen", "fuer", "nach", "ueber", "beim", "sind", "muss", "was", "bedeutet"}
    woerter = [w for w in re.findall(r"[a-zäöüß0-9]{4,}", frage.lower()) if w not in stopp]
    if woerter:
        treffer = sum(1 for w in woerter if (w in t_low or _norm_umlaute(w) in t_norm))
        bonus += 0.25 * (treffer / len(woerter))
    return bonus


def wissen_suchen_schluesselwort(
    frage: str,
    *,
    wissen_dir: Path | None = None,
    top_k: int = 3,
    quelle_filter: str | None = None,
) -> list[dict[str, Any]]:
    """Reiner Schlüsselwort-Fallback über data/wissen/*.md für MCP-Kaltstarts ohne laufenden Embedding-Dienst."""
    ordner = wissen_dir or (REPO_ROOT / "data" / "wissen")
    if not ordner.exists():
        return []
    scored: list[dict[str, Any]] = []
    suchwoerter = [w for w in re.findall(r"[a-z0-9]{3,}", _norm_umlaute(frage)) if w not in {"was", "wie", "wer", "wann", "bei", "und", "der", "die", "das"}]
    for md in sorted(ordner.glob("*.md")):
        if quelle_filter and quelle_filter not in md.name:
            continue
        raw = md.read_text(encoding="utf-8")
        first = raw.splitlines()[0].lstrip("# ").strip() if raw.splitlines() else md.stem
        for idx, chunk in enumerate(text_chunken(raw, first), 1):
            c_norm = _norm_umlaute(chunk)
            wort_anteil = (sum(1 for w in suchwoerter if w in c_norm) / len(suchwoerter)) if suchwoerter else 0.0
            score = _schluesselwort_bonus(frage, chunk) + 0.55 * wort_anteil
            if score > 0.05:
                scored.append(
                    {
                        "quelle": md.name,
                        "titel": first,
                        "abschnitt": idx,
                        "score": round(score, 4),
                        "text": chunk,
                    }
                )
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def wissen_suchen(
    conn: sqlite3.Connection,
    frage: str,
    *,
    top_k: int = 4,
    hybrid: bool = True,
    min_score: float = 0.22,
    quelle_filter: str | None = None,
) -> list[dict[str, Any]]:
    cnt = conn.execute("SELECT COUNT(*) FROM wissen_chunks").fetchone()[0]
    if cnt == 0:
        wissensbasis_indexieren(conn)

    q_vec = llm.embeddings_erzeugen([frage])[0]
    rows = conn.execute("SELECT id, quelle, titel, abschnitt, text, embedding_json FROM wissen_chunks").fetchall()

    # Automatischer Re-Index beim Wechsel zwischen Mock-Embeddings (256 Dim.) und Azure/OpenAI (z. B. 1536 Dim.)
    if rows and any(len(json.loads(r["embedding_json"])) != len(q_vec) for r in rows):
        wissensbasis_indexieren(conn)
        rows = conn.execute("SELECT id, quelle, titel, abschnitt, text, embedding_json FROM wissen_chunks").fetchall()

    scored: list[dict[str, Any]] = []
    for r in rows:
        if quelle_filter and quelle_filter not in r["quelle"]:
            continue
        vec = json.loads(r["embedding_json"])
        sim = kosinus_aehnlichkeit(q_vec, vec)
        score = sim + (_schluesselwort_bonus(frage, r["text"]) if hybrid else 0.0)
        if score >= min_score:
            scored.append(
                {
                    "quelle": r["quelle"],
                    "titel": r["titel"],
                    "abschnitt": r["abschnitt"],
                    "score": round(score, 4),
                    "text": r["text"],
                }
            )
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def wissen_beantworten(conn: sqlite3.Connection, frage: str, *, top_k: int = 4, hybrid: bool = True) -> dict[str, Any]:
    treffer = wissen_suchen(conn, frage, top_k=top_k, hybrid=hybrid)
    if not treffer:
        return {
            "antwort": KEIN_BELEG_TEXT,
            "quellen": [],
            "hat_beleg": False,
        }
    kontext = "\n\n".join(f"[{i}] ({t['quelle']}) {t['text']}" for i, t in enumerate(treffer, 1))
    messages = [
        {"role": "system", "content": RAG_SYSTEM_PROMPT},
        {"role": "user", "content": f"Wissensabschnitte:\n{kontext}\n\nFrage: {frage}"},
    ]
    resp = llm.chat_completion(messages)
    text = resp["choices"][0]["message"].get("content") or ""
    return {
        "antwort": text,
        "quellen": [
            {"nr": i, "quelle": t["quelle"], "titel": t["titel"], "score": t["score"], "auszug": str(t.get("text", ""))[:600]}
            for i, t in enumerate(treffer, 1)
        ],
        "hat_beleg": True,
    }


def wissen_chat_stream(
    conn: sqlite3.Connection,
    nachrichten: list[dict[str, Any]],
    *,
    pii_filter: Callable[[str], str] | None = None,
    top_k: int = 4,
) -> Iterator[str]:
    """Mehrstufiger RAG-Chat mit echtem SSE-Token-Streaming kompatibel zu web/src/chatStream.ts."""
    yield f"data: {json.dumps({'typ': 'status', 'text': 'Durchsuche Nordwerk-Wissensbasis…'}, ensure_ascii=False)}\n\n"

    aufbereitet: list[dict[str, str]] = []
    user_texte: list[str] = []
    for eintrag in nachrichten or []:
        raw_rolle = str(eintrag.get("rolle") or eintrag.get("role") or "user").strip().lower()
        rolle = "assistant" if raw_rolle in {"assistent", "assistant"} else ("system" if raw_rolle == "system" else "user")
        raw_text = str(eintrag.get("text") if "text" in eintrag else eintrag.get("content", "")).strip()
        if not raw_text:
            continue
        clean_text = pii_filter(raw_text) if (pii_filter and rolle == "user") else raw_text
        aufbereitet.append({"role": rolle, "content": clean_text})
        if rolle == "user":
            user_texte.append(clean_text)

    letzte_frage = user_texte[-1] if user_texte else ""
    if not letzte_frage:
        yield f"data: {json.dumps({'typ': 'token', 'text': 'Bitte gib eine Frage ein.'}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'typ': 'quellen', 'quellen': []}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
        return

    suchanfrage = " ".join(user_texte[-2:]) if len(user_texte) > 1 else letzte_frage
    treffer = wissen_suchen(conn, suchanfrage, top_k=top_k, hybrid=True)
    if not treffer:
        for wort in KEIN_BELEG_TEXT.split(" "):
            yield f"data: {json.dumps({'typ': 'token', 'text': wort + ' '}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'typ': 'quellen', 'quellen': []}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
        return

    kontext = "\n\n".join(f"[{i}] ({t['quelle']}) {t['text']}" for i, t in enumerate(treffer, 1))
    quellen_liste = [{"nr": i, "quelle": t["quelle"], "titel": t["titel"], "score": t["score"]} for i, t in enumerate(treffer, 1)]

    verlauf_ohne_letzte = aufbereitet[:-1]
    llm_messages: list[dict[str, Any]] = [{"role": "system", "content": RAG_SYSTEM_PROMPT}]
    for turn in verlauf_ohne_letzte[-6:]:
        if turn["role"] in {"user", "assistant"}:
            llm_messages.append(turn)
    llm_messages.append({"role": "user", "content": f"Wissensabschnitte:\n{kontext}\n\nFrage: {letzte_frage}"})

    hat_tokens = False
    try:
        for piece in llm.chat_completion_stream(llm_messages):
            hat_tokens = True
            yield f"data: {json.dumps({'typ': 'token', 'text': piece}, ensure_ascii=False)}\n\n"
    except Exception:
        if not hat_tokens:
            resp = llm.chat_completion(llm_messages)
            fallback_text = resp["choices"][0]["message"].get("content") or ""
            for wort in fallback_text.split(" "):
                yield f"data: {json.dumps({'typ': 'token', 'text': wort + ' '}, ensure_ascii=False)}\n\n"

    yield f"data: {json.dumps({'typ': 'quellen', 'quellen': quellen_liste}, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


def retrieval_eval_ausfuehren(conn: sqlite3.Connection, *, top_k: int = 4, hybrid: bool = True) -> dict[str, Any]:
    eval_file = REPO_ROOT / "evals" / "retrieval.jsonl"
    faelle = [json.loads(line) for line in eval_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    treffer = 0
    verfehlt: list[dict[str, Any]] = []
    for f in faelle:
        res = wissen_suchen(conn, f["frage"], top_k=top_k, hybrid=hybrid)
        quellen = [r["quelle"] for r in res]
        if f["erwartete_quelle"] in quellen:
            treffer += 1
        else:
            verfehlt.append({"id": f["id"], "erwartet": f["erwartete_quelle"], "gefunden": quellen})
    return {
        "faelle": len(faelle),
        "recall_at_k": round(treffer / max(len(faelle), 1), 3),
        "k": top_k,
        "verfehlt": verfehlt,
    }


if __name__ == "__main__":
    from .db import verbinden

    c = verbinden()
    wissensbasis_indexieren(c)
    print(json.dumps(retrieval_eval_ausfuehren(c), indent=2, ensure_ascii=False))
    c.close()


def wissen_importieren(
    conn: sqlite3.Connection,
    dokumente: list[dict[str, Any]],
    *,
    chunk_groesse: int = 550,
    ueberlappung: int = 80,
) -> dict[str, Any]:
    """Importiert externe Handbuecher idempotent: vorhandene Chunks derselben quelle werden ersetzt."""
    if not isinstance(dokumente, list) or not dokumente:
        raise ValueError("Feld 'dokumente' muss eine nicht-leere Liste sein")
    if len(dokumente) > 20:
        raise ValueError("Maximal 20 Dokumente pro Import")
    eintraege: list[tuple[str, str, int, str]] = []
    quellen: list[str] = []
    for dok in dokumente:
        if not isinstance(dok, dict):
            raise ValueError("Jedes Dokument muss ein Objekt mit quelle, titel und inhalt sein")
        quelle = Path(str(dok.get("quelle", "")).strip()).name
        inhalt = str(dok.get("inhalt", "")).strip()
        if not quelle.endswith(".md") or not inhalt:
            raise ValueError(f"Dokument braucht 'quelle' (*.md) und 'inhalt': {quelle or '?'}")
        if len(inhalt) > 50_000:
            raise ValueError(f"Dokument zu gross (max. 50.000 Zeichen): {quelle}")
        titel = str(dok.get("titel") or "").strip() or inhalt.splitlines()[0].lstrip("# ").strip()
        if quelle not in quellen:
            quellen.append(quelle)
        for idx, chunk in enumerate(
            text_chunken(inhalt, titel, chunk_groesse=chunk_groesse, ueberlappung=ueberlappung), 1
        ):
            eintraege.append((quelle, titel, idx, chunk))
    vektoren = llm.embeddings_erzeugen([e[3] for e in eintraege]) if eintraege else []
    for quelle in quellen:
        conn.execute("DELETE FROM wissen_chunks WHERE quelle = ?", (quelle,))
    for (quelle, titel, abschnitt, chunk), vec in zip(eintraege, vektoren):
        conn.execute(
            "INSERT INTO wissen_chunks (quelle, titel, abschnitt, text, embedding_json) VALUES (?, ?, ?, ?, ?)",
            (quelle, titel, abschnitt, chunk, json.dumps(vec)),
        )
    conn.commit()
    return {"ok": True, "dokumente": len(quellen), "chunks": len(eintraege), "quellen": quellen}

