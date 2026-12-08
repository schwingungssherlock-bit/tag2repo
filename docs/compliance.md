# Compliance & Governance – FlowDesk (Nordwerk Service GmbH)

*Dieses Dokument wird an Tag 14 gemeinsam mit deinem Code geprüft und vervollständigt.*

## 1. DSGVO-Check (technisch vs. organisatorisch)

| Maßnahme | Umgesetzt durch | Status |
|---|---|---|
| Datenminimierung & PII-Maskierung vor externem Modellaufruf | Code (`compliance/pii`) | zu prüfen an Tag 14 |
| Mandanten-Trennung & RBAC | Code (`zugang/auth`) | zu prüfen an Tag 12 |
| Löschung von Kundengesprächen | Code (`DELETE /api/gespraeche/{id}`) | zu prüfen an Tag 12 |
| Auftragsverarbeitungsvertrag (AVV) mit LLM-Anbieter | Vertrag / Organisation | organisatorisch klären |
| Informationspflicht gegenüber Kundschaft (Datenschutzhinweis) | Organisation / Website | organisatorisch klären |

## 2. EU AI Act Einordnung (Arbeitsentwurf für Tag 14)

- **Rolle von Nordwerk Service GmbH:** Betreiber (Deployer) eines KI-Systems im Kundenservice (ggf. Anbieter bei Eigenentwicklung für Dritte – an Tag 14 diskutieren).
- **Risikoklasse:** Transparenzpflichtiges System (Art. 50) – **kein** Hochrisiko-System im Sinne von Anhang III, solange keine automatisierte rechtsverbindliche Entscheidung über Personen oder kritische Infrastruktur ohne menschliche Aufsicht erfolgt.
- **Pflichten:** Klare KI-Kennzeichnung im Chat & Entwurf, menschliche Aufsicht vor folgenreichen Aktionen (Freigabe-Queue), KI-Kompetenz im Team (Art. 4).
