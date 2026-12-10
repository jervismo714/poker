"""Inline the JS modules into src/index.template.html -> dist/index.html (one self-contained page).

    python3 build.py            rebuild dist/index.html, stamping the build time
    python3 build.py --check    exit 1 if dist/index.html is not the current build (the stamp is ignored)
"""
import gzip
import hashlib
import json
import re
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "dist"
MODULES = {"/*CORE*/": "core.js", "/*SCAN_TEMPLATES*/": "scan-templates.js", "/*SCANNER*/": "scanner.js",
           "/*AMOUNTS*/": "amounts.js", "/*SEATS*/": "seats.js", "/*TABLE*/": "table.js", "/*TRAINED*/": "trained.js",
           "/*BOT_ADAPTER*/": "bot-adapter.js"}
STAMP = re.compile(r'data-built="([^"]*)"')


def blueprint_header(blueprint: Path) -> dict:
    """The JSON header of dist/blueprint.mwb.gz (magic, little-endian length, JSON), or {} without the file."""
    if not blueprint.exists():
        return {}
    with gzip.open(blueprint) as f:
        data = f.read(8)
        return json.loads(f.read(struct.unpack("<I", data[4:8])[0]))


def render(built: str) -> str:
    page = (ROOT / "src/index.template.html").read_text()
    blueprint = OUT / "blueprint.mwb.gz"
    version = hashlib.sha256(blueprint.read_bytes()).hexdigest()[:10] if blueprint.exists() else "none"  # busts caches
    for marker, name in MODULES.items():
        assert marker in page, marker
        page = page.replace(marker, (ROOT / "src" / name).read_text())
    header = blueprint_header(blueprint)
    return (page.replace("/*BLUEPRINT_VERSION*/", version).replace("/*BUILD_TIME*/", built)
            .replace("/*BOT_TIME*/", str(header.get("exported_at", ""))).replace("/*BOT_ITERATIONS*/", str(header.get("iterations") or "")))


def main() -> int:
    target = OUT / "index.html"
    if "--check" in sys.argv:
        current = target.read_text() if target.exists() else ""
        match = STAMP.search(current)
        fresh = bool(match) and render(match.group(1)) == current
        print("dist/index.html is up to date" if fresh else "dist/index.html is stale: run python3 build.py")
        return 0 if fresh else 1
    OUT.mkdir(exist_ok=True)
    target.write_text(render(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")))
    print("wrote", target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
