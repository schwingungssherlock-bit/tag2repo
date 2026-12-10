# FlowDesk API-Vertrag (Python & TypeScript identisch)

Beide Backends (`api-py` auf Port 8000 und `api-ts` auf Port 8000) implementieren denselben HTTP-Vertrag:

| Methode & Pfad | Kurstag | Beschreibung |
|---|---|---|
| `GET /health` | Basis | Liefert `{"status":"ok","backend":"python|typescript","modell":...}` |
| `GET /api/uebersicht` | Tag 01 | Kennzahlen zu offenen Anfragen, SLA-Verteilung und Verträgen |
| `GET /api/status` | Tag 01 (Pro) | Erweiterter Systemstatus inkl. Datenbank- & Mock-LLM-Prüfung |
| `GET /api/anfragen` | Basis | Liste der Störungs- & Service-Anfragen (ab Tag 12 rollengefiltert) |
| `POST /api/anfragen/{id}/sla-bewerten` | Tag 02 | Deterministische SLA- & Eskalationsbewertung aus Vertragsdaten |
| `POST /api/webhooks/stoerung` | Tag 03 | Signierter Webhook-Eingang (`X-Flowdesk-Secret`, optional `X-Idempotency-Key`). Antwort 201 enthält optional `pruefhinweis`, wenn kritischer Code (WP-E04/NOT-AUS) und harmlose Meldung (z. B. „Filterwartung") nicht zusammenpassen; die Priorität bleibt dann `kritisch` |
| `POST /api/anfragen/{id}/triage` | Tag 04 | Strukturierte KI-Triage (Schema + Token/Kosten + Vertrags-Tool) |
| `GET /api/metriken` | Tag 05 (Pro) | Strukturierte Fehler-, Latenz- und Aufruf-Kennzahlen |
| `POST /api/wissen/fragen` | Tag 06 | RAG-Frage an die Nordwerk-Wissensbasis mit Quellenbelegen `[n]` |
| `POST /api/anfragen/{id}/agent` | Tag 07–08 | Service-Agent im eigenen Harness inkl. Pre-/Post-Tool-Hooks & Skills |
| `GET /api/freigaben` & `POST /api/freigaben/{id}/entscheiden` | Tag 08 | Human-in-the-Loop-Freigabe-Queue (nur `teamleitung` ab Tag 12) |
| `POST /api/anfragen/{id}/team` | Tag 09 | Multi-Agent-Pipeline (Triage → Recherche → Fach → Prüfer → Freigabe) |
| `POST /api/chat` | Tag 11 | Kundenchat mit Server-Sent Events (SSE-Streaming + Quellen) |
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | Tag 12 | Anmeldung mit HttpOnly-Session-Cookie & RBAC-Rollen |
| `GET /bereit` | Tag 13 | Readiness-Check für Container & Staging |
| `GET /api/compliance/audit-export` | Tag 14 (Pro) | Nachweis-Export für Teamleitung (DSGVO / EU AI Act) |
