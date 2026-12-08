"""Inline src/core.js into src/index.template.html -> dist/index.html (one self-contained page)."""
from pathlib import Path

ROOT = Path(__file__).parent
page = (ROOT / "src/index.template.html").read_text()
core = (ROOT / "src/core.js").read_text()
assert "/*CORE*/" in page and "/*TRAINED*/" in page
out = ROOT / "dist"
out.mkdir(exist_ok=True)
trained = (ROOT / "src/trained.js").read_text()
(out / "index.html").write_text(page.replace("/*CORE*/", core).replace("/*TRAINED*/", trained))
print("wrote", out / "index.html")
