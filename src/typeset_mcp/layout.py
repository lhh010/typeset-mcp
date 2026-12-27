"""Shared page geometry for the built-in themes (A4, 2.2cm/2.5cm margins)."""

PAGE_WIDTH_PT = 595.28
PAGE_HEIGHT_PT = 841.89
MARGIN_X_PT = 62.36  # 2.2 cm
MARGIN_Y_PT = 70.87  # 2.5 cm
TEXT_WIDTH_PT = round(PAGE_WIDTH_PT - 2 * MARGIN_X_PT, 2)  # 470.56
BODY_SIZE_PT = 10.5
CODE_SIZE_PT = 9.0

# beamer theme: 16:9 slides (typst presentation-16-9), 1.8cm/1.5cm margins
BEAMER_PAGE_WIDTH_PT = 841.89
BEAMER_PAGE_HEIGHT_PT = 473.86
BEAMER_MARGIN_X_PT = 51.02
BEAMER_MARGIN_Y_PT = 42.52
BEAMER_TEXT_WIDTH_PT = round(BEAMER_PAGE_WIDTH_PT - 2 * BEAMER_MARGIN_X_PT, 2)
BEAMER_BODY_SIZE_PT = 18.0
BEAMER_CODE_SIZE_PT = 13.0
LATIN_EM = 0.55  # rough advance of an average latin glyph
CJK_EM = 1.0
LINE_HEIGHT_EM = 1.8  # body line box: 0.8em leading plus paragraph spacing

# About three ordinary styled rows. Avoid moving a large table wholesale.
TABLE_TAIL_PT = 65
TABLE_KEEP_FRACTION = .48
TABLE_ROW_LIMIT_PT = 25

KNOWN_THEMES = ("minimal", "report", "beamer", "homework", "academic")
STYLES = ("classic", "modern", "editorial", "mono")
PAPER_GUTTER_PT = 16
PAPER_COLUMN_PT = (TEXT_WIDTH_PT - PAPER_GUTTER_PT) / 2


def image_area(theme: str) -> tuple[float, float]:
    if theme == "beamer":
        return BEAMER_TEXT_WIDTH_PT, (BEAMER_PAGE_HEIGHT_PT - 2 * BEAMER_MARGIN_Y_PT) * 0.82
    if theme == "homework":
        return PAGE_WIDTH_PT - 4 * 72 / 2.54, PAGE_HEIGHT_PT - 4 * 72 / 2.54
    width = PAPER_COLUMN_PT if theme == "academic" else TEXT_WIDTH_PT
    return width, PAGE_HEIGHT_PT - 2 * MARGIN_Y_PT


def design(settings: dict) -> tuple[str, str, str]:
    """Shared style defaults for both document and chapter builds."""
    style = settings.get("style", "classic")
    if style not in STYLES:
        style = "classic"
    paper = settings.get("theme") == "academic"
    family = settings.get("fontFamily", "serif" if paper or style == "editorial" else "sans")
    accent = settings.get("accent", "orange" if style == "editorial" else "blue")
    return style, family if family in ("serif", "sans") else "sans", "dark" if style == "mono" else accent
