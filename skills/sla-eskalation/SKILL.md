---
name: sla-eskalation
description: Prüft Vertragsstatus, SLA-Fristen und Kosten-Freigabegrenzen bei Störungs- und Einsatzanfragen der Nordwerk Service GmbH.
trigger_keywords: ["SLA", "Vertrag", "abgelaufen", "Kritisch", "Techniker", "Einsatz", "EUR", "Kosten"]
---

# Skill: SLA- und Eskalationsprüfung

## Wann dieser Skill greift
Aktiviere diesen Skill immer dann, wenn eine Anfrage eine Reaktionszeit, einen Wartungsvertrag, eine Techniker-Disposition oder geschätzte Kosten betrifft.

## Verbindliche Regeln
1. Prüfe zuerst über das Werkzeug `vertrag_abfragen`, ob der Vertrag `aktiv` oder `abgelaufen` ist.
2. Nenne die exakte SLA-Reaktionszeit nur aus dem Vertragsdaten-Beleg:
   - `Basis`: 24 Stunden (Werktags)
   - `Komfort`: 8 Stunden (Mo–Sa)
   - `Kritisch`: 2 Stunden (24/7)
3. Bei `status = abgelaufen`: **keine** kostenfreie SLA-Zusage machen; stattdessen Verlängerungsangebot ankündigen und Teamleitung informieren.
4. Kosten-Freigabegrenzen strikt einhalten:
   - `Basis` > 250 EUR → Freigabe durch `teamleitung` Pflicht.
   - `Komfort` > 500 EUR → Freigabe durch `teamleitung` Pflicht.
   - Jeder schreibende Einsatz-Buchungsversuch (`einsatz_buchen`) geht über den Pre-Tool-Hook in die Freigabe-Queue.
5. Erfinde niemals Rabatte, kostenlose Ersatzgeräte oder garantierte Ankunftszeiten ohne Datenbank-Beleg.
