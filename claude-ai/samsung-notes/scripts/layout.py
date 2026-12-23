"""Berechnet Textfeld-Groessen so, dass der Text knapp hineinpasst (kein blauer Ueberlauf-Haken).

Kalibriert an Feldern, die in Samsung Notes von Hand passend gezogen wurden:
  1 Schriftgroessen-Einheit = U Seiten-Pixel, Zeilenhoehe = LINE * U * groesse
  Hoehe  = PAD_Y + zeilen * LINE * U * groesse
  Breite = PAD_X + textbreite (gemessen mit Noto Sans, auf Samsungs Schrift skaliert)
"""
from functools import lru_cache
from pathlib import Path
from PIL import ImageFont

U = 5.81            # Seiten-Pixel pro Schriftgroessen-Einheit
LINE = 1.195        # Zeilenhoehe in em (am Tablet an 7- bis 11-zeiligen Feldern gemessen; 1.17 -> blaue Ecke)
PAD_Y = 46.0        # Innenrand oben + unten (gemessen ~44-46)
PAD_X = 93.0        # Innenrand links + rechts (16 * U)
WIDTH_FACTOR = 0.86 # Samsung-Schrift ist schmaler als Noto Sans
# Schriften liegen im Skill-Ordner (fonts/, SIL Open Font License) - die Breitenmessung muss mit Noto Sans
# erfolgen, sonst stimmen die Feldgroessen nicht.
_FONT_DIR = Path(__file__).resolve().parent.parent / 'fonts'
FONTS = {False: str(_FONT_DIR / 'NotoSans-Regular.ttf'), True: str(_FONT_DIR / 'NotoSans-Bold.ttf')}


@lru_cache(None)
def _font(bold):
    return ImageFont.truetype(FONTS[bold], 1000)


EMOJI_EM = 1.0      # Emojis sind in Samsung Notes ca. 1 em breit (Noto Sans kennt sie nicht)


def _is_emoji(ch):
    c = ord(ch)
    return c >= 0x1F000 or 0x2600 <= c <= 0x27BF or 0x2B00 <= c <= 0x2BFF


def text_width(line, size, bold=False):
    line = line.replace('️', '').replace('‍', '')
    emojis = sum(1 for ch in line if _is_emoji(ch))
    rest = ''.join(ch for ch in line if not _is_emoji(ch))
    return (_font(bold).getlength(rest) / 1000 * WIDTH_FACTOR + emojis * EMOJI_EM) * U * size


def wrap(text, size, max_inner, bold=False):
    lines = []
    for para in text.split('\n'):
        cur = ''
        for word in para.split(' '):
            cand = word if not cur else cur + ' ' + word
            if cur and text_width(cand, size, bold) > max_inner:
                lines.append(cur); cur = word
            else:
                cur = cand
        lines.append(cur)
    return lines


def fit(text, size, left, top, max_width=None, bold=False, line_sizes=None):
    """Liefert (links, oben, rechts, unten, text_mit_umbruechen).
    line_sizes: optional Schriftgroesse je Zeile (fuer gemischte Groessen)."""
    if max_width:
        lines = wrap(text, size, max_width - PAD_X, bold)
    else:
        lines = text.split('\n')
    sizes = line_sizes or [size] * len(lines)
    w = PAD_X + max(text_width(l, s, bold) for l, s in zip(lines, sizes)) + 4
    h = PAD_Y + sum(LINE * U * s for s in sizes)
    return left, top, left + w, top + h, '\n'.join(lines)
