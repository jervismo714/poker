"""Inline src/core.js into src/index.template.html -> dist/index.html (one self-contained page)."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).parent
page = (ROOT / "src/index.template.html").read_text()
core = (ROOT / "src/core.js").read_text()
assert "/*CORE*/" in page and "/*TRAINED*/" in page
out = ROOT / "dist"
out.mkdir(exist_ok=True)
trained = (ROOT / "src/trained.js").read_text()
blueprint = out / "blueprint.mwb.gz"
version = hashlib.sha256(blueprint.read_bytes()).hexdigest()[:10] if blueprint.exists() else "none"  # busts caches
html = page.replace("/*CORE*/", core).replace("/*TRAINED*/", trained).replace("/*BLUEPRINT_VERSION*/", version)
(out / "index.html").write_text(html)
print("wrote", out / "index.html")
