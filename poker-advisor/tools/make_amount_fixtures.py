"""Render tests/fixtures/amounts-synthetic.png: gold "<n> BB" lines in two fonts that are NOT among
the scanner's digit-template fonts (Loma Bold, Inter Display Bold), so the tests cover digits 0 and 1
and the decimal point on typefaces the templates were not built from.

Each line sits in its own 90 px band; tests/amounts.test.js lists the expected values per band.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "amounts-synthetic.png"
FONTS = ["/usr/share/fonts/opentype/tlwg/Loma-Bold.otf", "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"]
LINES = ["10.5", "100", "0.5", "70.5"]
GOLD, FELT = (255, 214, 90), (22, 52, 17)
BAND, WIDTH = 90, 420


def main() -> None:
    img = Image.new("RGB", (WIDTH, BAND * len(LINES) * len(FONTS)), FELT)
    draw = ImageDraw.Draw(img)
    for f, font_path in enumerate(FONTS):
        big, small = ImageFont.truetype(font_path, 44), ImageFont.truetype(font_path, 34)
        for l, text in enumerate(LINES):
            y = (f * len(LINES) + l) * BAND + 20
            draw.text((30, y), text, font=big, fill=GOLD)
            draw.text((30 + draw.textlength(text, font=big) + 12, y + 8), "BB", font=small, fill=GOLD)
    img.save(OUT)


if __name__ == "__main__":
    main()
