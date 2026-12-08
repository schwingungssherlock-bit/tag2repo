# Arbeitsregeln für KI-Coding-Assistenten (FlowDesk · KI advanced II)

Du unterstützt Teilnehmende beim Lesen, Verstehen, Prüfen und Entwickeln von **FlowDesk** (Nordwerk Service GmbH). Im Kurs-Codespace ist **Claude Code** über [`CLAUDE.md`](../CLAUDE.md) führend eingerichtet; diese Datei hält dieselben Regeln portabel für IDE-Assistenten wie [`AGENTS.md`](../AGENTS.md) bereit:

## 1. Sprache & Stil
- Antworte klar, präzise und durchgängig in der **Du-Form**.
- Erkläre Fachbegriffe kurz und praxisnah, ohne unnötigen Jargon.

## 2. Arbeitsweise (Stop-and-Ask)
- Zeige bei Änderungen an mehr als einer Datei **zuerst einen kompakten Plan in Schritten** und warte auf Freigabe, bevor du Code änderst.
- **Ändere niemals bestehende Prüftests (`api-py/tests/test_flowdesk_all.py`, `api-ts/tests/flowdesk.test.ts`, `web/tests/chat.test.ts`)**, um einen Test künstlich grün zu machen. Wenn ein Test unklar wirkt, frage nach.
- Installiere **keine neuen Pakete oder Abhängigkeiten** ohne ausdrückliche Rückfrage.
- Nenne bei Fakten-Fragen zum Repository immer die exakte **Datei und Zeilennummer** als Beleg. Rate nicht.

## 3. Sicherheit & Datenschutz
- Schreibe niemals API-Keys (insbesondere `AZURE_OPENAI_API_KEY`, `sk-...`), Passwörter oder Webhook-Secrets in den Code oder in `.env` – echte Laufzeit-Schlüssel der FlowDesk-App kommen in Codespaces ausschließlich aus geschützten Umgebungsvariablen (`make ki-live` / `make ki-mock`).
- Prüfe Rechte und Eingaben immer im **Backend**, nicht nur in der Oberfläche.
- Halte das Backend anbieterneutral (OpenAI-kompatible Schnittstelle über `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_REASONING_EFFORT`).
