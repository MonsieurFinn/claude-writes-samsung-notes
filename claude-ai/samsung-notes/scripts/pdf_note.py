"""PDF -> Samsung-Notes-Notiz mit Textfeldern (Arbeitsblaetter, Tabellen, Ankreuzfelder ausfuellen).

Befehle:
  python3 scripts/pdf_note.py info   <datei.pdf|datei.sdocx>          Seiten + Tabellenzellen als JSON
  python3 scripts/pdf_note.py fill   <datei.pdf|datei.sdocx> <antworten.json> <ausgabe.sdocx>
  python3 scripts/pdf_note.py bild   <datei.pdf|datei.sdocx> <seite> <ausgabe.png> [dpi=150]
  python3 scripts/pdf_note.py luecken <datei.pdf|datei.sdocx> <seite> <ausgabe.png>   Schreiblinien nummeriert zeigen
  python3 scripts/pdf_note.py vorschau <ausgabe.sdocx> <seite> <vorschau.png>   Ergebnis ansehen (Kontrolle)

Eingabe .pdf   -> neue Notiz; jede (nicht leere) PDF-Seite wird wie in Samsung Notes eine eigene
                 einseitige PDF, alle untereinander auf einer langen Notizseite.
Eingabe .sdocx -> vorhandene Samsung-Notiz (mit importierter PDF) wird um Textfelder ergaenzt.

antworten.json:
  {"eintraege": [
     {"seite": 1, "zelle": [0, 3, 2], "text": "MUSS"},     # Seite (ab 1), [Tabelle, Zeile, Spalte] aus 'info'
     {"seite": 2, "rect": [505, 190, 515, 201], "text": "X"},  # Rechteck in PDF-Punkten der Seite
     {"seite": 1, "nach": "Eiserne Reserve", "text": "..."},  # Antwort rechts neben die Zeile, in der dieser
                                                    # Aufgabentext endet; bricht bis zum Rand um, weicht Text aus
     {"seite": 1, "neben": [480, 575], "text": "§ 15"},   # klein neben die Ueberschrift an diesem Punkt
     {"seite": 1, "luecke": 3, "text": "8"},        # gepunktete Linie(n) Nr. 3 aus 'info' / 'luecken'
     {..., "size": 7, "bold": true, "farbe": "#FF3636", "align": "links"}
  ]}
Schriftregel: Groesse 7, wenn der Text einzeilig in die Zelle passt. Sonst wird die Schrift bis 5 verkleinert;
passt es dann immer noch nicht, wird bei 7 umgebrochen. Das Feld darf ueber den Zellrahmen ragen, der Text nicht.
"""
import hashlib, io, json, re, struct, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from sdocx import Sdocx, Page, TextBox, u32
import layout
import pypdf
try:
    import pdfplumber
except ImportError:          # Ersatzweg: nur pypdf (ohne Tabellenerkennung)
    pdfplumber = None

ROOT = Path(__file__).resolve().parent.parent      # Skill-Ordner
TEMPLATE = ROOT / 'vorlagen' / 'pdf_notiz.sdocx'         # Notiz-Geruest mit PDF-Hintergrundliste
TPL_BOX = TextBox((ROOT / 'vorlagen' / 'textfeld.bin').read_bytes())
PAGE_W = 1848
MIN_PAGE_H = 5226
TEXT_X0 = 40.5                      # Textanfang rechts vom Feldrand (am Tablet gemessen)
HALF_PAD_X, HALF_PAD_Y = layout.PAD_X / 2, layout.PAD_Y / 2


# ------------------------------------------------------------------ Seitenkopf: PDF-Hintergruende
def _bg_list_pos(d):
    p = d.find(b'\xfc\xfc\xfc\xff', 0, u32(d, 0))
    return p + 8                                       # u32 Anzahl


# Beobachtetes Muster (Vorlagen mit 1 und 2 PDF-Seiten):
#   u32 Anzahl
#   1. Eintrag (22 B): u16 Medien-ID, u32 PDF-Seite, u32 links, u32 oben, u32 rechts, u32 unten
#   weitere   (24 B): u16 Medien-ID, u16 0, u32 PDF-Seite, u32 links, u32 oben, u32 rechts, u32 unten
#   bei >1 Eintrag: u32 Gesamthoehe
# Fuer mehr als 2 PDF-Seiten ist das Muster noch nicht am Geraet bestaetigt.
def read_backgrounds(d):
    """[(media_id, pdf_seite, l, t, r, b)] aus dem Seitenkopf."""
    c = _bg_list_pos(d)
    n, o, out = u32(d, c), c + 4, []
    for k in range(n):
        mid = struct.unpack_from('<H', d, o)[0]
        o += 2 if k == 0 else 4
        out.append((mid,) + struct.unpack_from('<5I', d, o)); o += 20
    return out


def write_backgrounds(d, bgs, page_h):
    d = bytearray(d)
    head = u32(d, 0)
    c = _bg_list_pos(d)
    new = struct.pack('<I', len(bgs))
    for k, (mid, pidx, l, t, r, b) in enumerate(bgs):
        new += struct.pack('<H', mid) + (b'' if k == 0 else b'\x00\x00') + struct.pack('<5I', pidx, l, t, r, b)
    if len(bgs) > 1:
        new += struct.pack('<I', bgs[-1][5])            # Gesamthoehe (nur bei mehreren Seiten)
    delta = len(new) - (head - c)
    d[c:head] = new
    struct.pack_into('<I', d, 0, head + delta)
    layer = head + delta
    struct.pack_into('<I', d, layer + 8, u32(d, layer + 8) + delta)   # absoluter Verweis der Ebene
    struct.pack_into('<I', d, 0x1a, page_h)
    return bytes(d)


def write_media_info(pdfs):
    """mediaInfo.dat nur mit den PDF-Seiten. pdfs: [(id, name, bytes)]"""
    out = bytearray(struct.pack('<IH', 0x157c, len(pdfs)))
    now = int(time.time() * 1e6)
    for mid, name, data in pdfs:
        nm = name.encode('utf-16le')
        body = (struct.pack('<IH', mid, len(name)) + nm + hashlib.sha256(data).hexdigest().encode()
                + struct.pack('<HQB', 1, now, 1))
        out += struct.pack('<I', len(body)) + body
    return bytes(out + b'EOFX')


# ------------------------------------------------------------------ Ersatzweg ohne pdfplumber
def _pypdf_size(pg):
    """(Breite, Hoehe) in PDF-Punkten wie pdfplumber: CropBox, bei 90/270 Grad Drehung vertauscht."""
    box = pg.cropbox
    w, h = float(box.width), float(box.height)
    return (h, w) if (pg.get('/Rotate') or 0) % 180 == 90 else (w, h)


def _pypdf_blank(pg):
    try:
        c = pg.get_contents()
        return c is None or not c.get_data().strip()
    except Exception:
        return False


# ------------------------------------------------------------------ Aufzaehlungen in Antworten
LIST_INDENT = 101.0      # px je Listenebene (Punkt + Einzug) bei Groesse 7, am Geraet gemessen


def _list_items(text):
    """Text mit Zeilen '- Punkt' / '  - Unterpunkt' -> [(Ebene, Text)]; sonst [] (normaler Text)."""
    rows = text.split('\n')
    if not all(r.lstrip().startswith(('- ', '• ')) for r in rows if r.strip()):
        return []
    out = []
    for r in rows:
        if r.strip():
            lv = min(1, (len(r) - len(r.lstrip(' '))) // 2)
            out.append((lv, r.lstrip()[2:].strip()))
    return out


# ------------------------------------------------------------------ Notiz oeffnen / anlegen
class PdfNote:
    """s: Sdocx; pages: [{'pdf': bytes, 'w': pt, 'h': pt, 'rect': (l, t, r, b) in Notiz-Pixeln}]"""

    def __init__(self, s, pages):
        self.s, self.pages = s, pages

    @classmethod
    def from_sdocx(cls, path):
        s = Sdocx(path)
        media = {}
        for i, b in s.entries:
            if i.filename.startswith('media/') and i.filename.endswith('.pdf'):
                media[int(i.filename[6:].split('@')[0])] = b
        pages = []
        for pfile in s.page_names:                      # Seitenmodus: mehrere .page-Dateien
            try:
                bgs = read_backgrounds(s.get(pfile))
            except Exception:
                continue
            for mid, pidx, l, t, r, b in bgs:
                if mid not in media or pidx > 10000 or not (r > l and b > t):
                    continue                            # Seite ohne PDF-Hintergrund
                if pdfplumber:
                    with pdfplumber.open(io.BytesIO(media[mid])) as pdf:
                        pg = pdf.pages[pidx]
                        w_, h_ = pg.width, pg.height
                else:
                    w_, h_ = _pypdf_size(pypdf.PdfReader(io.BytesIO(media[mid])).pages[pidx])
                pages.append({'pdf': media[mid], 'idx': pidx, 'w': w_, 'h': h_, 'rect': (l, t, r, b),
                              'file': pfile})
        if not pages:
            sys.exit('In dieser Notiz wurde keine importierte PDF gefunden.')
        return cls(s, pages)

    @classmethod
    def from_pdf(cls, path, skip_blank=True):
        reader = pypdf.PdfReader(str(path))
        singles = []
        if pdfplumber:
            with pdfplumber.open(path) as pdf:
                meta = [(not (pg.chars or pg.images or pg.rects or pg.lines or pg.curves),
                         float(pg.width), float(pg.height)) for pg in pdf.pages]
        else:
            # eigener Reader, damit das Pruefen der Inhalte die zu kopierenden Seiten nicht veraendert
            meta = [(_pypdf_blank(pg),) + _pypdf_size(pg) for pg in pypdf.PdfReader(str(path)).pages]
        for k, (blank, pw_, ph_) in enumerate(meta):
            if skip_blank and blank:
                continue
            w = pypdf.PdfWriter(); w.add_page(reader.pages[k])
            buf = io.BytesIO(); w.write(buf)
            singles.append((k + 1, buf.getvalue(), pw_, ph_))
        s = Sdocx(TEMPLATE)
        for i, _ in list(s.entries):
            if i.filename.startswith('media/') and i.filename.endswith('.pdf'):
                s.remove_entry(i.filename)
        base = int(time.time() * 1000)
        pdfs, bgs, pages, top = [], [], [], 0
        for mid, (orig, data, pw, ph) in enumerate(singles):
            name = f'{mid}@pdf_{base + mid}.pdf'
            pdfs.append((mid, name, data))
            hgt = round(PAGE_W * ph / pw)
            bgs.append((mid, 0, 0, top, PAGE_W, top + hgt))
            pages.append({'pdf': data, 'idx': 0, 'w': pw, 'h': ph, 'rect': (0, top, PAGE_W, top + hgt),
                          'original_seite': orig, 'file': s.page_name})
            top += hgt
        page_h = max(MIN_PAGE_H, top + 4)
        pname = s.page_name
        old_h = u32(s.get(pname), 0x1a)
        s.set(pname, write_backgrounds(s.get(pname), bgs, page_h))
        s.set('note.note', s.get('note.note').replace(struct.pack('<II', PAGE_W, old_h),
                                                       struct.pack('<II', PAGE_W, page_h)))
        s.fix_note_hash()
        s.set('media/mediaInfo.dat', write_media_info(pdfs))
        import zipfile
        for mid, name, data in pdfs:
            zi = zipfile.ZipInfo('media/' + name, time.localtime()[:6]); zi.compress_type = 0
            idx = next(k for k, (i, _) in enumerate(s.entries) if i.filename == 'note.note')
            s.entries.insert(idx, (zi, data))
        return cls(s, pages)

    # -------------------------------------------------------------- Infos fuer Claude
    def info(self):
        out = []
        for n, p in enumerate(self.pages, 1):
            if not pdfplumber:                             # Ersatzweg: nur Text, keine Tabellenzellen
                txt = pypdf.PdfReader(io.BytesIO(p['pdf'])).pages[p['idx']].extract_text() or ''
                out.append({'seite': n, 'groesse_pt': [p['w'], p['h']], 'eingescannt': not txt.strip(),
                            **self._info_luecken(n),
                            'text': txt[:3000], 'tabellen': [],
                            'hinweis': 'pdfplumber fehlt: keine Tabellenerkennung. Seite als Bild rendern, '
                                       'Zellen ausmessen und "rect" statt "zelle" verwenden.'})
                continue
            with pdfplumber.open(io.BytesIO(p['pdf'])) as pdf:
                pg = pdf.pages[p['idx']]
                tabs = []
                for t in sorted(pg.find_tables(), key=lambda t: -len(t.rows)):
                    tabs.append({'bbox': [round(v, 1) for v in t.bbox],
                                 'zellen': [[[round(v, 1) for v in c] if c else None for c in r.cells] for r in t.rows],
                                 'text': t.extract()})
                scan = not pg.chars or any((i['x1'] - i['x0']) * (i['bottom'] - i['top']) > 0.7 * pg.width * pg.height
                                           for i in pg.images)
                out.append({'seite': n, 'groesse_pt': [p['w'], p['h']], 'eingescannt': scan,
                            **self._info_luecken(n),
                            'text': (pg.extract_text() or '')[:3000], 'tabellen': tabs})
        return out

    # -------------------------------------------------------------- Schreiblinien und vorhandene Eintraege
    def luecken(self, seite):
        p = self.pages[seite - 1]
        if 'luecken' not in p:
            try:
                import luecken, os, tempfile
                from PIL import Image
                with tempfile.TemporaryDirectory() as tmp:
                    f = os.path.join(tmp, 's.png'); self.render(seite, f, luecken.DPI)
                    with Image.open(f) as im:
                        p['luecken'] = luecken.finde(im, luecken.DPI)
            except ImportError:                              # ohne numpy: keine Linienerkennung
                p['luecken'] = []
        return p['luecken']

    def vorhandene(self, seite):
        """Textfelder, die schon in der Notiz stehen: [(Text, Text-Rechteck in Notiz-Pixeln)]."""
        p = self.pages[seite - 1]
        if 'vorhandene' not in p:
            l0, t0, r0, b0 = p['rect']
            p['vorhandene'] = []
            for typ, rec in Page(self.s.get(p['file'])).objects:
                if typ != 2:
                    continue
                try:
                    f = _feld(TextBox(rec))
                except Exception:                            # unlesbar -> ganzes Feld als belegt behandeln
                    r = struct.unpack_from('<4d', rec, 0x48)
                    f = {'text': '(nicht lesbar)', 'textrect': r}
                r = f['textrect']
                if f['text'].strip() and t0 <= (r[1] + r[3]) / 2 <= b0:
                    p['vorhandene'].append((f['text'], r))
        return p['vorhandene']

    def _zone(self, seite, g):
        """Platz einer Luecke in Notiz-Pixeln: (x0, oben, x1, unten)."""
        px, ls = self._to_px(seite), g['linien']
        teile = [px((a, y, b, y)) for a, b, y in ls]
        n = len(teile)
        abst = (teile[-1][1] - teile[0][1]) / (n - 1) if n > 1 else 50
        return min(t[0] for t in teile), teile[0][1] - min(abst * 0.95, 62), max(t[2] for t in teile), teile[-1][1] + 8

    def _belegt(self, seite, z):
        """Texte vorhandener Felder, die das Rechteck z beruehren."""
        return [t for t, r in self.vorhandene(seite)
                if min(z[2], r[2]) - max(z[0], r[0]) > 4 and min(z[3], r[3]) - max(z[1], r[1]) > 10]

    def _info_luecken(self, seite):
        p = self.pages[seite - 1]
        l0, t0, r0, b0 = p['rect']
        sx, sy = (r0 - l0) / p['w'], (b0 - t0) / p['h']
        lue = []
        for n, g in enumerate(self.luecken(seite), 1):
            z = self._zone(seite, g)
            lue.append({'nr': n, 'art': 'im Satz' if g['im_satz'] else 'Schreiblinien', 'linien': len(g['linien']),
                        'zeichen_je_zeile_ca': int((z[2] - z[0]) / layout.text_width('n', 7.0)),
                        'rect': [round((z[0] - l0) / sx, 1), round((z[1] - t0) / sy, 1),
                                 round((z[2] - l0) / sx, 1), round((z[3] - t0) / sy, 1)],
                        'steht_schon': ' | '.join(self._belegt(seite, z)) or None})
        return {'schon_eingetragen': [{'text': t, 'rect': [round((r[0] - l0) / sx, 1), round((r[1] - t0) / sy, 1),
                                                           round((r[2] - l0) / sx, 1), round((r[3] - t0) / sy, 1)]}
                                      for t, r in self.vorhandene(seite)],
                'luecken': lue}

    def luecken_bild(self, seite, out, dpi=130):
        """Seite mit nummerierten Luecken: rot = leer, gruen = dort steht schon etwas."""
        from PIL import Image, ImageDraw, ImageFont
        self.preview(seite, out, dpi)
        im = Image.open(out).convert('RGB'); dr = ImageDraw.Draw(im)
        l0, t0, r0, _ = self.pages[seite - 1]['rect']; k = im.width / (r0 - l0)
        font = ImageFont.truetype(layout.FONTS[True], 20)
        for n, g in enumerate(self.luecken(seite), 1):
            z = self._zone(seite, g)
            f = (0, 140, 0) if self._belegt(seite, z) else (220, 0, 0)
            r = [(z[0] - l0) * k, (z[1] - t0) * k, (z[2] - l0) * k, (z[3] - t0) * k]
            dr.rectangle(r, outline=f, width=2)
            b = dr.textbbox((r[0] - 4, r[1] - 12), str(n), font=font)
            dr.rectangle([b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2], fill=f)
            dr.text((r[0] - 4, r[1] - 12), str(n), fill='white', font=font)
        im.save(out)
        return out

    def _gap_px(self, seite, g):
        """(x, breite) fuer Text auf freien Schreiblinien: mit Abstand zum Rahmen, nicht am Linienanfang klebend."""
        z = self._zone(seite, g)
        ein = min(22, 0.06 * (z[2] - z[0]))
        return z[0] + ein, z[2] - z[0] - 1.5 * ein

    def gap_size(self, seite, g, text, bold=False, grenze=5.5):
        """Groesste Schrift (hoechstens 'grenze'), in der der Text ohne neuen Umbruch auf die Linien passt;
        geht das nicht: groesste Schrift, in der er mit Umbruch passt. None = passt gar nicht."""
        z, (_, breite) = self._zone(seite, g), self._gap_px(seite, g)
        zl, n = _nbsp(text).split('\n'), len(g['linien'])
        for umbruch in (False, True):
            s = grenze
            while s >= (4.0 if umbruch else 4.5):
                ln = layout.wrap(_nbsp(text), s, breite, bold)
                if (umbruch or len(ln) == len(zl)) and max(layout.text_width(l_, s, bold) for l_ in ln) <= breite:
                    if len(ln) <= n or layout.LINE * layout.U * s * len(ln) <= z[3] - z[1]:
                        return s
                s -= 0.5
        return None

    def place_gap(self, page, seite, nr, text, size=None, bold=False, color=None):
        """Antwort auf Schreiblinien setzen. Luecke im Satz: mittig auf die Linie. Freie Linien: EIN Feld, jede
        Textzeile auf ihrer Schreiblinie (wenn genug Linien da sind), weisser Texthintergrund."""
        g = self.luecken(seite)[nr - 1]
        x0, oben, x1, unten = self._zone(seite, g)
        y1 = self._to_px(seite)((0, g['linien'][0][2], 0, 0))[1]
        warn = None
        if g['im_satz']:
            text = _nbsp(' '.join(text.split()))
            s = size or 7.0
            while not size and s > 4.0 and layout.text_width(text, s, bold) > x1 - x0 + 12:
                s -= 0.5
            w = layout.text_width(text, s, bold)
            if w > x1 - x0 + 12:
                warn = 'Antwort passt nicht in die Luecke - kuerzer formulieren'
            self._textfeld(page, seite, [text], s, x0 + (x1 - x0 - w) / 2,
                           y1 + 2 - 0.8 * layout.LINE * layout.U * s, bold, color)
            return s, warn
        x, breite = self._gap_px(seite, g)
        s = size or self.gap_size(seite, g, text, bold)
        if s is None:
            s, warn = 4.0, 'Antwort passt nicht auf die Schreiblinien - kuerzer formulieren'
        lines, n = layout.wrap(_nbsp(text), s, breite, bold), len(g['linien'])
        lh, zeile = layout.LINE * layout.U * s, None
        if len(lines) <= n and n > 1:                        # Zeilenabstand = Linienabstand
            abst = (self._to_px(seite)((0, g['linien'][-1][2], 0, 0))[1] - y1) / (n - 1)
            if abst >= lh:
                zeile = abst / (layout.LINE * layout.U); lh = abst
        top = y1 + 2 - 0.8 * lh                              # Grundlinie der Schrift auf der Schreiblinie
        if zeile is None and len(lines) > 1:
            top = max(oben, min(top, unten - lh * len(lines)))
        self._textfeld(page, seite, lines, s, x, top, bold, color, weiss=len(lines) > 1, zeile=zeile)
        return s, warn

    def place_neben(self, page, seite, wo, text, size=4.0, color=None):
        """Kleine Angabe (z.B. "§ 15") neben eine Ueberschrift: rechts daneben, wenn dort frei ist, sonst oben
        rechts ueber den Kasten. wo = [x, y] irgendwo auf der Ueberschrift (PDF-Punkte) oder ihr Wortlaut."""
        import luecken, numpy as np, os, tempfile
        from PIL import Image
        p = self.pages[seite - 1]
        if isinstance(wo, str):
            hit, _, _ = self._find(seite, wo)
            wo = [(hit[-1]['x0'] + hit[-1]['x1']) / 2, (hit[-1]['top'] + hit[-1]['bottom']) / 2]
        if 'bild' not in p:
            with tempfile.TemporaryDirectory() as tmp:
                f = os.path.join(tmp, 's.png'); self.render(seite, f, luecken.DPI)
                with Image.open(f) as im:
                    p['bild'] = np.asarray(im.convert('L')) < 140
            p['komp'] = luecken._komponenten(p['bild'])
        a, k = p['bild'], luecken.DPI / 72
        X, Y = wo[0] * k, wo[1] * k
        buchst = [c for c in p['komp'] if 12 <= c[3] - c[1] <= 60 and 2 <= c[2] - c[0] <= 90]
        nah = sorted((max(c[0] - X, X - c[2], 0) + 2 * max(c[1] - Y, Y - c[3], 0), c) for c in buchst)
        if not nah or nah[0][0] > 80:
            sys.exit(f'Seite {seite}: bei {wo} ist keine Ueberschrift ("neben" = Punkt auf der Ueberschrift).')
        kette = [nah[0][1]]
        while True:                                          # ganze Zeile einsammeln
            l, t, r, b = (min(c[0] for c in kette), min(c[1] for c in kette), max(c[2] for c in kette),
                          max(c[3] for c in kette))
            neu = [c for c in buchst if c not in kette and c[1] < b - 4 and c[3] > t + 4 and l - 26 <= c[2] and c[0] <= r + 26]
            if not neu:
                break
            kette += neu
        l0, t0, r0, b0 = p['rect']
        px = (r0 - l0) / a.shape[1]                          # Bild-Pixel -> Notiz-Pixel
        w, h = layout.text_width(text, size), layout.LINE * layout.U * size
        rahmen = sorted(((c[2] - c[0]) * (c[3] - c[1]), c) for c in p['komp']
                        if c[0] <= l and c[2] >= r and c[1] <= t and c[3] >= b and c[2] - c[0] > r - l + 8)
        kand = [(r * px + 14, (t + b) / 2 * px - h / 2, 0.01)]
        if rahmen:
            f = rahmen[0][1]
            kand += [(f[2] * px - w - 6, f[1] * px - h - 2, 0.25), (f[2] * px + 8, f[1] * px, 0.25)]
        belegt = [q for _, q in self.vorhandene(seite)] + self._placed.setdefault(seite, [])
        for x, y, grenze in kand:
            q = (l0 + x, t0 + y, l0 + x + w, t0 + y + h)
            f = a[int(y / px):int((y + h) / px) + 1, int((x - 4) / px):int((x + w + 4) / px) + 1]
            if x + w > r0 - l0 - 6 or not f.size or f.mean() > grenze:
                continue
            if any(q[0] < o[2] and o[0] < q[2] and q[1] < o[3] and o[1] < q[3] for o in belegt):
                continue
            self._textfeld(page, seite, [_nbsp(text)], size, q[0], q[1], False, color)
            self._placed[seite].append(q)
            return None
        return 'kein freier Platz neben der Ueberschrift - mit "rect" an eine freie Stelle setzen'

    def _textfeld(self, page, seite, lines, size, x, top, bold=False, color=None, weiss=False, zeile=None):
        """zeile: Zeilenhoehe als Schriftgroesse. Samsung richtet die Zeilenhoehe nach dem groessten Zeichen;
        darum bekommt jede Zeile am Ende ein unsichtbares Leerzeichen in dieser Groesse."""
        if zeile:
            lines = [z + '\xa0' for z in lines]
        wrapped = '\n'.join(lines)
        breit = max(layout.text_width(z, size, bold) for z in lines) + (0.3 * layout.U * zeile if zeile else 0)
        l, t = x - TEXT_X0, top - HALF_PAD_Y
        r = l + layout.PAD_X + breit + 6
        b = t + layout.PAD_Y + len(lines) * layout.LINE * layout.U * (zeile or size) + (6 if len(lines) > 1 else 0)
        tb = TPL_BOX.copy()
        tb.set_text(wrapped); tb.set_font_size(size)
        n = len(wrapped.encode('utf-16le')) // 2
        if zeile:                                            # Groessen lueckenlos nebeneinander, nicht ueberlappend
            pos, teile = 0, []
            for z in lines:
                m = len(z.encode('utf-16le')) // 2
                teile += [(pos, pos + m - 1, size), (pos + m - 1, min(n, pos + m + 1), zeile)]
                pos += m + 1
            _, c = tb._text_pos(); q = tb._text_pos()[0] + 8 + 2 * c
            o = q + 4
            for _ in range(u32(tb.rec, q)):
                ln, typ = struct.unpack_from('<HH', tb.rec, o)
                if typ == TextBox.SIZE:
                    struct.pack_into('<I', tb.rec, o + 10, teile[0][1])
                o += ln + 2
            for a, e, v in teile[1:]:
                if e > a:
                    tb.add_span(TextBox.SIZE, a, e, v)
        if bold:
            tb.add_span(TextBox.BOLD, 0, n)
        if weiss:
            tb.add_span(TextBox.BACKGROUND, 0, n, 0xFFFCFCFC)
        if color:
            tb.set_color(color)
        tb.set_rect(l, t, r, b)
        d = self.s.get(self.pages[seite - 1]['file'])
        tb.set_page_size(u32(d, 0x16), u32(d, 0x1a))
        tb.renew_identity()
        page.objects.append([2, bytes(tb.rec)])

    def _cell(self, seite, zelle):
        p = self.pages[seite - 1]
        if not pdfplumber:
            sys.exit('pdfplumber fehlt: "zelle" geht nicht, bitte "rect" in PDF-Punkten angeben '
                     '(oder: pip install pdfplumber).')
        with pdfplumber.open(io.BytesIO(p['pdf'])) as pdf:
            tabs = sorted(pdf.pages[p['idx']].find_tables(), key=lambda t: -len(t.rows))
            ti, ri, ci = zelle
            return tabs[ti].rows[ri].cells[ci]

    def render(self, seite, out, dpi=150):
        p = self.pages[seite - 1]
        if pdfplumber:
            with pdfplumber.open(io.BytesIO(p['pdf'])) as pdf:
                pdf.pages[p['idx']].to_image(resolution=dpi).original.save(out)
            return out
        try:
            import pypdfium2
            pdf = pypdfium2.PdfDocument(p['pdf'])
            pdf[p['idx']].render(scale=dpi / 72).to_pil().save(out)
            return out
        except ImportError:
            pass
        import subprocess, tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, 'seite.pdf'); Path(src).write_bytes(p['pdf'])
            subprocess.run(['pdftoppm', '-f', str(p['idx'] + 1), '-l', str(p['idx'] + 1), '-r', str(dpi),
                            '-png', '-singlefile', src, os.path.join(tmp, 'seite')], check=True)
            Path(out).write_bytes(Path(tmp, 'seite.png').read_bytes())
        return out

    # -------------------------------------------------------------- Textfeld setzen
    def place(self, page, seite, rect_pt, text, size=None, bold=False, color=None, align='mitte'):
        p = self.pages[seite - 1]
        l0, t0, r0, b0 = p['rect']
        sx, sy = (r0 - l0) / p['w'], (b0 - t0) / p['h']
        x0, top, x1, bot = (l0 + rect_pt[0] * sx, t0 + rect_pt[1] * sy, l0 + rect_pt[2] * sx, t0 + rect_pt[3] * sy)
        cell_w, cell_h = x1 - x0, bot - top
        inner = max(10.0, cell_w - 8)
        if size is None:                                   # Schriftregel
            size = 7.0
            while size > 5.0 and layout.text_width(text, size, bold) > inner:
                size -= 0.5
            if layout.text_width(text, size, bold) > inner:
                size = 7.0
        lines = layout.wrap(text, size, inner, bold)
        wrapped = '\n'.join(lines)
        l, t, r, b, _ = layout.fit(wrapped, size, 0, 0, bold=bold)
        bw, bh = r - l, b - t
        text_w, text_h = bw - layout.PAD_X, bh - layout.PAD_Y
        tx = x0 + 4 if align == 'links' else x0 + (cell_w - text_w) / 2
        ty = top + (cell_h - text_h) / 2
        left, top_ = tx - HALF_PAD_X, ty - HALF_PAD_Y
        tb = TPL_BOX.copy()
        tb.set_text(wrapped); tb.set_font_size(size)
        if bold:
            tb.add_span(TextBox.BOLD, 0, len(wrapped.encode('utf-16le')) // 2)
        if color:
            tb.set_color(color)
        tb.set_rect(left, top_, left + bw, top_ + bh)
        d = self.s.get(p['file'])
        tb.set_page_size(u32(d, 0x16), u32(d, 0x1a))
        tb.renew_identity()
        page.objects.append([2, bytes(tb.rec)])

    # -------------------------------------------------------------- Antwort neben die Aufgabe
    _Q = str.maketrans({c: '"' for c in '„“”«»'} | {c: "'" for c in '‚‘’'}
                       | {'–': '-', '—': '-', '−': '-'})

    def _norm(self, t):
        return ''.join(t.translate(self._Q).split()).lower()

    def _find(self, seite, snippet, nr=1):
        """Sucht 'snippet' (Leerzeichen/Anfuehrungszeichen egal) im PDF-Text der Seite.
        Liefert (gefundene Zeichen, alle Zeichen, alle Woerter) in PDF-Punkten."""
        if not pdfplumber:
            sys.exit('pdfplumber fehlt: "nach"/"markiere"/"unterstreiche" gehen nicht, bitte "rect" angeben.')
        p = self.pages[seite - 1]
        with pdfplumber.open(io.BytesIO(p['pdf'])) as pdf:
            pg = pdf.pages[p['idx']]
            chars = [c for c in pg.chars if c['text'].strip()]
            words = [(w['x0'], w['top'], w['x1'], w['bottom']) for w in pg.extract_words()]
        flat, idx = '', []
        for k, c in enumerate(chars):
            t = self._norm(c['text'])
            flat += t; idx += [k] * len(t)
        key, pos = self._norm(snippet), -1
        for _ in range(nr):
            pos = flat.find(key, pos + 1)
            if pos < 0:
                sys.exit(f'Text nicht gefunden auf Seite {seite}: {snippet!r} '
                         '(woertlich aus "info" kopieren, ggf. kuerzer).')
        hit = [chars[k] for k in sorted(set(idx[pos:pos + len(key)]))]
        return hit, chars, words

    def _anchor(self, seite, snippet, nr=1):
        """Zeile (in PDF-Punkten), in der 'snippet' endet: (x0, oben, x1, unten) + alle Woerter der Seite."""
        hit, chars, words = self._find(seite, snippet, nr)
        end = hit[-1]
        line = [c for c in chars if abs(c['top'] - end['top']) < 2.5]
        return (min(c['x0'] for c in line), min(c['top'] for c in line),
                max(c['x1'] for c in line), max(c['bottom'] for c in line)), words

    def _to_px(self, seite):
        p = self.pages[seite - 1]
        l0, t0, r0, b0 = p['rect']
        sx, sy = (r0 - l0) / p['w'], (b0 - t0) / p['h']
        return lambda r: (l0 + r[0] * sx, t0 + r[1] * sy, l0 + r[2] * sx, t0 + r[3] * sy)

    def _strokes(self, page, seite, recs):
        page.objects.extend([1, rec] for rec in recs)
        self._has_strokes = True

    def _page_size(self, seite):
        d = self.s.get(self.pages[seite - 1]['file'])
        return u32(d, 0x16), u32(d, 0x1a)

    # Markieren einer Aussage: Kreuz direkt auf ihren Buchstaben/ihre Nummer oder Kreis darum
    def mark(self, page, seite, snippet, art='kreuz', color=None, nr=1):
        import re, strokes
        hit, _, _ = self._find(seite, snippet, nr)
        txt = ''.join(c['text'] for c in hit)
        m = re.match(r'\s*(\(?[0-9A-Za-z]{1,3}[).:])', txt)       # "b)", "(3)", "2.", "IV:"
        n = len(m.group(1).replace(' ', '')) if m else len(re.match(r'\S+', txt.strip()).group(0))
        lab = hit[:n]
        l, t, r, b = self._to_px(seite)((min(c['x0'] for c in lab), min(c['top'] for c in lab),
                                          max(c['x1'] for c in lab), max(c['bottom'] for c in lab)))
        cx, cy, w, h = (l + r) / 2, (t + b) / 2, r - l, b - t
        ps = self._page_size(seite)
        if art == 'kreis':
            rad = max(w, h) / 2 + 5                       # wie am Geraet gezogen: knapp um den Buchstaben
            rx, ry = max(rad, w / 2 + 8), rad
            self._strokes(page, seite, strokes.ellipse(cx, cy, rx, ry, page_size=ps, color=color))
        else:
            self._strokes(page, seite, strokes.cross(cx, cy, max(w, h) * 0.92, ps, color))
        return ''.join(c['text'] for c in lab)

    def underline_text(self, page, seite, snippet, color=None, nr=1, marker=None):
        """Unterstreicht die Fundstelle bzw. hebt sie mit Textmarker hervor (marker = (RGB, Deckkraft));
        ueber mehrere Zeilen je Zeile ein Strich."""
        import strokes
        hit, _, _ = self._find(seite, snippet, nr)
        to_px, ps = self._to_px(seite), self._page_size(seite)
        lines = []
        for c in hit:
            if lines and abs(lines[-1][0]['top'] - c['top']) < 2.5:
                lines[-1].append(c)
            else:
                lines.append([c])
        for ln in lines:
            l, t, r, b = to_px((ln[0]['x0'], min(c['top'] for c in ln), ln[-1]['x1'], max(c['bottom'] for c in ln)))
            if marker:                                    # eckiger Markierer, Breite = 1.1 x Zeilenhoehe
                cy, h = (t + b) / 2, (b - t) * 1.1
                self._strokes(page, seite, strokes.highlight(l, cy - h / 2, r, cy + h / 2, marker[0], marker[1], ps))
            else:
                self._strokes(page, seite, strokes.underline(l, r, b + 2, ps, color))

    def place_after(self, page, seite, snippet, text, bold=False, color=None, nr=1, wo=None):
        """Antwort zur Zeile setzen, in der 'snippet' endet - dorthin, wo es uebersichtlicher ist:
          rechts daneben, wenn sie dort in Groesse 7 einzeilig frei passt; sonst darunter (eingerueckt),
          wenn dort in Groesse 7 frei ist; sonst rechts mehrzeilig, wenn das in 7 frei passt.
          Passt beides in 7 nicht: Schrift bis 5 verkleinern (erst bevorzugte Stelle, dann die andere).
        wo='rechts' / 'unter' erzwingt die Stelle. Liefert (Groesse, Stelle, Warnung oder None)."""
        p = self.pages[seite - 1]
        l0, t0, r0, b0 = p['rect']
        sx, sy = (r0 - l0) / p['w'], (b0 - t0) / p['h']
        (lx0, ltop, lx1, lbot), words = self._anchor(seite, snippet, nr)
        px = lambda r: (l0 + r[0] * sx, t0 + r[1] * sy, l0 + r[2] * sx, t0 + r[3] * sy)
        line = px((lx0, ltop, lx1, lbot))
        obst = [px(w) for w in words if not (abs(w[1] - ltop) < 2.5 and w[2] <= lx1 + 0.5)]
        obst += self._placed.setdefault(seite, [])
        obst += [r for _, r in self.vorhandene(seite)]       # schon eingetragene Antworten
        right = r0 - HALF_PAD_X - 12                     # Text UND Feld bleiben auf der Seite
        hits = lambda r: any(r[0] < o[2] and o[0] < r[2] and r[1] < o[3] and o[1] < r[3] for o in obst)

        items = _list_items(text)                                          # Aufzaehlung? [(Ebene, Text)]

        def attempt(stelle, size):
            lh = layout.LINE * layout.U * size
            if stelle == 'rechts':                                         # erste Zeile mittig zur Aufgabenzeile
                x, top = line[2] + 22, (line[1] + line[3]) / 2 - lh / 2
            else:                                                          # darunter, buendig mit dem Aufgabentext
                x, top = line[0], line[3] + 14
            if items:                                                      # Listenpunkte werden nicht umbrochen
                lines = [t_ for _, t_ in items]
                w = max(layout.text_width(t_, size, bold) + (lv + 1) * LIST_INDENT * size / 7
                        for lv, t_ in items)
                r = (x, top, x + w, top + lh * len(lines))
                return lines, r, x + w <= right and not hits((r[0] + 2, r[1] + 2, r[2] - 2, r[3] - 2))
            lines = layout.wrap(text, size, right - x, bold)
            w = max(layout.text_width(l_, size, bold) for l_ in lines)
            r = (x, top, x + w, top + lh * len(lines))
            return lines, r, not hits((r[0] + 2, r[1] + 2, r[2] - 2, r[3] - 2))

        rechts_moeglich = right - (line[2] + 22) > 220
        if wo in ('rechts', 'unter'):
            order = [wo]
        else:
            r7 = attempt('rechts', 7.0) if rechts_moeglich else None
            u7 = attempt('unter', 7.0)
            if u7[2] and (items or not (r7 and r7[2] and len(r7[0]) == 1)):          # darunter frei -> uebersichtlicher
                order = ['unter', 'rechts']
            else:                                                          # einzeilig daneben / unten kein Platz
                order = ['rechts', 'unter']
            if not rechts_moeglich:
                order = ['unter']
        result = None
        for stelle in order:
            size = 7.0
            while size >= 5.0:
                lines, r, ok = attempt(stelle, size)
                if ok:
                    result = (lines, r, size, stelle, None); break
                size -= 0.5
            if result:
                break
        if not result:
            lines, r, _ = attempt(order[0], 7.0)
            result = (lines, r, 7.0, order[0],
                      f'Antwort zu {snippet!r} ueberdeckt Text - kuerzer formulieren, "wo" aendern oder "rect" nutzen')
        lines, r, size, stelle, warn = result
        wrapped = '\n'.join(lines)
        left, top = r[0] - HALF_PAD_X, r[1] - HALF_PAD_Y
        bl, bt, br, bb, _ = layout.fit(wrapped, size, left, top, bold=bold)
        if items:
            # Listenzeilen sind etwas hoeher als Fliesstext (sonst blaue Ueberlauf-Ecke am Geraet, 427 px fuer
            # 8 Zeilen war zu knapp; von Hand gezogen passten 431 px) -> 1,5 % Zuschlag + kleiner Rand
            br = bl + layout.PAD_X + 10 + (r[2] - r[0])
            bb = bt + layout.PAD_Y + len(items) * layout.LINE * layout.U * size * 1.015 + 4
        tb = TPL_BOX.copy()
        tb.set_text(wrapped); tb.set_font_size(size)
        for k, (lv, _) in enumerate(items):          # Punkt-Liste wie in Samsung Notes von Hand angelegt
            if lv:
                tb.add_para_span(TextBox.P_INDENT, k, lv, 1)
            if k:
                tb.add_para_span(TextBox.P_ALIGN, k, TextBox.LEFT)
            tb.add_para_span(TextBox.P_LIST, k, TextBox.BULLET, 0)
            if k:
                tb.add_para_span(TextBox.P_DEFAULT, k, 0)
        if bold:
            tb.add_span(TextBox.BOLD, 0, len(wrapped.encode('utf-16le')) // 2)
        if color:
            tb.set_color(color)
        tb.set_rect(bl, bt, br, bb)
        d = self.s.get(p['file'])
        tb.set_page_size(u32(d, 0x16), u32(d, 0x1a))
        tb.renew_identity()
        page.objects.append([2, bytes(tb.rec)])
        self._placed[seite].append((r[0] - 6, r[1] - 4, r[2] + 6, r[3] + 4))
        return size, stelle, warn

    # -------------------------------------------------------------- Vorschau des Ergebnisses
    def preview(self, seite, out, dpi=110):
        """PDF-Seite + Textfelder + Striche der Notiz als Bild (so wie es ungefaehr in Samsung Notes aussieht)."""
        from PIL import Image, ImageDraw, ImageFont
        tmp = out + '.tmp.png'
        self.render(seite, tmp, dpi)
        im = Image.open(tmp).convert('RGB'); Path(tmp).unlink()
        p = self.pages[seite - 1]
        l0, t0, r0, b0 = p['rect']
        k = im.width / (r0 - l0)                                  # Notiz-Pixel -> Bild-Pixel
        dr = ImageDraw.Draw(im)
        over = Image.new('RGBA', im.size, (0, 0, 0, 0)); hl = ImageDraw.Draw(over)
        for typ, rec in Page(self.s.get(p['file'])).objects:
            if typ == 2:
                tb = TextBox(rec)
                l, t, r, b = tb.rect
                try:
                    feld = _feld(tb)
                except Exception:                             # nicht lesbar: wenigstens den Rahmen zeigen
                    feld = {'zeilen': ['???'], 'size': 7.0, 'zeile': 7.0, 'weiss': False}
                if b < t0 or t > b0:
                    continue
                lines, size = feld['zeilen'], feld['size']
                font = ImageFont.truetype(layout.FONTS[False], max(6, int(size * layout.U * k * layout.WIDTH_FACTOR)))
                X, Y = (l - l0 + TEXT_X0) * k, (t - t0 + HALF_PAD_Y) * k
                dr.rectangle([(l - l0) * k, (t - t0) * k, (r - l0) * k, (b - t0) * k], outline=(120, 170, 255))
                lists, indents = _para_info(tb)
                for n, ln in enumerate(lines):
                    yy = Y + ((n + 0.8) * feld['zeile'] - 0.8 * size) * layout.LINE * layout.U * k
                    if feld['weiss']:
                        dr.rectangle([X, yy, X + layout.text_width(ln, size) * k, yy + layout.LINE * layout.U * size * k],
                                     fill=(252, 252, 252))
                    if n in lists:                                    # Punkt-Liste: Einzug + Punkt
                        xx = X + indents.get(n, 0) * LIST_INDENT * size / 7 * k
                        dr.text((xx, yy), '•', fill=(0, 0, 200), font=font)
                        dr.text((xx + LIST_INDENT * size / 7 * k, yy), ln, fill=(0, 0, 200), font=font)
                    else:
                        dr.text((X, yy), ln, fill=(0, 0, 200), font=font)
            elif typ == 1 and len(rec) > 0xb1:
                pts = _stroke_points(rec)
                if not pts:                                           # fremdes Strichformat: nur Rahmen
                    l, t, r, b = struct.unpack_from('<4d', rec, 0x48)
                    if b < t0 or t > b0:
                        continue
                    dr.rectangle([(l - l0) * k, (t - t0) * k, (r - l0) * k, (b - t0) * k], outline=(150, 150, 150))
                    continue
                if all(y < t0 or y > b0 for _, y in pts):
                    continue
                xy = [((x - l0) * k, (y - t0) * k) for x, y in pts]
                mk = _marker_info(rec)
                if mk:                                                # Textmarker: Farbe, Deckkraft, Breite
                    argb, w = mk
                    import strokes                                # eckige Enden ragen MARKER_CAP x Breite hinaus
                    cap = strokes.MARKER_CAP * w * k
                    xs, ys = [x for x, _ in xy], [y for _, y in xy]
                    hl.rectangle([min(xs) - cap, min(ys) - w * k / 2, max(xs) + cap, max(ys) + w * k / 2],
                                 fill=((argb >> 16) & 255, (argb >> 8) & 255, argb & 255, argb >> 24))
                else:
                    farbe = (20, 71, 255) if u32(rec, 0x9b) & 4 else (0, 0, 0)
                    dr.line(xy, fill=farbe, width=2)
        im = Image.alpha_composite(im.convert('RGBA'), over).convert('RGB')
        im.save(out)
        return out

    # -------------------------------------------------------------- Kreuz aus echten Stiftstrichen
    # Groessenregel: kleines Kaestchen (< 60 px) -> Kreuz 90 % der Kaestchengroesse (bleibt im Kaestchen);
    # groessere Zelle -> 55 % der kleineren Zellseite, hoechstens 90 px. Mittig, 90-Grad-Winkel.
    def cross_side(self, cell_w, cell_h):
        m = min(cell_w, cell_h)
        return m * 0.9 if m < 60 else min(90.0, m * 0.55)

    def place_cross(self, page, seite, rect_pt, side_px=None, color=None):
        import strokes
        p = self.pages[seite - 1]
        l0, t0, r0, b0 = p['rect']
        sx, sy = (r0 - l0) / p['w'], (b0 - t0) / p['h']
        cx = l0 + (rect_pt[0] + rect_pt[2]) / 2 * sx
        cy = t0 + (rect_pt[1] + rect_pt[3]) / 2 * sy
        side = side_px or self.cross_side((rect_pt[2] - rect_pt[0]) * sx, (rect_pt[3] - rect_pt[1]) * sy)
        d = self.s.get(p['file'])
        for rec in strokes.cross(cx, cy, side, (u32(d, 0x16), u32(d, 0x1a)), color):
            page.objects.append([1, rec])
        self._has_strokes = True

    def fill(self, answers, out):
        self._placed, gefuellt = {}, set()
        es = answers['eintraege']
        if any(e.get('kreuz') or 'markiere' in e or 'unterstreiche' in e or 'hervorheben' in e for e in es):
            import strokes                                  # Stiftliste vorbereiten (IDs fuer die Striche)
            need = [strokes.INK] + ([strokes.MARKER] if any('hervorheben' in e for e in es) else [])
            strokes.ensure_pens(self.s, need)
        # Freie Schreiblinien einer Seite: ueberall dieselbe Schriftgroesse (die laengste Antwort bestimmt sie)
        einheit = {}
        for e in es:
            seite = e.get('seite', 1)
            if 'luecke' not in e or e.get('size') or not 1 <= seite <= len(self.pages):
                continue
            alle = self.luecken(seite)
            if not 1 <= e['luecke'] <= len(alle):
                sys.exit(f'Seite {seite}: Luecke {e["luecke"]} gibt es nicht (1 bis {len(alle)}, siehe "info").')
            g = alle[e['luecke'] - 1]
            if g['im_satz'] or self._belegt(seite, self._zone(seite, g)):
                continue
            s = self.gap_size(seite, g, e['text'].replace('−', '-'), e.get('bold', False))
            if s and (seite not in einheit or s < einheit[seite][0]):
                einheit[seite] = (s, e['luecke'])
        for seite, (s, nr) in einheit.items():
            print(f'  Seite {seite}: Schreiblinien einheitlich in Groesse {s}'
                  + (f' (Luecke {nr} ist am laengsten; kuerzer formulieren -> ueberall groesser)' if s < 5 else ''))
        objs = {}                                           # .page-Datei -> Page
        for e in answers['eintraege']:
            seite = e.get('seite', 1)
            if 'text' in e:                                 # Zeichen, die Samsungs Schrift evtl. nicht hat
                e['text'] = e['text'].replace('−', '-')
            if not 1 <= seite <= len(self.pages):
                sys.exit(f'Seite {seite} gibt es nicht (Notiz hat {len(self.pages)} PDF-Seiten).')
            f = self.pages[seite - 1]['file']
            page = objs.setdefault(f, Page(self.s.get(f)))
            color = _farbe(e.get('farbe'))
            if 'markiere' in e:
                lab = self.mark(page, seite, e['markiere'], e.get('art', 'kreuz'), color, e.get('nr', 1))
                print(f'  Seite {seite}: {e.get("art", "kreuz")} auf {lab!r}')
                continue
            if 'hervorheben' in e:
                self.underline_text(page, seite, e['hervorheben'], color, e.get('nr', 1), marker=_markerfarbe(e))
                continue
            if 'unterstreiche' in e:
                self.underline_text(page, seite, e['unterstreiche'], color, e.get('nr', 1))
                continue
            if 'neben' in e:
                warn = self.place_neben(page, seite, e['neben'], e['text'], e.get('size', 4.0), color)
                print(f'  Seite {seite}: {e["text"]!r} neben Ueberschrift' + (f'  WARNUNG: {warn}' if warn else ''))
                continue
            if 'luecke' in e:
                g = self.luecken(seite)[e['luecke'] - 1]
                alt = self._belegt(seite, self._zone(seite, g))
                if alt:
                    print(f'  Seite {seite}: Luecke {e["luecke"]} UEBERSPRUNGEN, dort steht schon {" | ".join(alt)[:60]!r}')
                    continue
                size, warn = self.place_gap(page, seite, e['luecke'], e['text'],
                                            e.get('size') or (None if g['im_satz'] else einheit.get(seite, (None,))[0]),
                                            e.get('bold', False), color)
                gefuellt.add((seite, e['luecke']))
                print(f'  Seite {seite}: Luecke {e["luecke"]}, Groesse {size}' + (f'  WARNUNG: {warn}' if warn else ''))
                continue
            if 'nach' in e:
                size, stelle, warn = self.place_after(page, seite, e['nach'], e['text'], e.get('bold', False),
                                                      color, e.get('nr', 1), e.get('wo'))
                print(f'  Seite {seite}: nach {e["nach"][:40]!r} -> {stelle}, Groesse {size}'
                      + (f'  WARNUNG: {warn}' if warn else ''))
                continue
            if 'vor' in e:                                  # Kreuz links vor die Zeile (Aussagen ohne Kaestchen)
                (lx0, ltop, _, lbot), _ = self._anchor(seite, e['vor'], e.get('nr', 1))
                h = lbot - ltop
                rect = [lx0 - 6 - h, ltop, lx0 - 6, lbot]
            else:
                rect = self._cell(seite, e['zelle']) if 'zelle' in e else e['rect']
            if e.get('kreuz'):
                self.place_cross(page, seite, rect, e.get('kreuz_groesse'), color)
                continue
            z = self._to_px(seite)(rect)
            alt = self._belegt(seite, z)
            if alt:
                print(f'  Seite {seite}: {e["text"][:30]!r} UEBERSPRUNGEN, dort steht schon {" | ".join(alt)[:60]!r}')
                continue
            self.place(page, seite, rect, e['text'], e.get('size'), e.get('bold', False), color,
                       e.get('align', 'mitte'))
        for seite in range(1, len(self.pages) + 1):
            offen = [n for n, g in enumerate(self.luecken(seite), 1)
                     if (seite, n) not in gefuellt and not self._belegt(seite, self._zone(seite, g))]
            if offen:
                print(f'  Seite {seite}: NOCH LEER sind die Luecken {offen}')
        for f, page in objs.items():
            self.s.set(f, page.build())

        for f in objs:
            self.s.drop_render_cache(f)
        self.s.save(out)
        return out


def _feld(tb):
    """Text, Schriftgroesse, Zeilen (mit Umbruch), sichtbares Text-Rechteck und weisser Hintergrund eines Textfelds."""
    p, n = tb._text_pos()
    txt, sp, weiss, q = tb.text, [], False, p + 8 + 2 * n
    o = q + 4
    for _ in range(u32(tb.rec, q)):
        ln, typ = struct.unpack_from('<HH', tb.rec, o)
        if typ == TextBox.SIZE:
            sp.append(struct.unpack_from('<II', tb.rec, o + 6) + struct.unpack_from('<f', tb.rec, o + 18))
        elif typ == TextBox.BACKGROUND:
            weiss = True
        o += ln + 2
    l, t, r, b = tb.rect
    size = max(sp, key=lambda v: v[1] - v[0])[2] if sp else 7.0       # Groesse des meisten Texts
    zeilen = layout.wrap(txt.replace('\xa0', ' '), size, max(10, r - l - layout.PAD_X) + 6)
    w = max(layout.text_width(z, size) for z in zeilen)
    x, y = l + TEXT_X0, t + HALF_PAD_Y
    hoch = max(v[2] for v in sp) if len(sp) > 1 and len(zeilen) == txt.count('\n') + 1 else size
    return {'text': txt, 'size': size, 'zeilen': zeilen, 'weiss': weiss,
            'zeile': hoch, 'textrect': (x, y, x + w, y + len(zeilen) * layout.LINE * layout.U * hoch)}


def _nbsp(text):
    return re.sub(r'(§§?) (?=\d)', '\\1\xa0', text)           # "§ 58" nicht auseinanderreissen


def _para_info(tb):
    """({Absatz mit Liste}, {Absatz: Einzug}) aus den Absatz-Formaten eines Textfelds (fuer die Vorschau)."""
    lists, indents = set(), {}
    try:
        q = tb._para_list(); o = q + 4
        for _ in range(u32(tb.rec, q)):
            ln, typ = struct.unpack_from('<HH', tb.rec, o)
            para, a = u32(tb.rec, o + 6), u32(tb.rec, o + 14)
            if typ == TextBox.P_LIST:
                lists.add(para)
            elif typ == TextBox.P_INDENT:
                indents[para] = a
            o += ln + 2
    except Exception:
        pass
    return lists, indents


def _stroke_points(rec):
    """Punkte eines mit strokes.py erzeugten Strichs (freier Strich 0x89 / Formstrich 0x99); [] sonst."""
    try:
        hs = u32(rec, 4)
        if hs not in (0x89, 0x99):
            return []
        n = struct.unpack_from('<H', rec, hs + 22)[0]
        x, y = struct.unpack_from('<dd', rec, hs + 24)
        pts, o = [(x, y)], hs + 40
        for _ in range(n - 1):
            dx, dy = struct.unpack_from('<HH', rec, o); o += 4
            dx = -(dx & 0x7fff) if dx & 0x8000 else dx
            dy = -(dy & 0x7fff) if dy & 0x8000 else dy
            x, y = x + dx / 32, y + dy / 32
            pts.append((x, y))
        return pts
    except struct.error:
        return []


def _marker_info(rec):
    """(ARGB, Breite) eines Textmarker-Strichs (Datenblock beginnt mit 02 65), sonst None."""
    try:
        import strokes
        hs = u32(rec, 4)
        if hs != 0x99 or rec[hs + 15] != 0x65:
            return None
        o = strokes._tail_pos(rec)
        return u32(rec, o + 6), struct.unpack_from('<f', rec, o + 10)[0]
    except (struct.error, IndexError):
        return None


def _markerfarbe(e):
    """(RGB, Deckkraft) fuer den Textmarker: "markerfarbe" (Name oder #RRGGBB, Standard orange), "deckkraft" in %."""
    import strokes
    c = e.get('markerfarbe', 'orange')
    rgb = strokes.MARKER_FARBEN[c] if c in strokes.MARKER_FARBEN else int(c.lstrip('#'), 16)
    return rgb, e.get('deckkraft', 50) / 100


def _farbe(v):
    """'#RRGGBB' oder 'blau'/'schwarz' -> 0xAARRGGBB (None = Standard)."""
    if not v:
        return None
    v = {'blau': '#1447FF', 'schwarz': '#000000'}.get(str(v).lower(), v)
    return 0xFF000000 | int(v.lstrip('#'), 16)


def open_note(path):
    return PdfNote.from_sdocx(path) if str(path).lower().endswith('.sdocx') else PdfNote.from_pdf(path)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    cmd, src = sys.argv[1], sys.argv[2]
    note = open_note(src)
    if cmd == 'info':
        print(json.dumps(note.info(), ensure_ascii=False, indent=1))
    elif cmd == 'bild':                                   # Seite als PNG rendern (zum Ansehen/Ausmessen)
        seite, out = int(sys.argv[3]), sys.argv[4]
        dpi = int(sys.argv[5]) if len(sys.argv) > 5 else 150
        print('gerendert:', note.render(seite, out, dpi), f'(PDF-Punkte = Pixel * 72 / {dpi})')
    elif cmd == 'luecken':                                # Schreiblinien nummeriert zeigen
        print('Luecken-Bild:', note.luecken_bild(int(sys.argv[3]), sys.argv[4]), '(rot = leer, gruen = schon ausgefuellt)')
    elif cmd == 'vorschau':
        print('Vorschau:', note.preview(int(sys.argv[3]), sys.argv[4]))
    elif cmd == 'fill':
        ans = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
        print('geschrieben:', note.fill(ans, sys.argv[4]))
