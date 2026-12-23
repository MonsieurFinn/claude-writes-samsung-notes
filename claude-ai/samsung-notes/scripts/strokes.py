"""Echte (radierbare) Stiftstriche fuer Samsung Notes.

Vorlage: vorlagen/stift.sdocx (Standardstift, Groesse 15, Farbe #000000), Strich-Objekt Nr. 3.

Aufbau eines Strichs (Seitenobjekt Typ 1, Kopfgroesse 0x89):
  0x48  4 Doubles: Begrenzung links/oben/rechts/unten (= Ausdehnung der Punkte)
  0x8d  u32 Blockgroesse, 0x93 u32 innere Groesse
  0x9f  u16 n (Punkte)
        f64 x0, f64 y0                       Startpunkt
        (n-1) x (i16 dx, i16 dy)             Schritte in 1/32 Pixel, Vorzeichen im obersten Bit
        f32 Druck0  + (n-1) i16 Schritte
        u32 Zeit0   + (n-1) u16 Schritte (ms)
        f32 Neigung0 + (n-1) i16, f32 Ausrichtung0 + (n-1) i16
        Stift-Daten (aus der Vorlage), 32 Byte Pruefsumme
Die Notiz braucht ausserdem die Stiftliste aus der Vorlage (note.note, Block hinter dem Fliesstext).
"""
import hashlib, math, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from sdocx import Sdocx, Page, TextBox, u32

ROOT = Path(__file__).resolve().parent.parent      # Skill-Ordner
_tpl_note = Sdocx(ROOT / 'vorlagen' / 'stift.sdocx')
TPL = Page(_tpl_note.get(_tpl_note.page_name)).objects[3][1]
_N = struct.unpack_from('<H', TPL, 0x9f)[0]
_P = 0xb1 + 4 * (_N - 1)                  # Druck-Abschnitt
P0 = struct.unpack_from('<f', TPL, _P)[0]
_T = _P + 4 + 2 * (_N - 1)
T0 = u32(TPL, _T)
_TILT = _T + 4 + 2 * (_N - 1)
TILT0 = struct.unpack_from('<f', TPL, _TILT)[0]
_OR = _TILT + 4 + 2 * (_N - 1)
OR0 = struct.unpack_from('<f', TPL, _OR)[0]
_END = _OR + 4 + 2 * (_N - 1)
PEN_TAIL = TPL[_END:-32]                   # Stift-Einstellungen (Groesse, Farbe ...)
HEAD = TPL[:0x9f]

PRESSURE = 0.6                             # gleichmaessiger Druck
STEP_PX = 3.0                              # Punktabstand wie bei echten Strichen


def _sm(v):
    """int -> 16-Bit Vorzeichen-Betrag."""
    v = int(round(v))
    if abs(v) > 0x7fff:
        raise ValueError('Schritt zu gross')
    return (0x8000 | -v) if v < 0 else v


def line_points(x0, y0, x1, y1, step=STEP_PX):
    n = max(2, int(math.hypot(x1 - x0, y1 - y0) / step) + 1)
    return [(x0 + (x1 - x0) * k / (n - 1), y0 + (y1 - y0) * k / (n - 1)) for k in range(n)]


BLAU = 0xFF1447FF                          # Blau aus einer am Geraet gezeichneten Referenz (hebt sich von schwarzem Druck ab)
_COLOR_FLAG = 0x04                         # Bit in u32 @0x9b: Stift-Daten enthalten eine Farbe


def make_stroke(points, page_size=None, color=None):
    """color: None/0xFF000000 = Standardstift schwarz (wie Vorlage), sonst 0xAARRGGBB.
    Farbe steht (wie von Samsung beim Umfaerben geschrieben) als u32 hinter den ersten 6 Bytes der
    Stift-Daten; dazu Flag 0x04 in u32 @0x9b und +4 in den Groessen @0x00 und @0x8d (nicht @0x93).
    Die Stift-ID (2. u16 der Stift-Daten) kommt aus PEN_IDS (Stiftliste der Notiz, siehe ensure_pens)."""
    n = len(points)
    q = [(round(x * 32), round(y * 32)) for x, y in points]          # Raster 1/32 px
    x0, y0 = q[0][0] / 32, q[0][1] / 32
    body = struct.pack('<Hdd', n, x0, y0)
    for (ax, ay), (bx, by) in zip(q, q[1:]):
        body += struct.pack('<HH', _sm(bx - ax), _sm(by - ay))
    body += struct.pack('<f', PRESSURE) + b'\x00\x00' * (n - 1)
    body += struct.pack('<I', T0) + struct.pack('<H', 2) * (n - 1)
    body += struct.pack('<f', TILT0) + b'\x00\x00' * (n - 1)
    body += struct.pack('<f', OR0) + b'\x00\x00' * (n - 1)
    tail = PEN_TAIL[:2] + struct.pack('<H', PEN_IDS[INK]) + PEN_TAIL[4:]
    rec = bytearray(HEAD + body + tail + b'\x00' * 32)
    delta = len(rec) - len(TPL)
    struct.pack_into('<I', rec, 0, u32(TPL, 0) + delta)
    struct.pack_into('<I', rec, 0x8d, u32(TPL, 0x8d) + delta)
    struct.pack_into('<I', rec, 0x93, u32(TPL, 0x93) + delta)
    xs = [x / 32 for x, _ in q]; ys = [y / 32 for _, y in q]
    struct.pack_into('<4d', rec, 0x48, min(xs), min(ys), max(xs), max(ys))
    if color and color != 0xFF000000:
        pos = len(rec) - 32 - len(tail) + 6
        rec[pos:pos] = struct.pack('<I', color)
        struct.pack_into('<I', rec, 0, u32(rec, 0) + 4)
        struct.pack_into('<I', rec, 0x8d, u32(rec, 0x8d) + 4)
        struct.pack_into('<I', rec, 0x9b, u32(rec, 0x9b) | _COLOR_FLAG)
    tb = TextBox(bytes(rec))
    if page_size:
        tb.set_page_size(*page_size)
    tb.renew_identity()                    # neue ID, Zeitstempel, Pruefsumme
    return bytes(tb.rec)


def cross(cx, cy, side, page_size=None, color=None):
    """Kreuz mit exakt 90 Grad: die beiden Diagonalen eines Quadrats der Seitenlaenge 'side'."""
    h = side / 2
    return [make_stroke(line_points(cx - h, cy - h, cx + h, cy + h), page_size, color),
            make_stroke(line_points(cx + h, cy - h, cx - h, cy + h), page_size, color)]


def install_pen_table(s):
    """Uebertraegt die Stiftliste der Vorlage in die Notiz (noetig, damit Striche gueltig sind)."""
    # Aufbau ab u32[0]: 16 B Kopf | Stiftliste + aktuelle Stifteinstellungen | 02 00 00 00 02 00 00 00 | 32 B Hash
    src = _tpl_note.get('note.note')
    so = u32(src, 0)
    pen_block = src[so + 16:len(src) - 40]
    note = bytearray(s.get('note.note'))
    o = u32(note, 0)
    cur = note[o + 16:len(note) - 40]
    if cur == pen_block:
        return
    if cur != b'\x00\x00\x00\x00':
        raise ValueError('Notiz hat schon eine eigene Stiftliste - noch nicht unterstuetzt')
    if note[len(note) - 40:len(note) - 32] != b'\x02\x00\x00\x00\x02\x00\x00\x00':
        raise ValueError('Unerwartetes Notiz-Ende')
    note[o + 16:len(note) - 40] = pen_block
    note[0x0b] |= src[0x0b] & 0x84            # Kennzeichen "Stiftdaten vorhanden" (0x0a -> 0x8e)
    s.set('note.note', bytes(note))
    s.fix_note_hash()


# ---------------------------------------------------------------- weitere Handschrift-Formen
# Alle Formen benutzen denselben Stift und make_stroke(). Gerade Stuecke werden alle STEP_PX Pixel
# abgetastet (Ecken bleiben als eigener Punkt erhalten); Kurven so, dass die Sehne hoechstens
# STEP_PX lang ist, mindestens aber CURVE_MIN_PTS Punkte pro voller Runde (glatt auch bei kleinen Kreisen).
# Jeder Schritt ist hoechstens wenige Pixel lang -> passt sicher in 16 Bit (Grenze: 1023 px).
CURVE_MIN_PTS = 96


def path_points(vertices, step=STEP_PX):
    """Polylinie durch alle Eckpunkte, dazwischen gleichmaessig abgetastet."""
    pts = [vertices[0]]
    for (x0, y0), (x1, y1) in zip(vertices, vertices[1:]):
        pts += line_points(x0, y0, x1, y1, step)[1:]
    return pts


def underline(x0, x1, y, page_size=None, color=None):
    """Gerade waagrechte Linie von x0 bis x1 auf Hoehe y."""
    return [make_stroke(line_points(x0, y, x1, y), page_size, color)]


def strike(x0, x1, y, page_size=None):
    """Durchstreichen: wie underline, aber auf Hoehe der Textmitte."""
    return underline(x0, x1, y, page_size)


def ellipse(cx, cy, rx, ry, overlap_deg=20.0, start_deg=200.0, drift=0.04, page_size=None, color=None):
    """Glatte, geschlossene Ellipse (ein Strich, im Uhrzeigersinn wie von Hand).
    overlap_deg: so weit laeuft der Strich ueber den Startpunkt hinaus; dabei waechst der Radius
    um bis zu 'drift' (Anteil), damit die Ueberlappung sichtbar ist statt deckungsgleich."""
    total = 360.0 + overlap_deg
    circ = 2 * math.pi * math.sqrt((rx * rx + ry * ry) / 2)          # Naeherung Umfang
    per_round = max(CURVE_MIN_PTS, int(circ / STEP_PX) + 1)
    n = max(2, int(per_round * total / 360.0) + 1)
    pts = []
    for k in range(n):
        a = total * k / (n - 1)
        grow = 1.0 + (drift * (a - 360.0) / overlap_deg if a > 360.0 and overlap_deg > 0 else 0.0)
        t = math.radians(start_deg + a)
        pts.append((cx + rx * grow * math.cos(t), cy + ry * grow * math.sin(t)))
    return [make_stroke(pts, page_size, color)]


def circle_rect(l, t, r, b, pad=8.0, overlap_deg=20.0, page_size=None):
    """Einkreisen: Ellipse um ein Rechteck. Die Halbachsen sind etwas groesser als das Rechteck
    (x 1.2-fach, y 1.35-fach + pad), damit der Inhalt sicher drin liegt, die Ecken aber nicht weit abstehen."""
    rx = (r - l) / 2 * 1.2 + pad
    ry = (b - t) / 2 * 1.35 + pad
    rx = max(rx, 0.9 * ry)                 # schmale Ziele (eine Ziffer): eher rund als hochkant
    return ellipse((l + r) / 2, (t + b) / 2, rx, ry, overlap_deg, page_size=page_size)


def check(cx, cy, side, page_size=None):
    """Haken in einem Strich: kurz nach unten rechts, dann lang nach oben rechts."""
    s = side
    v = [(cx - 0.45 * s, cy + 0.02 * s), (cx - 0.12 * s, cy + 0.38 * s), (cx + 0.48 * s, cy - 0.42 * s)]
    return [make_stroke(path_points(v), page_size)]


def arrow(x0, y0, x1, y1, head=None, angle_deg=30.0, one_stroke_head=True, page_size=None):
    """Pfeil von (x0,y0) nach (x1,y1). Schaft = 1 Strich, Spitze = 1 Strich (Fluegel-Spitze-Fluegel)
    oder 2 einzelne Striche (one_stroke_head=False). Spitzenlaenge: 25 % des Schafts, 14-40 px."""
    length = math.hypot(x1 - x0, y1 - y0)
    if head is None:
        head = min(40.0, max(14.0, 0.25 * length))
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    a = math.radians(angle_deg)
    wings = []
    for sgn in (1, -1):
        c, s_ = math.cos(a), sgn * math.sin(a)
        dx, dy = -(ux * c - uy * s_), -(ux * s_ + uy * c)              # gegen die Pfeilrichtung gedreht
        wings.append((x1 + head * dx, y1 + head * dy))
    out = [make_stroke(line_points(x0, y0, x1, y1), page_size)]
    if one_stroke_head:
        out.append(make_stroke(path_points([wings[0], (x1, y1), wings[1]]), page_size))
    else:
        out += [make_stroke(line_points(w[0], w[1], x1, y1), page_size) for w in wings]
    return out


def box(l, t, r, b, pad=8.0, page_size=None):
    """Umrahmen: Rechteck um (l,t,r,b) mit Abstand pad, ein geschlossener Strich."""
    l, t, r, b = l - pad, t - pad, r + pad, b + pad
    return [make_stroke(path_points([(l, t), (r, t), (r, b), (l, b), (l, t)]), page_size)]


# ---------------------------------------------------------------- Formstriche (wie "Stift gedrueckt halten")
# Vorbild: Referenz-Notiz des Autors (am Geraet gezeichnet). Unterschied zum freien Strich:
#   Kopfgroesse 0x99 statt 0x89, Kennzeichen 0x12 |= 0x20 (Zusatzschluessel vorhanden), 0x14 &= ~0x04
#   (16-Byte-Feld hinter der Seitengroesse entfaellt), ab 0x6d eingefuegt:
#   02 01 00 | u16 0x17 | "extra_key_stroke_shape\0" | u32 1
# Samsung legt die Punkte exakt auf die Idealform (ca. 3 px Abstand), Kreise sind exakt geschlossen
# (Start oben, gegen den Uhrzeigersinn, Ueberlappung 0-10 Grad auf demselben Radius).
SHAPE_KEY = b'\x02\x01\x00' + struct.pack('<H', 23) + b'extra_key_stroke_shape\x00' + struct.pack('<I', 1)


def to_shape(rec):
    """Freien Strich (aus make_stroke) in einen Formstrich umbauen."""
    rec = bytearray(rec)
    assert u32(rec, 4) == 0x89 and rec[0x14] & 0x04
    new = rec[:0x6d] + SHAPE_KEY + rec[0x6d:0x7d] + rec[0x8d:]
    struct.pack_into('<I', new, 0, u32(rec, 0) + len(new) - len(rec))
    struct.pack_into('<I', new, 4, 0x99)
    new[0x12] |= 0x20
    new[0x14] &= ~0x04 & 0xff
    new[-32:] = hashlib.sha256(bytes(new[:-32])).digest()
    return bytes(new)


def shape_line(x0, y0, x1, y1, page_size=None):
    """Gerade Linie als Formstrich (beim Antippen nur die Linie markiert, kein Kasten)."""
    return [to_shape(make_stroke(line_points(x0, y0, x1, y1), page_size))]


def shape_underline(x0, x1, y, page_size=None):
    return shape_line(x0, y, x1, y, page_size)


def shape_ellipse(cx, cy, rx, ry, overlap_deg=6.0, page_size=None):
    """Exakte Ellipse als Formstrich: Start oben, gegen den Uhrzeigersinn, endet leicht ueberlappend
    auf derselben Bahn (kein Auslaufen nach aussen)."""
    total = 360.0 + overlap_deg
    circ = 2 * math.pi * math.sqrt((rx * rx + ry * ry) / 2)
    per_round = max(CURVE_MIN_PTS, int(circ / STEP_PX) + 1)
    n = int(per_round * total / 360.0) + 1
    pts = []
    for k in range(n):
        t = math.radians(-90.0 - total * k / (n - 1))
        pts.append((cx + rx * math.cos(t), cy + ry * math.sin(t)))
    return [to_shape(make_stroke(pts, page_size))]


def shape_circle_rect(l, t, r, b, page_size=None):
    """Einkreisen (Formstrich) um das sichtbare Textrechteck: Masse nach am Geraet gezeichneten Referenz-Kreisen."""
    hw, hh = (r - l) / 2, (b - t) / 2
    ry = 1.3 * hh + 4
    rx = max(1.25 * hw + 6, 0.95 * ry)
    return shape_ellipse((l + r) / 2, (t + b) / 2, rx, ry, page_size=page_size)


def shape_box(l, t, r, b, pad=8.0, page_size=None):
    """Umrahmen als Formstrich: Start/Ende in der Mitte der Oberkante (keine Ecke mit Strichanfang)."""
    l, t, r, b = l - pad, t - pad, r + pad, b + pad
    m = (l + r) / 2
    v = [(m, t), (r, t), (r, b), (l, b), (l, t), (m + 2, t)]
    return [to_shape(make_stroke(path_points(v), page_size))]


# ---------------------------------------------------------------- Textmarker (eckiger Markierer, Marker4)
# Vorbild: einer Referenz-Notiz des Autors (, Einstellung "Linie begradigen: an").
# Kopf wie Formstrich (0x99, extra_key_stroke_shape). Datenblock:
#   u32 Block | u16 1 | u32 innen | 02 65 04 04 8e 04 00 00 | Punkte wie beim Stift (ca. 19 px Abstand)
#   Druck 0.5, Zeit 0 + kleine Schritte, Neigung 0.68, Ausrichtung -0.05 (alle Schritte 0)
#   Stift-Daten: u16 0 | u16 Stift-ID | u16 0 | u32 Farbe ARGB (Alpha = Deckkraft) | f32 Breite | u32 2 | u32 1
#   ("u32 2" = eckig; der runde Marker3 hat dort 0). Ohne Farbe waere 0x8e -> 0x8a (schwarz) - nie benutzen.
# Breite: Samsung passt sie nur bei echtem Text an; fuer Textfelder/Bilder/PDF rechnen wir sie selbst
# (Breite = Hoehe der Textzeile).
INK = 'com.samsung.android.sdk.pen.pen.preload.InkPen2'
MARKER = 'com.samsung.android.sdk.pen.pen.preload.Marker4'
MARKER_RUND = 'com.samsung.android.sdk.pen.pen.preload.Marker3'      # runder Markierer (nur auf Wunsch)
_PEN_FIELDS = {INK: (2, 0x39, 0x3b, 0), MARKER: (2, 0x38, 0x3b, 2), MARKER_RUND: (2, 0x35, 0x3b, 0)}
_DEFAULT_IDS = {INK: 1, MARKER: 3}
PEN_IDS = dict(_DEFAULT_IDS)                  # wird von ensure_pens() an die Notiz angepasst
MARKER_FARBEN = {'rot': 0xFF3636, 'orange': 0xFFCB30, 'tuerkis': 0x2FEBD2, 'hellblau': 0x3396FF,
                 'lila': 0x9933FF, 'gelb': 0xF7EB00, 'dunkelblau': 0x1447FF}
MARKER_STEP = 19.0
MARKER_CAP = 0.355          # eckiger Markierer: Strich ragt 0.355 x Breite ueber Anfangs-/Endpunkt (gemessen M3)


def _pen_list(blk):
    size, nxt = u32(blk, 0), struct.unpack_from('<H', blk, 4)[0]
    o, end, entries = 6, 4 + size, []
    while o < end:
        pid = u32(blk, o)
        fields = struct.unpack_from('<HHHI', blk, o + 4)
        ln = struct.unpack_from('<H', blk, o + 14)[0]
        entries.append((pid, fields, blk[o + 16:o + 16 + 2 * ln].decode('utf-16le')))
        o += 16 + 2 * ln
    return nxt, entries, blk[end:]


def ensure_pens(s, need=(INK,)):
    """Stiftliste der Notiz: leer -> Liste der Vorlage (InkPen2 = 1); vorhandene Liste bleibt, fehlende
    Stifte werden mit neuer ID angehaengt. Setzt PEN_IDS und gibt es zurueck."""
    src = _tpl_note.get('note.note')
    note = bytearray(s.get('note.note'))
    o = u32(note, 0)
    if note[len(note) - 40:len(note) - 32] != b'\x02\x00\x00\x00\x02\x00\x00\x00':
        raise ValueError('Unerwartetes Notiz-Ende')
    cur = bytes(note[o + 16:len(note) - 40])
    if cur == bytes(4):
        cur = src[u32(src, 0) + 16:len(src) - 40]
        note[0x0b] |= src[0x0b] & 0x84            # Kennzeichen "Stiftdaten vorhanden" (0x0a -> 0x8e)
    nxt, entries, rest = _pen_list(cur)
    ids = {name: pid for pid, _, name in entries}
    for name in need:
        if name not in ids:
            if name == MARKER and nxt == 2:       # Marker4 mit Nummer 2 zeichnet Samsung RUND (Runde M4/M5)
                nxt = 3
            entries.append((nxt, _PEN_FIELDS[name], name)); ids[name] = nxt; nxt += 1
    body = struct.pack('<H', nxt)
    for pid, f, name in entries:
        body += struct.pack('<I', pid) + struct.pack('<HHHI', *f) + struct.pack('<H', len(name)) + name.encode('utf-16le')
    note[o + 16:len(note) - 40] = struct.pack('<I', len(body)) + body + rest
    s.set('note.note', bytes(note))
    s.fix_note_hash()
    PEN_IDS.clear(); PEN_IDS.update(_DEFAULT_IDS)               # keine Werte aus einer frueheren Notiz
    PEN_IDS.update({k: v for k, v in ids.items() if k in _PEN_FIELDS})
    return dict(PEN_IDS)


def _tail_pos(rec):
    hs = u32(rec, 4)
    n = struct.unpack_from('<H', rec, hs + 22)[0]
    return hs + 24 + 16 + 4 * (n - 1) + 4 * (4 + 2 * (n - 1))


def set_pen_id(rec, pen_id):
    """Stift-ID in einem fertigen Strich setzen (Stift-Daten: 2. u16)."""
    rec = bytearray(rec)
    struct.pack_into('<H', rec, _tail_pos(rec) + 2, pen_id)
    rec[-32:] = hashlib.sha256(bytes(rec[:-32])).digest()
    return bytes(rec)


def make_marker(points, color_rgb, width, opacity=0.5, page_size=None):
    if color_rgb == 0x000000:
        raise ValueError('Schwarz nie zum Markieren benutzen')
    n = len(points)
    q = [(round(x * 32), round(y * 32)) for x, y in points]
    body = struct.pack('<Hdd', n, q[0][0] / 32, q[0][1] / 32)
    for (ax, ay), (bx, by) in zip(q, q[1:]):
        body += struct.pack('<HH', _sm(bx - ax), _sm(by - ay))
    body += struct.pack('<f', 0.5) + b'\x00\x00' * (n - 1)
    body += struct.pack('<I', 0) + struct.pack('<H', 3) * (n - 1)
    body += struct.pack('<f', 0.68) + b'\x00\x00' * (n - 1)
    body += struct.pack('<f', -0.05) + b'\x00\x00' * (n - 1)
    alpha = max(1, min(255, round(opacity * 255)))
    tail = (struct.pack('<HHH', 0, PEN_IDS[MARKER], 0) + struct.pack('<I', (alpha << 24) | color_rgb)
            + struct.pack('<f', width) + struct.pack('<II', 2, 1))
    data = bytes.fromhex('026504048e040000') + body + tail
    blk = struct.pack('<HI', 1, len(data) - 10) + data                # innen = Block - 20 (mit Farbe)
    blk = struct.pack('<I', len(blk) + 4) + blk
    shape = to_shape(make_stroke(points[:2], page_size))             # Kopf: Formstrich mit neuer ID
    head = bytearray(shape[:u32(shape, 4) + 4])
    rec = head + blk + bytes(32)
    struct.pack_into('<I', rec, 0, len(rec) - 4)
    xs = [x / 32 for x, _ in q]; ys = [y / 32 for _, y in q]
    struct.pack_into('<4d', rec, 0x48, min(xs), min(ys), max(xs), max(ys))
    rec[-32:] = hashlib.sha256(bytes(rec[:-32])).digest()
    return bytes(rec)


def highlight(l, t, r, b, color_rgb=0xFFCB30, opacity=0.5, page_size=None):
    """Markierung einer Textzeile (l, t, r, b): gerader Strich auf Zeilenmitte, Breite = Zeilenhoehe.
    Die Strichenden ragen um MARKER_CAP x Breite hinaus -> Endpunkte so weit eingerueckt."""
    w = b - t
    y = (t + b) / 2
    cap = min(MARKER_CAP * w, (r - l) / 2 - 0.5)              # Strichenden ragen ueber die Endpunkte
    x0, x1 = l + cap, r - cap
    n = max(6, round((x1 - x0) / MARKER_STEP) + 1)
    pts = [(x0 + (x1 - x0) * k / (n - 1), y) for k in range(n)]
    return [make_marker(pts, color_rgb, w, opacity, page_size)]
