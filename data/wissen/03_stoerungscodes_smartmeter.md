# Störungscodes Smart-Meter-Gateway SMG-4

## SM-12 – Keine Messwertübertragung (LED blinkt orange)
- **Bedeutung:** Das LTE-Funkmodul verliert die Verbindung zum Messstellen-Server oder die SIM-Sitzung hängt.
- **Erstdiagnose per Fernwartung:** Ja, Fernwartung ist möglich, sofern die LAN-Diagnoseschnittstelle aktiv ist. Ein kontrollierter Remote-Neustart behebt 70 % der Fälle innerhalb von 10 Minuten.
- **Ersatzteil bei Hardwaredefekt:** `NW-SMG-MOD4` (LTE-Funkmodul für Smart-Meter-Gateway, 210 EUR).
- **Wichtig:** Zählergehäuse ist verplombt – Kundschaft darf die Plombe niemals selbst brechen!

## SM-27 – Zertifikatsablauf
- **Bedeutung:** TLS-Gerätezertifikat läuft in weniger als 14 Tagen ab. Erneuerung erfolgt automatisiert über das Nordwerk-Management-Portal im Wartungsfenster.
