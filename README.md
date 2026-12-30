# Aixtraball Vereinskleidung

Kleiner mobiler Vereinsshop für Sammelbestellungen. Es findet keine Online-Zahlung statt.

- **Selbstzahler:** alle freigegebenen Artikel, beliebige Größenvarianten aus dem Katalog und mehrere Stücke.
- **Neumitglieder:** genau ein Artikel PANAMA+ (000005-0001), Größe nach Auswahl, Rauchgrau (13007), auf Vereinskosten. Die App prüft die Auswahl und Menge serverseitig. Ob eine Person berechtigt ist, prüft der Verein; die App besitzt keine Mitgliederverwaltung.
- Beide Einkaufsbereiche füllen denselben Warenkorb. Eine gemeinsame Bestellung enthält Vereinskosten und Selbstzahlerpositionen, die serverseitig getrennt gespeichert und in einer Bestellbenachrichtigung übermittelt werden.
- Artikel, Hersteller-SKU, Stoffangaben, abgebildete Farbe und verfügbare Größen sind in `app/catalog.json` hinterlegt, basierend auf dem Vereinskleidungsvorschlag vom Dezember 2026. Pontiac ist nur einmal enthalten. Die Artikelbilder stammen aus den zugehörigen Katalogabbildungen (PANAMA+ Rauchgrau: Herstellerfoto, Produkt 000005-0001/Farbcode 13007); sie zeigen keine Stick-Vorschau. Preise sind derzeit nicht definiert und werden im Rahmen der Sammelbestellung kommuniziert.
- Weitere Farben nur nach Freigabe und eindeutiger Zuordnung zur Artikelnummer; momentan sind die konkret abgebildeten Farben auswählbar.
- Historische Bestellungen bleiben in `orders/pending.yml` unverändert erhalten. Neue Einträge enthalten Artikelname und SKU sowie die Farbe mit Farbcode; die Bestellübersicht stellt beide Formate dar. Die frühere Datei `config/items.yml` wird für den neuen Katalog nicht mehr ausgewertet. Sie wird nicht gelöscht.
- Die bestehende Konfiguration für CAPTCHA, Mailversand und Pushover sowie die beiden Docker-Volumes bleiben unverändert. Es werden keine Produktionsdaten migriert oder neu initialisiert.

## Lokale Tests

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
flake8 app --max-line-length=120
pytest -q
```

Die Tests verwenden temporäre Bestelldateien und deaktivieren Benachrichtigungen. Vor einem Rollout die produktive Bestelldatei separat sichern und nach dem Containerwechsel darauf achten, dass das vorhandene Orders-Volume eingebunden bleibt.
