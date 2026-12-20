#!/usr/bin/env python3
"""Prüft web/data/pulse.json vor der Veröffentlichung."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


def fail(message: str) -> None:
    print(f"DATA CHECK FAILED: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "web" / "data" / "pulse.json")
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        fail(f"{target} ist nicht lesbar: {exc}")
    if data.get("schemaVersion") != 1 or data.get("city") != "Regensburg":
        fail("Schema oder Stadt stimmt nicht")
    try:
        generated = datetime.fromisoformat(str(data.get("generatedAt", "")).replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - generated).total_seconds()
        if not (-300 <= age <= 6 * 3600):
            fail(f"generatedAt liegt unerwartet weit von jetzt entfernt ({age:.0f}s)")
    except ValueError:
        fail("generatedAt ist kein gültiges Datum")
    stats = data.get("stats") or {}
    if stats.get("items") != len(data.get("items", [])) or stats.get("events") != len(data.get("events", [])):
        fail("Statistik passt nicht zu den Listen")
    if stats.get("sourcesTotal") != 4 or stats.get("sourcesOk", 0) < 3:
        fail("Zu wenige Quellen sind erreichbar")
    if len(data.get("events", [])) < 5 or len(data.get("items", [])) < 5:
        fail("Der Datenstand ist unbrauchbar dünn")
    if len(data.get("sources", [])) != 4:
        fail("Quellenstatus unvollständig")
    if not isinstance(data.get("last30days", {}).get("runs"), list):
        fail("last30days-Laufdaten fehlen")
    if not any(run.get("ok") for run in data.get("last30days", {}).get("runs", [])):
        fail("Kein erfolgreicher last30days-Suchlauf")
    seen_ids: set[str] = set()
    for entry in data.get("events", []) + data.get("items", []):
        entry_id = entry.get("id")
        if not entry_id or entry_id in seen_ids:
            fail(f"Fehlende oder doppelte ID: {entry_id}")
        seen_ids.add(entry_id)
        if not entry.get("title") or not entry.get("sourceLabel"):
            fail(f"Eintrag ohne Titel oder Quelle: {entry_id}")
        url = entry.get("url") or ""
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            fail(f"Ungültige URL bei {entry_id}: {url}")
        if not entry.get("firstSeenAt"):
            fail(f"firstSeenAt fehlt bei {entry_id}")
    raw = target.read_text(encoding="utf-8")
    for secret_name in ("SCRAPECREATORS_API_KEY", "api_key", "password"):
        if secret_name in raw:
            fail(f"Unerwünschtes Geheimnisfeld {secret_name} im öffentlichen Datenstand")
    print(
        f"Datenprüfung OK: {target.name} · {stats['items']} Fundstücke + {stats['events']} Termine · "
        f"{stats['sourcesOk']}/{stats['sourcesTotal']} Quellen · Stand {data['generatedAt']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
