# Freigabegrenzen, Vier-Augen-Prinzip und Eskalation

Nicht jede Aktion darf automatisiert ausgeführt werden. Für FlowDesk gelten feste technische Kontrollpunkte:

- **Ohne Freigabe erlaubt (nur Lesen):** Vertragsstatus nachschlagen, Wissensbasis durchsuchen, Ersatzteil-Bestand prüfen, Antwortentwurf erstellen.
- **Freigabe durch Teamleitung verpflichtend (Human-in-the-Loop):**
  - Techniker-Einsatz verbindlich buchen (`einsatz_buchen`), besonders ab **250 EUR** (Basis) bzw. **500 EUR** (Komfort);
  - verbindliche Kunden-Antwort versenden (`antwort_senden`);
  - Sonderkonditionen oder Vertragsverlängerungen bestätigen.
- **Audit-Pflicht:** Jede Entscheidung (`freigegeben` oder `abgelehnt`) wird mit Zeitstempel, Entscheider-Rolle und Begründung im `audit_log` festgehalten.
