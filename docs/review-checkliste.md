# Code-Review-Checkliste (vor jedem Accept & Commit)

Stelle dir vor jedem Akzeptieren eines KI-generierten Diffs genau diese fünf Fragen:

1. **Umfang:** Ändert der Diff nur genau die Dateien, die zur Aufgabe gehören?
2. **Tests:** Sind alle bestehenden Prüftests (`tests/tag*`) unverändert geblieben?
3. **Verständnis:** Kannst du jede neue Funktion in zwei eigenen Sätzen erklären?
4. **Sicherheit & Datenschutz:** Stehen keine Keys/Secrets im Code, werden Eingaben validiert und Rechte im Backend geprüft?
5. **Beleg:** Hast du die Tests nach der Änderung wirklich selbst laufen lassen und grün gesehen?
