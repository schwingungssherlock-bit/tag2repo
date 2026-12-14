# Maschinen- und Anlagenregister (Nordwerk Service GmbH)

Kunden- und Anlagenregister der 5 betreuten Nordwerk-Gerätefamilien (Beispiel-Anlagen, Verträge, Status & alle 12 Störungs-/Wartungscodes):

## 1. Wärmepumpe `NW-800` / `NW-600`
- **Anlage:** `NW-800-HH1` · **Kunde:** `K-101` AlsterLogistik Kontor GmbH (Hamburg) · **Vertrag:** `VTR-2026-041` (SLA `Kritisch`, 2 h, 24/7, bis `2027-12-31`, **aktiv**)
- **Codes:** `WP-E04` (Übertemperatur, kritisch, `NW-SENS-804` 145 EUR), `WP-E11` (Niederdruck, hoch), `WP-W02` (Filter 2.500 h, niedrig) · Handbuch: `02_stoerungscodes_waermepumpe.md`

## 2. Smart-Meter-Gateway `SMG-4`
- **Anlage:** `SMG-4-BS2` · **Kunde:** `K-102` HarzWerk Metallbau KG (Braunschweig) · **Vertrag:** `VTR-2026-089` (SLA `Komfort`, 8 h, bis `2027-06-30`, **aktiv**)
- **Codes:** `SM-12` (LED orange / keine Messwerte, hoch, `NW-SMG-MOD4` 210 EUR), `SM-27` (TLS-Zertifikat < 14 Tage, hoch) · Handbuch: `03_stoerungscodes_smartmeter.md`

## 3. Klima-Zentrale `KZ-12`
- **Anlage:** `KZ-12-HA1` · **Kunde:** `K-103` LeineMed Praxisverbund (Hannover) · **Vertrag:** `VTR-2025-112` (SLA `Kritisch`, bis `2026-09-30`, **abgelaufen!** – kein kostenfreier SLA-Einsatz, Teamleitung & Verlängerung einbinden!)
- **Codes:** `KZ-E01` (Kompressor-Überdruck, kritisch), `KZ-E08` (Vereisung/Abtausensor, hoch, `NW-KZ-SENS8` 190 EUR), `KZ-W03` (Luftfilter 1.500 h, niedrig) · weitere Lagerkomponente: `NW-CTRL-KZ12` (Hauptplatine, 640 EUR) · Handbuch: `13_stoerungscodes_klimazentrale_kz12.md`

## 4. Konferenz-Display `KD-75` / `KD-65`
- **Anlage:** `KD-75-HB4` · **Kunde:** `K-104` WeserCampus Bildung e.V. (Bremen) · **Vertrag:** `VTR-2026-155` (SLA `Basis`, 24 h Werktags, bis `2027-03-31`, **aktiv**)
- **Codes:** `KD-E02` (HDMI-2 Flackern, normal, Firmware `v4.3.2`, `NW-HDMI-PRO` 89 EUR), `KD-W01` (Jahreswartung 12 Monate, niedrig) · Handbuch: `04_konferenztechnik_fehlerbehebung.md`

## 5. Wallbox Ladeinfrastruktur `WB-3` / `WB-5`
- **Anlage:** `WB-5-HH2` (sowie `WB-3` Tiefgarage) · **Kunde:** `K-101` AlsterLogistik Kontor GmbH (Hamburg) · **Vertrag:** `VTR-2026-041` (SLA `Kritisch`, bis `2027-12-31`, **aktiv**)
- **Codes:** `WB-E01` (Rote Dauer-LED & RFID, hoch, `NW-WB-RFID` 165 EUR), `WB-E04` (DC-Fehlerstromschutz, kritisch, 400 V) · Handbuch: `05_ladeinfrastruktur_wallbox.md`
