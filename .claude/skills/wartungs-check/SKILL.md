---
name: wartungs-check
description: Führt eine strukturierte Erstdiagnose bei technischen Störungsmeldungen durch und erzwingt Pflicht-Sicherheitshinweise.
trigger_keywords: ["WP-E04", "SM-12", "Übertemperatur", "Sicherheitsabschaltung", "Wallbox", "Flackern", "Wartung"]
---

# Skill: Technische Erstdiagnose & Sicherheitscheck

## Wann dieser Skill greift
Nutze diesen Skill bei allen technischen Störungsmeldungen, Fehlercodes und Wartungsfragen.

## Verbindliche Schritte
1. Durchsuche zuerst die Wissensbasis (`wissen_suchen`) nach dem exakten Fehlercode oder Anlagentyp.
2. Prüfe bei Ersatzteil-Fragen Bestand und Preis über `ersatzgeraete_suchen`.
3. Bei Hinweisen auf **Sicherheitsabschaltung**, **Übertemperatur**, **WP-E04** oder **400-V-Wallbox**:
   - Pflicht-Sicherheitshinweis deutlich am Anfang der Antwort platzieren (Anlage nicht überbrücken / nicht mehrfach neu starten / Gehäuse nicht öffnen).
4. Zitiere jeden technischen Fakt mit Quellennummer `[n]` aus der Wissensbasis.
5. Steht ein Fehlercode oder Gerät **nicht** in der Wissensbasis, sag das offen und eskaliere an das Service-Team – rate niemals!
