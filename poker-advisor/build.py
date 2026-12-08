"""Inline the JS modules into src/index.template.html -> dist/index.html (one self-contained page)."""
from pathlib import Path

ROOT = Path(__file__).parent
MODULES = {"/*CORE*/": "core.js", "/*SCAN_TEMPLATES*/": "scan-templates.js", "/*SCANNER*/": "scanner.js", "/*AMOUNTS*/": "amounts.js"}

page = (ROOT / "src/index.template.html").read_text()
for marker, name in MODULES.items():
    assert marker in page, marker
    page = page.replace(marker, (ROOT / "src" / name).read_text())
out = ROOT / "dist"
out.mkdir(exist_ok=True)
(out / "index.html").write_text(page)
print("wrote", out / "index.html")
