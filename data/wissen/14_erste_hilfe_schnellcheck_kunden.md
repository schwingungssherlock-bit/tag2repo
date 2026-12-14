# Erste-Hilfe-Ampel und Schnellcheck für Kunden

Diese kompakte Erste-Hilfe-Ampel hilft dem Service-Team und dem Nordwerk-Service-Chatbot, sofort zu entscheiden, welche Prüfschritte Kunden selbst sicher ausführen dürfen und wann zwingend ein **Sofort-Stopp** gilt.

## Grün – Kunde darf selbst sicher prüfen
- **Konferenz-Display (`KD-75` / `KD-65`, `KD-E02`):** Kurzes HDMI-Kabel (< 5 m) am Eingang HDMI-1 testen, 60-s-Kaltstart (Display 60 Sekunden vom Strom trennen) und Firmware (`v4.3.2`) im Menü prüfen.
- **Wallbox (`WB-3` / `WB-5`, `WB-E01` – nur ohne Rauch, Brandgeruch oder Nässe):** Fahrzeug 30 Sekunden abstecken, Sicherungsautomat einmal 60 Sekunden ausschalten und wieder einschalten, zweite RFID-Karte testen.
- **Wartungshinweise ohne Risiko (`WP-W02`, `KZ-W03`, `KD-W01`):** Regulär weiterbetreiben und Termin im Portal anfragen (bei `KZ-12` zuerst den abgelaufenen Vertrag `VTR-2025-112` prüfen).

## Gelb – Fernwartung oder Service-Prüfung erforderlich
- **Smart-Meter-Gateway (`SMG-4`, `SM-12` & `SM-27`):** Kunde prüft von außen nur LED-Status und festen Sitz des LAN-Diagnosekabels. Kontrollierter LAN-Remote-Neustart (löst 70 % in 10 Min.) und Zertifikatserneuerung erfolgen ausschließlich durch Nordwerk.
- **Klima-Zentrale (`KZ-12`, `KZ-E08`):** Kunde prüft von außen auf Vereisung, schaltet das Gerät ab und lässt es passiv abtauen (kein Spachtel, kein Föhn!). Anschließend prüft Nordwerk den Abtausensor (`NW-KZ-SENS8`, 190 EUR).

## Rot – Sofort-Stopp, Notfall-Hinweis & keine Eigenreparatur
- **Wärmepumpe (`NW-800` / `NW-600`, `WP-E04` & `WP-E11`):** Stromlos schalten, niemals mehrfach neu starten, keine Absperrventile unter Druck öffnen, keine Eigenreparatur am Kältekreis.
- **Klima-Zentrale (`KZ-12`, `KZ-E01`):** Sofort-Stopp bei Kompressor-Überdruck, kein Neustart, Kälteleitung niemals öffnen, Kältetechniker disponieren.
- **Wallbox (`WB-3` / `WB-5`, `WB-E04`):** Bei ausgelöstem DC-Fehlerstromschutz sofort außer Betrieb nehmen, FI/Schutzschalter nicht mehrfach einschalten, Elektrofachkraft rufen.
- **Harte Verbote für alle Geräte:** Niemals 400-V-Gehäuse öffnen, niemals die Plombe am Zählergehäuse brechen, niemals bei Wasser, Rauch oder Brandgeruch weiterbetreiben – bei unmittelbarer Gefahr Not-Aus betätigen und **112** rufen!

## Die 3 goldenen Rückfragen für den Service-Chatbot
Wenn eine Kundenmail keinen Code oder keine Anlagen-ID enthält, stellt der Chatbot zuerst diese 3 Rückfragen:
1. **Gerät & Kennung:** Welche Anlage an welchem Standort ist betroffen – und welche Anlagen-ID oder Vertragsnummer steht auf dem Typenschild?
2. **Symptome & Sicherheit:** Was genau siehst, hörst oder riechst du (Display-Code, LED-Farbe, Wasser, Rauch, Brandgeruch, abgeschaltete Sicherung)?
3. **Zeitpunkt & Vorchecks:** Seit wann besteht das Problem und wurde bereits ein sicherer Grün-Check (z. B. Kabeltausch oder 60-s-Kaltstart) durchgeführt?
