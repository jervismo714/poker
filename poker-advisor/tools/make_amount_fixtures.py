"""Render tests/fixtures/amounts-synthetic.png and amounts-tight.png: gold "<n> BB" lines in two fonts
that are NOT among the scanner's digit-template fonts (Loma Bold, Inter Display Bold), so the tests cover
digits 0 and 1, decimal points, thousands separators and comma decimals on typefaces the templates were
not built from. The "tight" image draws digits so close that they touch, as on blurred or shrunk screenshots.

The button-*.png screens hold one action button each, to test that a "Check" label is recognised
positively and that an unlabelled or other button never counts as "no bet".

Each line sits in its own 90 px band; tests/amounts.test.js lists the expected values per band.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
FONTS = ["/usr/share/fonts/opentype/tlwg/Loma-Bold.otf", "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"]
LINES = ["10.5", "100", "0.5", "70.5", "1.000", "1,000", "6,5"]
TIGHT_LINES = ["100", "10", "25", "110", "1001"]
OVERLAP = 0.16  # fraction of each digit's advance that the next digit overlaps
GOLD, FELT = (255, 214, 90), (22, 52, 17)
BAND, WIDTH = 90, 420


def draw_line(draw, xy, text, font, tight):
    x, y = xy
    if not tight:
        draw.text(xy, text, font=font, fill=GOLD)
        return x + draw.textlength(text, font=font)
    for ch in text:
        draw.text((x, y), ch, font=font, fill=GOLD)
        x += draw.textlength(ch, font=font) * (1 - OVERLAP)
    return x


def render(lines: list[str], tight: bool) -> Image.Image:
    img = Image.new("RGB", (WIDTH, BAND * len(lines) * len(FONTS)), FELT)
    draw = ImageDraw.Draw(img)
    for f, font_path in enumerate(FONTS):
        big, small = ImageFont.truetype(font_path, 44), ImageFont.truetype(font_path, 34)
        for l, text in enumerate(lines):
            y = (f * len(lines) + l) * BAND + 20
            end = draw_line(draw, (30, y), text, big, tight)
            draw.text((end + 12, y + 8), "BB", font=small, fill=GOLD)
    return img


def button_screen(word: str | None, font_path: str) -> Image.Image:
    """A dark full-size screenshot whose only content is the middle action button, labelled `word`."""
    img = Image.new("RGB", (1206, 2622), (14, 18, 14))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((390, 2360, 780, 2510), 14, fill=(45, 45, 45))
    if word:
        font = ImageFont.truetype(font_path, 64)
        draw.text((585, 2435), word, font=font, fill=(255, 255, 255), anchor="mm")
    return img


def stray_mark_screen() -> Image.Image:
    """"1<mark>5 BB" with an oversized comma (and then a tall bar) between the digits: not a separator."""
    img = Image.new("RGB", (WIDTH, BAND * 2), FELT)
    draw = ImageDraw.Draw(img)
    big, small, huge = (ImageFont.truetype(FONTS[0], n) for n in (44, 34, 90))
    for row, (mark, font, dy) in enumerate([(",", huge, -34), ("|", big, 0)]):
        y = row * BAND + 20
        draw.text((30, y), "1", font=big, fill=GOLD)
        x = 30 + draw.textlength("1", font=big)
        draw.text((x, y + dy), mark, font=font, fill=GOLD)
        x += draw.textlength(mark, font=font)
        draw.text((x, y), "5", font=big, fill=GOLD)
        draw.text((x + draw.textlength("5", font=big) + 12, y + 8), "BB", font=small, fill=GOLD)
    return img


CHIP_LINES = ["2BB", "6.5BB", "10BB", "100BB"]


def chip_label_screen() -> Image.Image:
    """White "<n>BB" chip labels, digits and Bs at one size, in two fonts; rows start at y=300, 90 px apart."""
    img = Image.new("RGB", (WIDTH, 1000), (30, 90, 30))
    draw = ImageDraw.Draw(img)
    for f, font_path in enumerate(FONTS):
        font = ImageFont.truetype(font_path, 40)
        for l, text in enumerate(CHIP_LINES):
            draw.text((30 + f * 210, 300 + l * 90), text, font=font, fill=(255, 255, 255))
    return img


def main() -> None:
    chip_label_screen().save(FIXTURES / "chip-labels.png")
    stray_mark_screen().save(FIXTURES / "amounts-stray-mark.png")
    for name, word, font in [("check", "Check", FONTS[0]), ("check-inter", "Check", FONTS[1]),
                             ("call-grey", "Call", FONTS[0]), ("fold-only", "Fold", FONTS[1]), ("blank", None, FONTS[0])]:
        button_screen(word, font).save(FIXTURES / f"button-{name}.png")
    render(LINES, tight=False).save(FIXTURES / "amounts-synthetic.png")
    render(TIGHT_LINES, tight=True).save(FIXTURES / "amounts-tight.png")


if __name__ == "__main__":
    main()
