# Datenschutz, KI-Kennzeichnung und Kundenkommunikation

Bei der Verarbeitung von Kundendaten in FlowDesk gelten verbindliche DSGVO- und EU-AI-Act-Regeln:

1. **Datenminimierung vor externen Sprachmodellen:** Personenbezogene Daten (E-Mail-Adressen, private Telefonnummern, IBANs, Klarnamen) werden vor dem Versand an ein externes Modell automatisch maskiert (z. B. `[EMAIL]`, `[IBAN]`). Technische Kennungen (`VTR-2026-041`, `WP-E04`) bleiben erhalten.
2. **Transparenzpflicht (EU AI Act Art. 50):** Jeder KI-gestützte Chat und jeder automatisch generierte Hinweis trägt eine gut sichtbare Kennzeichnung als KI-Unterstützung.
3. **Mandanten-Trennung:** Kund:innen dürfen im Portal und Chat ausschließlich ihre eigenen Verträge und Störungen abrufen.
4. **Löschkonzept:** Kundengespräche können auf Wunsch gelöscht werden; gesetzliche Nachweis- und Sicherheits-Protokolle (`audit_log`) bleiben anonymisiert für 12 Monate erhalten.
