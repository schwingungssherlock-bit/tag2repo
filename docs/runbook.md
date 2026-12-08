# Betriebs-Runbook – FlowDesk (Nordwerk Service GmbH)

*Wird an Tag 13 im Staging-Betrieb erweitert.*

## Schnell-Diagnose
1. `GET /health` prüfen (läuft der Prozess?).
2. `GET /bereit` prüfen (ist SQLite erreichbar und Konfiguration vollständig?).
3. Container-Logs ansehen: `docker compose -f deploy/compose.yaml logs -f app`.

## Typische Störfälle & Sofortmaßnahmen
- **Fehler 429 (Rate Limit vom Modellanbieter):** Kurz abwarten, Retry-Backoff prüfen, bei anhaltender Überlastung auf `LLM_FALLBACK_MODEL` schwenken.
- **Tagesbudget erreicht (`LLM_BUDGET_STOPP=1`):** Kosten-Log prüfen, Ursache für Spike (z. B. Agenten-Schleife oder Bot-Traffic) klären, erst danach Limit kontrolliert anheben.
- **Datenbank-Migration fehlgeschlagen:** Backup sichern, zuletzt angewandte Version in `schema_version` prüfen, fehlerhafte Migration korrigieren.
