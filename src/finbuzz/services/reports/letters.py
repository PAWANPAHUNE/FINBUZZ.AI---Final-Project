"""Letters for the PDF. Hindi letters join and change their order, so they must be shaped.

fpdf2 shapes with uharfbuzz, which is not installed. matplotlib, which is, brings the same shaping
engine (HarfBuzz, through libraqm). This file hands its glyphs to fpdf2.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from types import SimpleNamespace

import matplotlib
from fontTools.ttLib import TTFont
from fpdf import FPDF
from fpdf.fonts import TTFFont
from matplotlib import ft2font

FAMILY = "report"
_LATIN = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
# Path, place in the collection of the normal and of the bold letters. The first that exists and
# has all needed letters is used. Nothing of these files is stored in Finbuzz; a PDF holds only
# the letters it shows.
_HINDI = (
    ("/System/Library/Fonts/Supplemental/Devanagari Sangam MN.ttc", 0, 1),
    ("/System/Library/Fonts/Kohinoor.ttc", 0, 3),
    ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", 0, None),
    ("/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf", 0, None),
)
_NEEDED = "₹0123456789%,.-+()/:AZaz" + "कक्षत्रज्ञश्रड़फ़िीेैोौंँ्।"
SHAPING = {
    "use_shaping_engine": True, "features": {}, "direction": None, "script": None,
    "language": None, "fragment_direction": None, "paragraph_direction": None,
}  # fmt: skip


class NoLetters(Exception):
    """There is no font with the letters of this language on this computer."""


@cache
def _has(path: str, index: int) -> frozenset[int]:
    with TTFont(path, fontNumber=index, lazy=True) as font:
        return frozenset(font.getBestCmap())


@cache
def hindi_font() -> tuple[str, int, int | None]:
    for path, normal, bold in _HINDI:
        if Path(path).exists() and all(ord(c) in _has(path, normal) for c in _NEEDED):
            return path, normal, bold
    raise NoLetters("this computer has no font for Hindi, so there is no Hindi PDF")


def add(pdf: FPDF, *, hindi: bool) -> frozenset[int]:
    """Adds the normal and the bold letters. Returns which letters there are."""
    if not hindi:
        pdf.add_font(FAMILY, "", str(_LATIN / "DejaVuSans.ttf"))
        pdf.add_font(FAMILY, "B", str(_LATIN / "DejaVuSans-Bold.ttf"))
        return _has(str(_LATIN / "DejaVuSans.ttf"), 0)
    path, normal, bold = hindi_font()
    for style, index in (("", normal), ("B", normal if bold is None else bold)):
        pdf.add_font(FAMILY, style, path, collection_font_number=index)
        font = pdf.fonts[FAMILY + style]
        font.__class__ = _shaped(path, index)
    pdf.text_shaping = dict(SHAPING)
    return _has(path, normal)


def _shaped(path: str, index: int) -> type[TTFFont]:
    """One for each PDF. fpdf2 asks for the same text again and again, in units of the font and so
    for every size alike. What was shaped is kept until the file is made and no longer."""
    face = ft2font.FT2Font(path, face_index=index)
    # One pixel is one unit of the font, so nothing is rounded.
    face.set_size(face.units_per_EM, 72)
    done: dict[str, tuple[list, list]] = {}

    class Shaped(TTFFont):
        __slots__ = ()

        def perform_harfbuzz_shaping(self, text, font_size_pt, text_shaping_params):
            """The glyphs and their places, in the form that fpdf2 expects from uharfbuzz."""
            if text in done:
                return done[text]
            widths, names = self.ttfont["hmtx"].metrics, self.ttfont.getGlyphName
            infos, places, pen, at, last = [], [], 0, 0, 0
            for item in face._layout(text, ft2font.LoadFlags.NO_HINTING):
                if text.startswith(item.char, at):
                    last, at = at, at + len(item.char)
                glyph = int(item.glyph_index)
                wide = widths[names(glyph)][0]
                infos.append(SimpleNamespace(codepoint=glyph, cluster=last))
                places.append(SimpleNamespace(
                    x_advance=wide, y_advance=0, x_offset=round(item.x - pen),
                    y_offset=round(item.y),
                ))  # fmt: skip
                pen += wide
            done[text] = infos, places
            return done[text]

    return Shaped
