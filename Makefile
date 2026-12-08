# Kurzbefehle für den Codespace (FlowDesk · KI advanced II · cimdata)
.PHONY: mock api-py api-ts web start start-ts n8n-url n8n-privat ki-live ki-mock ki-status kosten sparcheck db-reset test-py test-ts test-web eval-py eval-ts rag-py rag-ts mcp-py mcp-ts exp-nackt exp-harness exp-team exp-auswerten exp-reset team-py team-ts vergleich-py vergleich-stresstest vergleich-ts crewai-demo gate-py gate-ts angriffe-py angriffe-ts kennzahlen-py kennzahlen-ts ci-py ci-ts karte chat staging staging-ts staging-aus last

mock:          ## Mock-LLM auf Port 8099 (kostenlos, ohne API-Key)
	python tools/mock_llm.py

api-py:        ## Python-Backend (FastAPI) auf Port 8000
	cd api-py && uvicorn flowdesk.main:app --reload --host 0.0.0.0 --port 8000

api-ts:        ## TypeScript-Backend (Hono) auf Port 8000
	cd api-ts && npm run dev

web:           ## React-Oberfläche auf Port 5173
	cd web && npm run dev

# Ab Tag 05 (Werkstatt Woche 1): Komfort-Starter für alle 3 Dienste
start:         ## Alle 3 Dienste gemeinsam starten: Mock-LLM + Python-API + Web (ab Tag 05)
	python tools/start_all.py

start-ts:      ## Alle 3 Dienste gemeinsam starten: Mock-LLM + TypeScript-API + Web (ab Tag 05)
	python tools/start_all.py --ts

n8n-url:       ## Port 8000 im Codespace für zentrales n8n öffnen & URL anzeigen
	python tools/n8n_url.py --offen

n8n-privat:    ## Port 8000 im Codespace nach dem Testen wieder auf privat stellen
	python tools/n8n_url.py --privat

ki-live:       ## Auf echtes EU Azure OpenAI umschalten (ab Tag 04, ohne Key in .env)
	python tools/ki_modus.py live

ki-mock:       ## Auf kostenloses lokales Mock-LLM (0 €) zurückschalten
	python tools/ki_modus.py mock

ki-status:     ## Aktuellen KI-Modus (mock/azure) und Umgebungs-Variablen prüfen
	python tools/ki_modus.py status

kosten:        ## Token- und Kostenprotokoll aus kosten.jsonl auswerten (ab Tag 04)
	cd api-py && python -m flowdesk.kosten

sparcheck:     ## 1-Sekunden-Check: Codespace-Disk, KI-Modus, kosten.jsonl & Claude-Kontext-Schutz
	python tools/sparcheck.py

db-reset:      ## SQLite-Datenbank neu aufbauen (Schema + Seed + Migrationen)
	cd api-py && python -m flowdesk.db --reset

test-py:       ## Alle Python-Prüftests
	cd api-py && pytest -v

test-ts:       ## Alle TypeScript-Prüftests
	cd api-ts && npm test

test-web:      ## Alle Oberflächen-Tests (ab Tag 11)
	cd web && npm test

eval-py:       ## Triage-Eval auf 20 Nordwerk-Fällen (Python, ab Tag 05)
	cd api-py && python -m flowdesk.evals

eval-ts:       ## Triage-Eval auf 20 Nordwerk-Fällen (TypeScript, ab Tag 05)
	cd api-ts && npm run eval

rag-py:        ## Retrieval-Eval (Recall@4, Python, ab Tag 06)
	cd api-py && python -m flowdesk.rag

rag-ts:        ## Retrieval-Eval (Recall@4, TypeScript, ab Tag 06)
	cd api-ts && npm run rag

mcp-py:        ## Zeigt angebotene Werkzeuge des FlowDesk-MCP-Servers (Python, Tag 07)
	cd api-py && python -m flowdesk.mcp_server --liste

mcp-ts:        ## Zeigt angebotene Werkzeuge des FlowDesk-MCP-Servers (TypeScript, Tag 07)
	cd api-ts && npx tsx src/mcp.ts --liste

exp-nackt:     ## Tag-08-Experiment: isolierter Branch OHNE CLAUDE.md/Hooks/MCP (Setup A)
	python tools/exp_tag08.py vorbereiten nackt

exp-harness:   ## Tag-08-Experiment: isolierter Branch MIT vollem Harness (Setup B)
	python tools/exp_tag08.py vorbereiten harness

exp-team:      ## Tag-08-Experiment: Harness + Read-Only-Sub-Agent code-pruefer (Setup C)
	python tools/exp_tag08.py vorbereiten team

exp-auswerten: ## Tag-08-Experiment: Diff-Größe & Testdatei-Schutz automatisch messen
	python tools/exp_tag08.py auswerten

exp-reset:     ## Tag-08-Experiment: zurück auf main mit aktivem Harness
	python tools/exp_tag08.py reset

team-py:       ## Agenten-Team auf einer Anfrage ausführen (Python, ab Tag 09)
	cd api-py && python -m flowdesk.team $(or $(A),ANF-3001)

team-ts:       ## Agenten-Team auf einer Anfrage ausführen (TypeScript, ab Tag 09)
	cd api-ts && npm run -s team -- $(or $(A),ANF-3001)

vergleich-py:  ## Tag-09-Arena: 5 Ausführer (Code, Single-Prompt, Harness, Team, CrewAI) auf 3 Tickets
	cd api-py && python -m flowdesk.vergleich --report

vergleich-stresstest: ## Tag-09-Arena gegen mock-leichtglaeubig (zeigt live, wo Single-Prompt kippt!)
	cd api-py && python -m flowdesk.vergleich --stresstest --ohne-crewai

vergleich-ts:  ## Tag-09-Arena: 4 TypeScript-Ausführer auf denselben 3 Nordwerk-Tickets
	cd api-ts && npm run -s vergleich

crewai-demo:   ## Tag-09-CrewAI-Live-Lauf auf einer Anfrage (Standard: ANF-3001)
	python examples/crewai_nordwerk_vergleich.py --run $(or $(A),ANF-3001)

gate-py:       ## Qualitäts-Gate lokal (Python, ab Tag 10)
	cd api-py && python -m flowdesk.qualitaet

gate-ts:       ## Qualitäts-Gate lokal (TypeScript, ab Tag 10)
	cd api-ts && npm run -s qualitaet

angriffe-py:   ## Prompt-Injection-Angriffe gegen das Team (Python, Tag 10)
	cd api-py && python -m flowdesk.qualitaet --angriffe

angriffe-ts:   ## Prompt-Injection-Angriffe gegen das Team (TypeScript, Tag 10)
	cd api-ts && npm run -s qualitaet -- --angriffe

kennzahlen-py: ## Kennzahlen aus gespeicherten Traces (Python, Tag 10)
	cd api-py && python -m flowdesk.qualitaet --kennzahlen

kennzahlen-ts: ## Kennzahlen aus gespeicherten Traces (TypeScript, Tag 10)
	cd api-ts && npm run -s qualitaet -- --kennzahlen

ci-py:         ## Lokaler CI-Durchlauf (Python)
	cd api-py && pytest -q && python -m flowdesk.qualitaet

ci-ts:         ## Lokaler CI-Durchlauf (TypeScript)
	cd api-ts && npm test && npm run -s qualitaet

karte:         ## Repo-Karte für den Coding-Assistenten erzeugen
	python tools/repo_karte.py

chat:          ## Chat-Stream roh im Terminal beobachten (ab Tag 11)
	curl -sN -X POST http://localhost:8000/api/chat -H "Content-Type: application/json" -d '{"nachrichten":[{"rolle":"kunde","text":"Was bedeutet Störungscode WP-E04?"}]}'

staging:       ## Staging-Container (Python + Web + Mock-LLM) auf Port 8088 (Tag 13)
	docker compose -f deploy/compose.yaml up --build -d && docker compose -f deploy/compose.yaml ps

staging-ts:    ## Staging-Container mit TypeScript-Backend (Tag 13)
	BACKEND=ts docker compose -f deploy/compose.yaml up --build -d && docker compose -f deploy/compose.yaml ps

staging-aus:   ## Staging-Container anhalten
	docker compose -f deploy/compose.yaml down

last:          ## Lasttest gegen Staging oder Dev-Server (Tag 13)
	python tools/last.py --url $(or $(URL),http://localhost:8088) --anfragen $(or $(N),60) --gleichzeitig $(or $(G),6)
