"""Draw synthetic table screenshots for scanner tests -> tests/fixtures/synthetic/.

Cards are drawn with typefaces that are NOT in the template set (italic, serif, mono),
in four- and two-colour decks, normal and condensed widths, at the same layout as
the real fixtures. tests/scanner.test.js checks that every card is read correctly or
left unknown, never read as a different card, and that most cards are read.

Fonts are found by file name like tools/make_scan_templates.py (Debian/Ubuntu
fonts-liberation, fonts-dejavu, fonts-freefont-ttf, fonts-crosextra-caladea).

    python3 tools/make_scan_fixtures.py [--fonts-dir DIR]
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from make_scan_templates import FONT_DIRS, find_fonts

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures" / "synthetic"
W, H = 1206, 2622
FELT = (20, 110, 40)
FACE = (245, 245, 245)
RANKS = "23456789TJQKA"
SYMBOL = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
COLOURS = {
    4: {"c": (40, 140, 40), "d": (30, 90, 200), "h": (210, 30, 30), "s": (20, 20, 20)},
    2: {"c": (20, 20, 20), "d": (210, 30, 30), "h": (210, 30, 30), "s": (20, 20, 20)},
}
# (font file, deck colours, width factor, image scale, fixed cards or None for a random deal):
# typefaces unlike the templates. The downscaled cases hold the ranks that a loose acceptance
# rule misread on small glyphs (K as A, 9 as Q).
CASES = [
    ("LiberationSans-BoldItalic.ttf", 4, 1.0, 1.0, None),
    ("LiberationSerif-Bold.ttf", 2, 1.0, 1.0, None),
    ("DejaVuSansMono-Bold.ttf", 4, 0.65, 1.0, None),
    ("FreeSansBoldOblique.ttf", 2, 0.65, 1.0, None),
    ("Caladea-Bold.ttf", 4, 0.65, 1.0, None),
    ("DejaVuSerif-Bold.ttf", 2, 1.0, 1.0, None),
    ("FreeSerifBoldItalic.ttf", 4, 1.0, 0.5, ["Kc", "Ks", "Kd", "Kh", "9c", "9s", "9d"]),
    ("LiberationSans-Regular.ttf", 4, 1.0, 0.4, ["9s", "9h", "Kc", "Ks", "9c", "9d", "Kh"]),
]
PIP_FONT = "DejaVuSans.ttf"


def draw_card(img: Image.Image, x: int, y: int, w: int, card: str, rank_font, pip_font, big_font,
              colours: dict, width: float) -> None:
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x, y, x + w, y + round(w * 1.43)), radius=10, fill=FACE)
    ink = colours[card[1]]
    text = "10" if card[0] == "T" else card[0]
    glyph = Image.new("L", (240, 140), 0)
    ImageDraw.Draw(glyph).text((5, 5), text, font=rank_font, fill=255)
    glyph = glyph.crop(glyph.getbbox())
    glyph = glyph.resize((max(1, round(glyph.width * width)), glyph.height))
    img.paste(Image.new("RGB", glyph.size, ink), (x + round(w * 0.1), y + round(w * 0.09)), glyph)
    d.text((x + round(w * 0.09), y + round(w * 0.09) + glyph.height + 8), SYMBOL[card[1]], font=pip_font, fill=ink)
    d.text((x + round(w * 0.33), y + round(w * 0.55)), SYMBOL[card[1]], font=big_font, fill=ink)


def make_case(index: int, font: str, deck: int, width: float, scale: float, cards: list[str] | None,
              pip: str) -> dict:
    cards = cards or random.Random(index).sample([r + s for r in RANKS for s in "cdhs"], 7)
    hole, board = cards[:2], cards[2:]
    img = Image.new("RGB", (W, H), FELT)
    rank_font = ImageFont.truetype(font, 46)
    pip_font, big_font = ImageFont.truetype(pip, 36), ImageFont.truetype(pip, 80)
    for i, card in enumerate(board):
        draw_card(img, 244 + 145 * i, 1216, 136, card, rank_font, pip_font, big_font, COLOURS[deck], width)
    for i, card in enumerate(hole):
        draw_card(img, 200 + 130 * i, 1930, 122, card, rank_font, pip_font, big_font, COLOURS[deck], width)
    if scale != 1.0:
        img = img.resize((round(W * scale), round(H * scale)), Image.BOX)
    suffix = "" if scale == 1.0 else f"-{round(scale * 100)}pct"
    name = f"{index:02d}-{Path(font).stem}-{deck}colour{suffix}.png"
    img.save(OUT / name, optimize=True)
    return {"file": name, "scale": scale, "hole": hole, "board": board}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fonts-dir", type=Path, action="append", default=[])
    dirs = parser.parse_args().fonts_dir + FONT_DIRS
    fonts = find_fonts([c[0] for c in CASES], dirs)
    [pip] = find_fonts([PIP_FONT], dirs)
    OUT.mkdir(parents=True, exist_ok=True)
    cases = [make_case(i, font, *case[1:], pip) for i, (font, case) in enumerate(zip(fonts, CASES))]
    (OUT / "expected.json").write_text(json.dumps(cases, indent=1) + "\n")
    print(f"wrote {len(cases)} fixtures to {OUT}")


if __name__ == "__main__":
    main()
