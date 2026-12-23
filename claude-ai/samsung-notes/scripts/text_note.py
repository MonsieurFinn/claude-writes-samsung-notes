"""Neue Samsung-Notiz ohne PDF: Fliesstext, Listen, Textfelder, Bilder.

  python3 scripts/text_note.py <notiz.json> <ausgabe.sdocx>

notiz.json:
{
 "absaetze": [                                   # Fliesstext, von oben nach unten
   {"text": "Lernzettel", "size": 12, "bold": true, "farbe": "#3396FF"},
   {"text": "normaler Absatz"},
   {"text": "Punkt", "liste": "punkt"},            # punkt | nummer | check | check_erledigt
   {"text": "Schritt", "liste": "nummer", "nummer": 1},
   {"text": "eingerueckt", "einzug": 1, "ausrichtung": "mitte"},   # links | mitte | rechts
   {"text": "Wort markiert", "markiert": [[0, 4, "#FFF400"]], "fett": [[5, 13]], "kursiv": [], "unterstrichen": []}
 ],
 "textfelder": [ {"text": "frei", "x": 1100, "y": 300, "size": 7, "max_breite": 600} ],
 "bilder":     [ {"datei": "pfad.png", "x": 1100, "y": 600, "breite": 500} ]
}
Koordinaten in Seiten-Pixeln: Seite ist 1848 breit; eine Fliesstextzeile in Groesse 7 ist ca. 48 px hoch.
"""
import io, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from sdocx import Sdocx, Page, TextBox as T, set_media_id, u32
import layout
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent      # Skill-Ordner
V = ROOT / 'vorlagen'
TPL_BOX = T((V / 'textfeld.bin').read_bytes())          # leeres Textfeld-Objekt
TPL_IMAGE = (V / 'bild.bin').read_bytes()               # Bild-Objekt ohne Anker
LISTEN = {'punkt': (T.BULLET, 0), 'nummer': (T.NUMBERED, None), 'check': (T.CHECKLIST, 0),
          'check_erledigt': (T.CHECKLIST, 1)}
AUSR = {'links': T.LEFT, 'mitte': T.CENTER, 'rechts': T.RIGHT}
argb = lambda h: 0xFF000000 | int(h.lstrip('#'), 16)
u16len = lambda s: len(s.encode('utf-16le')) // 2


def _para(a):
    p = {'text': a['text'], 'size': a.get('size', 7.0)}
    if a.get('farbe'):
        p['color'] = argb(a['farbe'])
    if a.get('ausrichtung'):
        p['align'] = AUSR[a['ausrichtung']]
    if a.get('einzug'):
        p['indent'] = a['einzug']
    if a.get('liste'):
        art, wert = LISTEN[a['liste']]
        p['list'] = (art, a.get('nummer', 1) if wert is None else wert)
    spans = []
    if a.get('bold'):
        spans.append((T.BOLD, 0, u16len(a['text'])))
    for key, code in (('fett', T.BOLD), ('kursiv', T.ITALIC), ('unterstrichen', T.UNDERLINE),
                      ('durchgestrichen', T.STRIKE)):
        for s_, e_ in a.get(key, []):
            spans.append((code, s_, e_))
    for s_, e_, c in a.get('markiert', []):
        spans.append((T.BACKGROUND, s_, e_, argb(c)))
    p['spans'] = spans
    return p


def build(spec, out):
    s = Sdocx(V / 'leer.sdocx')
    paras = [_para(a) for a in spec.get('absaetze', [])]
    if paras:
        b = s.body()
        first = paras[0]
        b.set_text(first['text'])                   # ersetzt "Eine leere Notiz"
        n = u16len(first['text'])
        if n:
            b.add_span(T.SIZE, 0, n, first.get('size', 7.0))
            if first.get('color'):
                b.add_span(T.COLOR, 0, n, first['color'])
            for typ, st, en, *v in first.get('spans', []):
                b.add_span(typ, st, en, *v)
        b.add_paragraphs(paras[1:])
        s.set_body(b)
    page = Page(s.get(s.page_name))
    pw, ph = u32(s.get(s.page_name), 0x16), u32(s.get(s.page_name), 0x1a)
    for f in spec.get('textfelder', []):
        size = f.get('size', 7.0)
        l, t, r, b_, w = layout.fit(f['text'], size, f['x'], f['y'], max_width=f.get('max_breite'))
        tb = TPL_BOX.copy(); tb.set_text(w); tb.set_font_size(size); tb.set_rect(l, t, r, b_)
        tb.set_page_size(pw, ph); tb.renew_identity()
        page.objects.append([2, bytes(tb.rec)])
    for bild in spec.get('bilder', []):
        data = Path(bild['datei']).read_bytes()
        im_ = Image.open(io.BytesIO(data))
        ext = 'jpg' if im_.format == 'JPEG' else 'png'
        if ext == 'png' and im_.format != 'PNG':
            buf = io.BytesIO(); im_.save(buf, 'PNG'); data = buf.getvalue()
        mid, name = s.add_media(data, ext)
        w = bild.get('breite', 600); h = w * im_.height / im_.width
        im = T(set_media_id(TPL_IMAGE, mid)); im.set_rect(bild['x'], bild['y'], bild['x'] + w, bild['y'] + h)
        im.set_page_size(pw, ph); im.renew_identity()
        page.objects.append([3, bytes(im.rec)])
        s.set(s.page_name, page.build())
        s.media_addref(name, 1)
    s.set(s.page_name, page.build())
    s.drop_render_cache()
    s.save(out)
    return out


if __name__ == '__main__':
    spec = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    print('geschrieben:', build(spec, sys.argv[2]))
