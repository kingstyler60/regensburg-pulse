# Regensburg Pulse

**Was läuft in Regensburg – und was hättest du fast verpasst?**

Eine kostenlose, installierbare Web-App, die einmal pro Tag nach Veranstaltungen,
Community-Hinweisen und lokalen Neuigkeiten aus Regensburg sucht. Kein Fahrer-Index,
keine Wetterprognose und kein Umsatzversprechen.

**Link:** https://kingstyler60.github.io/regensburg-pulse/

## Was zeigt die Seite?

- **Demnächst:** kommende Partys, Konzerte, Kulturtermine und weitere Events aus
  AllEvents und Eventbrite – gebündelt statt in zehn Tabs.
- **Community-Tipps:** was Menschen aus r/Regensburg empfehlen oder berichten.
  Die seltenen, konkreten Hinweise stehen bewusst vorn.
- **Lokale Nachrichten:** aktuelle Ankündigungen und Berichte aus Google News RSS.
- **last30days:** drei tägliche Suchläufe (`Regensburg Party`, `Regensburg Techno`,
  `Regensburg Konzert`) mit der offiziellen Open-Source-Engine des
  [last30days-Skills](https://github.com/mvanhorn/last30days-skill). Gefundene
  Doppelungen werden mit den Community-Fundstücken zusammengeführt.
- **Insider-Kanäle:** direkt verlinkte Anlaufstellen, die in der Community genannt
  werden – z. B. die Stadtpuls-App, der WhatsApp-Kanal „Regensburg ❤️“ und das
  Schauer-Kollektiv auf Instagram.

## Was passiert jeden Tag?

GitHub Actions startet einmal täglich (ca. 05:17 Uhr deutscher Zeit) und bei jedem
manuellen Anstoß. Der Job:

1. holt öffentliche Beiträge und Antworten aus r/Regensburg über den freien
   Arctic-Shift-Archivdienst,
2. liest die öffentlich ausgezeichneten Termine von AllEvents und Eventbrite,
3. durchsucht Google News RSS nach lokalen Event-Meldungen,
4. führt die `last30days`-Engine mit `yt-dlp` für Reddit und YouTube aus,
5. prüft den neuen Datenstand und speichert ihn in `web/data/pulse.json`,
6. veröffentlicht die fertige Seite kostenlos auf GitHub Pages.

Der Datenstand wird täglich als Commit gesichert. Damit bleibt die geplante
Automatik aktiv und die Seite zeigt transparent, wann zuletzt gesucht wurde.
Wenn eine Quelle vorübergehend ausfällt, bleiben die zuletzt gefundenen Einträge
dieser Quelle erhalten; die Seite zeigt den Status unten bei den Quellen an.

Die Seite ist eine PWA: Auf dem iPhone lässt sie sich über Safari → Teilen →
„Zum Home-Bildschirm“ installieren, auf Android über Chrome → „App installieren“.
Der zuletzt geladene Stand bleibt bei fehlender Verbindung verfügbar.

## Kosten und Grenzen

**Kosten:** 0 €. Kein Vercel-Konto, kein Server, keine Datenbank, keine bezahlten
APIs und keine Zugangsdaten nötig. Genutzt werden kostenlose, öffentlich
zugängliche Quellen sowie die kostenlose Open-Source-Engine von last30days.
Claude Code oder ein KI-Abonnement ist für die tägliche Automatik **nicht**
erforderlich.

**Grenzen – ehrlich gesagt:**

- Instagram-Stories, private WhatsApp-Gruppen und TikTok werden **nicht**
  vollständig überwacht. Diese Plattformen bieten keine dauerhaft kostenlose
  allgemeine Suche. Die von Einheimischen empfohlenen öffentlichen Kanäle sind
  deshalb separat verlinkt.
- `last30days` sucht themenbezogen in den letzten 30 Tagen. Ohne KI-Agent und
  Bezahlschlüssel liefert es vor allem Reddit- und YouTube-Treffer. Die tägliche
  Automatik nutzt die Engine direkt; die redaktionelle Zusammenführung übernimmt
  der feste Collector. Das ist nachvollziehbar und kostenlos, aber weniger
  umfassend als ein kommerzieller Social-Monitor.
- Die 30-Tage-Suche kann auch ältere Gespräche zeigen. Termine werden deshalb
  separat und nach Datum sortiert dargestellt.
- Öffentliche Quellen können sich ändern oder vorübergehend nicht erreichbar
  sein. Details zu Terminen immer beim Veranstalter prüfen.
- Auch viele Quellen zusammen sind kein Versprechen, dass du garantiert nichts
  mehr verpasst. Die Seite zeigt, was sie gefunden hat, und wo Lücken bleiben.

## Aufbau

| Pfad | Zweck |
| --- | --- |
| `collector/collect.py` | sammelt, filtert und führt alle Quellen zusammen |
| `collector/validate.py` | prüft den Datenstand vor jeder Veröffentlichung |
| `web/index.html` | Seitengerüst |
| `web/assets/style.css` | Gestaltung |
| `web/assets/app.js` | Filter, Karten, Offline-Fallback, PWA-Registrierung |
| `web/sw.js` | Service Worker für Offline-Nutzung |
| `web/data/pulse.json` | täglich erzeugter Datenstand |
| `.github/workflows/daily.yml` | tägliche Aktualisierung und Veröffentlichung |
| `tests/e2e.mjs` | Browser-Test für Desktop, Smartphone, Filter und Offline |

## Lokal starten

Voraussetzungen: Python 3.12+ und Node.js 20+.

```bash
npm install
npm run serve          # http://127.0.0.1:8765/regensburg-pulse/
npm run test:e2e       # in einem zweiten Terminal, während serve läuft
```

Den Datenstand neu erzeugen (benötigt eine lokale Kopie des last30days-Skills
und `yt-dlp`):

```bash
python collector/collect.py
python collector/validate.py
```

Für die lokale Datenerzeugung kann der Pfad zum Skill über `LAST30DAYS_ROOT`
gesetzt werden. In GitHub Actions wird die geprüfte Version automatisch geholt.
Der aktuelle Workflow verwendet `last30days` v5.1.0 (Commit
`827d1080b3dfde26158dc8705176d3dfbef8061c`).

## Lizenz und Herkunft

Der eigene Code dieses Projekts darf frei angepasst werden. Die
`last30days`-Engine wird nicht kopiert, sondern in der Automatik aus ihrem
öffentlichen Repository (MIT-Lizenz) geladen. Die angezeigten Inhalte gehören
jeweils den verlinkten Quellen.
