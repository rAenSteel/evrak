#!/usr/bin/env python3
"""Syncs all 15+ shared desktop locale packs into Flutter mobile/assets/locales/."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "resources" / "locales"
DST = ROOT / "mobile" / "assets" / "locales"
DST.mkdir(parents=True, exist_ok=True)

count = 0
for p in sorted(SRC.glob("*.json")):
    shutil.copy2(p, DST / p.name)
    count += 1
print(f"Synced {count} locale packs -> {DST}")
