"""Render rank and suit glyph templates for the screenshot scanner -> src/scan-templates.js.

Each template is a glyph cropped to its ink bounding box and area-averaged onto a
GRID_W x GRID_H grid (one hex digit of ink coverage per cell), matching
`normalizeGlyph` in src/scanner.js. Several fonts, widths and small rotations
are rendered so that one card skin's typeface is not baked in.

The committed templates were generated on Debian/Ubuntu with the fonts-liberation,
fonts-dejavu, fonts-inter, fonts-crosextra-carlito and fonts-freefont-ttf packages.
Fonts are looked up by file name under the usual Linux and macOS font folders, or
under --fonts-dir; a missing font is an error so the output stays reproducible.

    python3 tools/make_scan_templates.py [--fonts-dir DIR]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

GRID_W, GRID_H = 12, 16
SIZE = 160
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "scan-templates.js"

FONT_DIRS = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts",
             Path("/Library/Fonts"), Path.home() / "Library" / "Fonts"]
RANK_FONTS = ["LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "Inter-Bold.otf",
              "Inter-ExtraBold.otf", "Carlito-Bold.ttf", "FreeSansBold.ttf"]
SUIT_FONTS = ["DejaVuSans.ttf", "FreeSans.ttf"]
# Glyph text -> rank letter. "10" and "T" are both used for tens.
RANK_GLYPHS = {"A": "A", "K": "K", "Q": "Q", "J": "J", "10": "T", "T": "T",
               **{str(n): str(n) for n in range(2, 10)}}
SUIT_GLYPHS = {"♣": "c", "♦": "d", "♥": "h", "♠": "s"}
# Chip-amount digits (pot, bet, stacks): upright, bold, often condensed.
DIGIT_GLYPHS = {str(n): str(n) for n in range(10)}
DIGIT_WIDTHS = (1.0, 0.85, 0.7)
# Chip-label glyphs ("2BB" beside a bet): digits plus a capital B, all drawn at one size.
LABEL_GLYPHS = {**DIGIT_GLYPHS, "B": "B"}
# Action-button words, to tell a "Check" button from "Call", "Fold" and friends. Words are wide, so they
# use a wider grid than single glyphs.
WORD_GRID_W, WORD_GRID_H = 32, 10
WORDS = {w: w for w in ("Check", "Call", "Fold", "Bet", "Raise", "All-in", "Wait")}
# Words captured from real screens, for text the fonts above cannot render (ClubGG in Chinese: "讓牌" = Check).
CAPTURED_WORDS = [["Check", "03a101333ae5333104a19d00009d200033e534988989887106f39f06fcdfdcf9888882f77f3f6db006f5af26d47f84f94aaa409aec2ed97006fddda6e69f87f92333108bfb8ef96006e20006facfaaf96aaa406bfc8ef96006fddd014af656215cdb749bfb9ee99208c25f03ea31bd119a38c27ce78f57810cc03f2aaaacffaa9c8bc47cd437ff401d703f000000cf007a33301aa76039a12b303f0000009d00"]]
WIDTHS = (1.0, 0.7)       # 0.7 approximates condensed card typefaces
ROTATIONS = (-7, 0, 7)    # fanned hole cards are tilted a few degrees


def render(text: str, font_path: str, width: float, angle: float) -> Image.Image:
    font = ImageFont.truetype(font_path, SIZE)
    img = Image.new("L", (SIZE * 3, SIZE * 2), 0)
    ImageDraw.Draw(img).text((SIZE // 2, SIZE // 4), text, font=font, fill=255)
    img = img.crop(img.getbbox())
    img = img.resize((max(1, round(img.width * width)), img.height), Image.LANCZOS)
    return img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=0)


def normalize(img: Image.Image, grid_w: int = GRID_W, grid_h: int = GRID_H) -> str:
    mask = img.point(lambda v: 255 if v >= 128 else 0)
    box = mask.getbbox()
    grid = mask.crop(box).resize((grid_w, grid_h), Image.BOX)
    return "".join(f"{round(v / 255 * 15):x}" for v in grid.tobytes())


def templates(glyphs: dict[str, str], fonts: list[str], widths=WIDTHS,
              rotations=ROTATIONS, grid=(GRID_W, GRID_H)) -> list[list[str]]:
    out = []
    for text, label in glyphs.items():
        seen = set()
        for font in fonts:
            for width in widths:
                for angle in rotations:
                    grid_hex = normalize(render(text, font, width, angle), *grid)
                    if grid_hex not in seen:
                        seen.add(grid_hex)
                        out.append([label, grid_hex])
    return out


def find_fonts(names: list[str], dirs: list[Path]) -> list[str]:
    found = {}
    for d in dirs:
        if d.is_dir():
            for path in sorted(d.rglob("*")):
                found.setdefault(path.name, str(path))
    missing = [n for n in names if n not in found]
    if missing:
        sys.exit(f"fonts not found: {', '.join(missing)} (searched {', '.join(map(str, dirs))}; "
                 "see the module docstring for the packages, or pass --fonts-dir)")
    return [found[n] for n in names]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fonts-dir", type=Path, action="append", default=[],
                        help="extra folder to search for the font files (repeatable)")
    dirs = parser.parse_args().fonts_dir + FONT_DIRS
    data = {"gridW": GRID_W, "gridH": GRID_H,
            "wordGridW": WORD_GRID_W, "wordGridH": WORD_GRID_H,
            "ranks": templates(RANK_GLYPHS, find_fonts(RANK_FONTS, dirs)),
            "suits": templates(SUIT_GLYPHS, find_fonts(SUIT_FONTS, dirs)),
            "digits": templates(DIGIT_GLYPHS, find_fonts(RANK_FONTS, dirs), DIGIT_WIDTHS, (0,)),
            "label": templates(LABEL_GLYPHS, find_fonts(RANK_FONTS, dirs), DIGIT_WIDTHS, (0,)),
            "words": CAPTURED_WORDS + templates(WORDS, find_fonts(RANK_FONTS, dirs), DIGIT_WIDTHS, (0,), (WORD_GRID_W, WORD_GRID_H))}
    body = json.dumps(data, separators=(",", ":"))
    OUT.write_text(
        "/* Generated by tools/make_scan_templates.py: do not edit. */\n"
        "(function (root, data) {\n"
        "  if (typeof module === 'object' && module.exports) module.exports = data;\n"
        "  else root.PokerScanTemplates = data;\n"
        f"}})(typeof self !== 'undefined' ? self : this, {body});\n"
    )
    print(f"wrote {OUT} ({len(data['ranks'])} rank, {len(data['suits'])} suit, "
          f"{len(data['digits'])} digit, {len(data['words'])} word, {len(data['label'])} label templates)")


if __name__ == "__main__":
    main()
