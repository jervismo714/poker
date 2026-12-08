"""Inline the JS modules into src/index.template.html -> dist/index.html (one self-contained page)."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).parent
MODULES = {"/*CORE*/": "core.js", "/*SCAN_TEMPLATES*/": "scan-templates.js", "/*SCANNER*/": "scanner.js",
           "/*TRAINED*/": "trained.js"}

page = (ROOT / "src/index.template.html").read_text()
out = ROOT / "dist"
out.mkdir(exist_ok=True)
blueprint = out / "blueprint.mwb.gz"
version = hashlib.sha256(blueprint.read_bytes()).hexdigest()[:10] if blueprint.exists() else "none"  # busts caches
for marker, name in MODULES.items():
    assert marker in page, marker
    page = page.replace(marker, (ROOT / "src" / name).read_text())
(out / "index.html").write_text(page.replace("/*BLUEPRINT_VERSION*/", version))
print("wrote", out / "index.html")
