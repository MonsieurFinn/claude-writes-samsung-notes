"""Lesen und Schreiben von Samsung-Notes-Dateien (.sdocx), entschluesselt aus einer Beispieldatei.

Aufbau (soweit bekannt):
  .sdocx = ZIP (eigene Header-Flags) + 148-Byte-Trailer hinter dem EOCD (Kopie von end_tag.bin)
  note.note       Fliesstext der Notiz, endet mit SHA-256 ueber den Rest; pageIdInfo.dat[0:32] = derselbe Hash
  <uuid>.page     eine Seite: Kopf (0x114 Bytes) -> Ebene -> u32 Objektanzahl -> Objekte
                  jedes Objekt: u16 Typ (1=Strich/Bild/Form, 2=Textfeld) + u8 0 + u32 Groesse + Daten
                  (letzte 32 Bytes jedes Objekts und der Seite sind Pruefsummen, die die App NICHT prueft)
"""
import hashlib, random, struct, time, uuid, zlib, zipfile
from pathlib import Path

H = lambda b: hashlib.sha256(b).digest()
f32 = lambda v: struct.unpack('<f', struct.pack('<f', v))[0]   # Samsung speichert float32-genaue Doubles
dbl = lambda v: struct.pack('<d', f32(v))
u32 = lambda b, o: struct.unpack_from('<I', b, o)[0]


# ---------------------------------------------------------------- ZIP

class Sdocx:
    def __init__(self, path):
        raw = Path(path).read_bytes()
        self.trailer = raw[raw.rfind(b'PK\x05\x06') + 22:]
        z = zipfile.ZipFile(path)
        self.entries = [(i, z.read(i.filename)) for i in z.infolist()]

    def get(self, name):
        return next(b for i, b in self.entries if i.filename == name)

    def set(self, name, data):
        self.entries = [(i, data if i.filename == name else b) for i, b in self.entries]

    @property
    def page_name(self):
        return next(i.filename for i, _ in self.entries if i.filename.endswith('.page'))

    def remove_entry(self, name):
        self.entries = [(i, b) for i, b in self.entries if i.filename != name]

    @property
    def page_names(self):
        """Alle Seiten in Notiz-Reihenfolge (laut pageIdInfo.dat; sonst ZIP-Reihenfolge)."""
        files = [i.filename for i, _ in self.entries if i.filename.endswith('.page')]
        try:
            pi = self.get('pageIdInfo.dat')
            n, o, order = struct.unpack_from('<H', pi, 32)[0], 34, []
            for _ in range(n):
                ln = struct.unpack_from('<H', pi, o)[0]
                order.append(pi[o + 2:o + 2 + 2 * ln].decode('utf-16le') + '.page')
                o += 2 + 2 * ln + 32
            if sorted(order) == sorted(files):
                return order
        except Exception:
            pass
        return files

    def remove_entry(self, name):
        self.entries = [(i, b) for i, b in self.entries if i.filename != name]

    def drop_render_cache(self, pname=None):
        """Entfernt die zwischengespeicherten Seitenbilder (Schluessel <= 1000000), wie es die App beim
        Speichern tut. Sonst zeigt Samsung Notes neue/geaenderte Objekte erst nach Antippen an
        (bei Schluessel 1000000 in echten Nutzer-Notizen gar nicht). Das Vorschaubild (Schluessel
        1000001) bleibt erhalten. Ohne pname: alle Seiten der Notiz."""
        if not any(i.filename.endswith('.spi') for i, _ in self.entries):
            return                       # kein Seitenbild vorhanden -> nichts zu tun
        names = [pname] if pname else [i.filename for i, _ in self.entries if i.filename.endswith('.page')]
        drop_ids = []
        for pn in names:
            drop_ids += self._drop_page_cache(pn)
        if drop_ids:
            self._drop_media(drop_ids)

    def _drop_page_cache(self, pname):
        d = bytearray(self.get(pname))
        if len(d) < 4:
            return []
        head = u32(d, 0)
        # Cache-Liste im Seitenkopf: ... fc fc fc ff | u32 Breite | u32 Anzahl | u16 Eintragsgroesse | Eintraege
        p = d.find(b'\xfc\xfc\xfc\xff', 0, head)
        if p < 0:
            return []
        cnt_off = p + 8
        if cnt_off + 6 > head:
            return []
        if u32(d, cnt_off) and struct.unpack_from('<H', d, cnt_off + 4)[0] != 0x31:
            # PDF-Seite: vor der Cache-Liste steht die Liste der PDF-Hintergruende
            # (u32 n, 1. Eintrag 22 B, weitere 24 B, bei n > 1 noch u32 Gesamthoehe)
            n_bg = u32(d, cnt_off)
            cnt_off += 4 + 22 + 24 * (n_bg - 1) + (4 if n_bg > 1 else 0)
            if cnt_off + 6 > head:
                return []
        cnt, esz = u32(d, cnt_off), struct.unpack_from('<H', d, cnt_off + 4)[0]
        first = cnt_off + 6
        if first + cnt * esz > head:
            return []
        keep, drop_ids = [], []
        for k in range(cnt):
            e = bytes(d[first + k * esz:first + (k + 1) * esz])
            key, media_id = u32(e, 0), u32(e, 4)
            if key <= 1000000:
                drop_ids.append(media_id)
            else:
                keep.append(e)
        if not drop_ids:
            return []
        removed = cnt * esz - len(keep) * esz
        d[first:first + cnt * esz] = b''.join(keep)
        struct.pack_into('<I', d, cnt_off, len(keep))
        struct.pack_into('<I', d, 0, head - removed)
        layer = head - removed
        struct.pack_into('<I', d, layer + 8, u32(d, layer + 8) - removed)   # absoluter Verweis
        self.set(pname, bytes(d))
        return drop_ids

    def _drop_media(self, drop_ids):
        """Mediendateien und Eintraege in mediaInfo.dat entfernen."""
        mi = bytearray(self.get('media/mediaInfo.dat'))
        n = struct.unpack_from('<H', mi, 4)[0]
        out, o = bytearray(mi[:6]), 6
        kept = 0
        for _ in range(n):
            ln = u32(mi, o)
            ent = mi[o:o + 4 + ln]
            mid = u32(ent, 4)
            nl = struct.unpack_from('<H', ent, 8)[0]
            fname = ent[10:10 + 2 * nl].decode('utf-16le')
            if mid in drop_ids:
                self.remove_entry('media/' + fname)
            else:
                out += ent; kept += 1
            o += 4 + ln
        out += mi[o:]
        struct.pack_into('<H', out, 4, kept)
        self.set('media/mediaInfo.dat', bytes(out))

    # --- Fliesstext der Notiz (note.note): Titel-Objekt, dann Text-Objekt (gleicher Aufbau wie Textfeld)
    def _body_off(self):
        note = self.get('note.note')
        title = 0x3c
        return title + 4 + u32(note, title)

    def body(self):
        note = self.get('note.note')
        o = self._body_off()
        return TextBox(note[o:o + 4 + u32(note, o)])

    def set_body(self, tb):
        note = bytearray(self.get('note.note'))
        o = self._body_off()
        old_len = 4 + u32(note, o)
        delta = len(tb.rec) - old_len
        note[o:o + old_len] = tb.rec
        struct.pack_into('<I', note, 0, u32(note, 0) + delta)   # Verweis auf den Block hinter dem Text
        self.set('note.note', bytes(note))
        self.fix_note_hash()

    def add_media(self, data, ext='png'):
        """Fuegt eine neue Bilddatei hinzu. Liefert (media_id, dateiname). Nutzungszaehler startet bei 0."""
        mi = bytearray(self.get('media/mediaInfo.dat'))
        n, o = struct.unpack_from('<H', mi, 4)[0], 6
        ids = []
        for _ in range(n):
            ids.append(u32(mi, o + 4)); o += 4 + u32(mi, o)
        mid = max(ids + [-1]) + 1
        t = time.localtime()
        name = f'{mid}@files_{time.strftime("%y%m%d_%H%M%S", t)}_{int(time.time() * 1000) % 1000:03d}.{ext}'
        nm = name.encode('utf-16le')
        body = (struct.pack('<IH', mid, len(name)) + nm + hashlib.sha256(data).hexdigest().encode()
                + struct.pack('<HQB', 0, int(time.time() * 1e6), 1))
        mi[o:o] = struct.pack('<I', len(body)) + body
        struct.pack_into('<H', mi, 4, n + 1)
        self.set('media/mediaInfo.dat', bytes(mi))
        info = zipfile.ZipInfo('media/' + name, time.localtime()[:6])
        info.compress_type = 0
        last_media = max(k for k, (i, _) in enumerate(self.entries) if i.filename.startswith('media/'))
        self.entries.insert(last_media + 1, (info, data))
        return mid, name

    def media_addref(self, filename, k=1):
        """Erhoeht den Nutzungszaehler einer Mediendatei in mediaInfo.dat."""
        mi = bytearray(self.get('media/mediaInfo.dat'))
        n, o = struct.unpack_from('<H', mi, 4)[0], 6
        for _ in range(n):
            ln = u32(mi, o)
            nl = struct.unpack_from('<H', mi, o + 8)[0]
            name = mi[o + 10:o + 10 + 2 * nl].decode('utf-16le')
            if name == filename:
                r = o + 10 + 2 * nl + 64            # nach dem SHA-256-Hex
                struct.pack_into('<H', mi, r, struct.unpack_from('<H', mi, r)[0] + k)
                self.set('media/mediaInfo.dat', bytes(mi))
                return
            o += 4 + ln
        raise KeyError(filename)

    def fix_note_hash(self):
        note = self.get('note.note')
        note = note[:-32] + H(note[:-32])
        self.set('note.note', note)
        self.set('pageIdInfo.dat', note[-32:] + self.get('pageIdInfo.dat')[32:])

    def save(self, out):
        body, central = bytearray(), bytearray()
        for info, data in self.entries:
            name = info.filename.encode('utf-8')
            if info.compress_type == 8:
                c = zlib.compressobj(1, zlib.DEFLATED, -15)
                comp, flag = c.compress(data) + c.flush(), 0x0806
            else:
                comp, flag = data, 0x0800
            crc = zlib.crc32(data) & 0xFFFFFFFF
            y, mo, d, h, mi, s = info.date_time
            dt, dd = (h << 11) | (mi << 5) | (s // 2), ((y - 1980) << 9) | (mo << 5) | d
            off = len(body)
            body += struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, flag, info.compress_type,
                                dt, dd, crc, len(comp), len(data), len(name), 0) + name + comp
            central += struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 0, 20, flag, info.compress_type,
                                   dt, dd, crc, len(comp), len(data), len(name), 0, 0, 0, 0, 0, off) + name
        eocd = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(self.entries), len(self.entries),
                           len(central), len(body), 0)
        Path(out).write_bytes(bytes(body + central + eocd + self.trailer))


# ---------------------------------------------------------------- Seite

PAGE_HEADER = 0x114          # Groesse des Seitenkopfs (steht in den ersten 4 Bytes)

class Page:
    def __init__(self, data):
        self.data = data
        layer = u32(data, 0)
        lh = u32(data, layer + 4)                      # Ebenenkopf-Groesse
        self.count_off = layer + 4 + lh
        n = u32(data, self.count_off)
        self.objects, o = [], self.count_off + 4
        for _ in range(n):
            typ = struct.unpack_from('<H', data, o)[0]
            size = u32(data, o + 3)
            self.objects.append([typ, data[o + 3:o + 7 + size]])
            o += 7 + size
        self.tail = data[o:]                            # Ebenen-Hash + Seiten-Hash + Fusszeile

    def build(self):
        out = bytearray(self.data[:self.count_off])
        out += struct.pack('<I', len(self.objects))
        for typ, rec in self.objects:
            out += struct.pack('<HB', typ, 0) + rec
        return bytes(out + self.tail)

    def textboxes(self):
        return [TextBox(rec) for typ, rec in self.objects if typ == 2]


# ---------------------------------------------------------------- Textfeld

class TextBox:
    """Ein Textfeld-Objekt. rec beginnt mit dem u32-Groessenfeld."""
    HDR = 0x04          # Kopfblock: u32 Groesse (0x79)
    UUID = 0x1c         # 36 ASCII-Zeichen
    T_CREATE = 0x40     # u64 Mikrosekunden seit 1970
    RECT = 0x48         # 4 Doubles: links, oben, rechts, unten
    T_MOD = 0x6d

    def __init__(self, rec):
        self.rec = bytearray(rec)

    # --- Bloecke
    @property
    def b2(self): return self.HDR + u32(self.rec, self.HDR)          # Griffpunkte
    @property
    def b3(self): return self.b2 + u32(self.rec, self.b2)            # Textblock

    def _text_pos(self):
        # Text-Unterblock: u32 groesse, u32 zeichen, utf16 text, Zeichen-Spans, Absatz-Spans, ...
        # Er endet immer genau 5 Bytes vor dem Ende des Textblocks.
        o = self.b3
        # Neuere Samsung-Notes-Versionen haengen dahinter weitere Felder an (Ende - 6, - 10 ...); die Position
        # des Unterblocks steht aber immer im Kopf des Textblocks (u32 bei +6).
        i = o + u32(self.rec, o + 6)
        if o + 10 <= i < o + u32(self.rec, o) - 8:
            sub, n = u32(self.rec, i), u32(self.rec, i + 4)
            if i + sub <= o + u32(self.rec, o) and 2 * n + 8 < sub:
                return i, n
        end = o + u32(self.rec, o) - 5
        for i in range(o + 4, end - 8):
            sub = u32(self.rec, i)
            if i + sub == end:
                n = u32(self.rec, i + 4)
                if 2 * n + 8 < sub:
                    return i, n
        raise ValueError('Text-Unterblock nicht gefunden')

    def _para_list(self):
        p, n = self._text_pos()
        q = p + 8 + 2 * n
        cnt = u32(self.rec, q)
        q += 4
        for _ in range(cnt):
            q += struct.unpack_from('<H', self.rec, q)[0] + 2
        return q                    # Offset des u32-Zaehlers der Absatz-Spans

    @property
    def paragraph_count(self):
        return self.text.count('\n') + 1

    def append_text(self, text):
        """Haengt Text ans Ende an (ohne vorhandene Spans zu veraendern)."""
        p, n = self._text_pos()
        b = text.encode('utf-16le')
        end = p + 8 + 2 * n
        self.rec[end:end] = b
        struct.pack_into('<I', self.rec, p + 4, n + len(b) // 2)
        self._grow_after_insert(p, len(b))

    def _grow_after_insert(self, p, delta):
        for off in (p, self.b3, 0):
            struct.pack_into('<I', self.rec, off, u32(self.rec, off) + delta)

    # Absatzformat-Codes
    P_INDENT, P_ALIGN, P_LIST, P_DEFAULT = 2, 3, 5, 6
    LEFT, RIGHT, CENTER = 0, 1, 2
    BULLET, NUMBERED, CHECKLIST = 8, 4, 2

    def add_para_span(self, typ, para, a, b=0, extra=None):
        if typ == self.P_LIST:
            span = struct.pack('<HHHIIIIII', 0x1c, typ, 0, para, para + 1, a, b, 0, 1)
        else:
            span = struct.pack('<HHHIIII', 0x14, typ, 0, para, para + 1, a, b)
        p, _ = self._text_pos()
        q = self._para_list()
        cnt = u32(self.rec, q)
        e = q + 4
        for _ in range(cnt):
            e += struct.unpack_from('<H', self.rec, e)[0] + 2
        self.rec[e:e] = span
        struct.pack_into('<I', self.rec, q, cnt + 1)
        self._grow_after_insert(p, len(span))

    # --- eingebettete Objekte (z.B. im Text verankerte Bilder) am Ende des Text-Unterblocks
    def _embedded(self):
        """Liefert (zaehler_offset, [(offset, laenge)]) der eingebetteten Objekte."""
        p, n = self._text_pos()
        end = p + u32(self.rec, p)
        start = self._para_list()
        cnt = u32(self.rec, start)
        q = start + 4
        for _ in range(cnt):
            q += struct.unpack_from('<H', self.rec, q)[0] + 2
        # Aufbau: u32 Anzahl, Objekt, (u32 0, Objekt)*  -- zwischen Objekten steht ein 4-Byte-Trenner
        for c in range(q, end - 4):
            k = u32(self.rec, c)
            if not 0 < k < 1000:
                continue
            o, objs = c + 4, []
            for j in range(k):
                if j:
                    o += 4
                ln = u32(self.rec, o) if o + 4 <= end else 0
                if ln < 20 or o + ln > end:
                    break
                objs.append((o, ln)); o += ln
            if len(objs) == k and o == end:
                return c, objs
        return None, []

    def embedded_objects(self):
        _, objs = self._embedded()
        return [bytes(self.rec[o:o + ln]) for o, ln in objs]

    def add_embedded(self, obj):
        p, _ = self._text_pos()
        c, objs = self._embedded()
        if c is None:
            raise ValueError('Keine Liste eingebetteter Objekte gefunden (Vorlage braucht mind. ein Ankerbild)')
        end = p + u32(self.rec, p)
        data = (b'\x00' * 4 if objs else b'') + obj          # Trenner vor jedem weiteren Objekt
        self.rec[end:end] = data
        struct.pack_into('<I', self.rec, c, u32(self.rec, c) + 1)
        self._grow_after_insert(p, len(data))

    def add_paragraphs(self, paras):
        """paras: Liste von dicts {text, align, indent, list:(art, wert), spans:[(typ, s, e, wert)],
        size, color}. Haengt jeden Absatz als neue Zeile an."""
        for para in paras:
            idx = self.paragraph_count          # Index des neuen Absatzes
            start = len(self.text.encode('utf-16le')) // 2 + 1
            self.append_text('\n' + para['text'])
            ln = len(para['text'].encode('utf-16le')) // 2
            self.add_para_span(self.P_ALIGN, idx, para.get('align', self.LEFT))
            self.add_para_span(self.P_DEFAULT, idx, 1)
            if para.get('indent'):
                self.add_para_span(self.P_INDENT, idx, para['indent'], 1)
            if para.get('list'):
                self.add_para_span(self.P_LIST, idx, *para['list'])
            if ln:
                self.add_span(self.SIZE, start, start + ln, para.get('size', 7.0))
                self.add_span(self.COLOR, start, start + ln, para.get('color', 0xFF252525))
                for typ, s, e, *v in para.get('spans', []):
                    self.add_span(typ, start + s, start + e, *v)

    @property
    def text(self):
        p, n = self._text_pos()
        return self.rec[p + 8:p + 8 + 2 * n].decode('utf-16le')

    @property
    def rect(self):
        return struct.unpack_from('<4d', self.rec, self.RECT)

    # --- Aendern
    def set_text(self, new):
        p, n = self._text_pos()
        old_b, new_b = 2 * n, new.encode('utf-16le')
        delta = len(new_b) - old_b
        m = len(new_b) // 2          # Laenge in UTF-16-Einheiten (Emojis zaehlen doppelt)
        # Span-Enden (Zeichen-Formatierung) von n auf m setzen
        spans = p + 8 + old_b
        cnt = u32(self.rec, spans)
        q = spans + 4
        for _ in range(cnt):
            ssz = struct.unpack_from('<H', self.rec, q)[0]
            if u32(self.rec, q + 10) == n:
                struct.pack_into('<I', self.rec, q + 10, m)
            q += ssz + 2
        self.rec[p + 8:p + 8 + old_b] = new_b
        struct.pack_into('<I', self.rec, p + 4, m)
        for off in (p, self.b3, 0):
            struct.pack_into('<I', self.rec, off, u32(self.rec, off) + delta)

    def set_font_size(self, size):
        p, n = self._text_pos()
        q = p + 8 + 2 * n + 4
        for _ in range(u32(self.rec, p + 8 + 2 * n)):
            ssz, typ = struct.unpack_from('<HH', self.rec, q)
            if typ == 3:
                struct.pack_into('<f', self.rec, q + 18, size)
            q += ssz + 2

    # Zeichenformat-Codes (aus note.note entschluesselt)
    COLOR, SIZE, BOLD, ITALIC, UNDERLINE, BACKGROUND, STRIKE = 1, 3, 5, 6, 7, 17, 20

    def add_span(self, typ, start, end, value=1):
        """Formatierung fuer Zeichen [start, end) in UTF-16-Einheiten.
        value: 1 fuer an/aus-Formate, Farbe als 0xAARRGGBB, Groesse als float."""
        p, n = self._text_pos()
        if typ == self.STRIKE:
            span = struct.pack('<HHHIII', 0x14, typ, 0, start, end, 1) + b'\x01\x01\x00\x00'
        else:
            if typ == self.SIZE:
                val = struct.pack('<f', value)
            else:
                val = struct.pack('<I', value)
            span = struct.pack('<HHHIII', 0x18, typ, 0, start, end, 1) + val + b'\x00' * 4
        cnt_off = p + 8 + 2 * n
        cnt = u32(self.rec, cnt_off)
        q = cnt_off + 4
        for _ in range(cnt):
            q += struct.unpack_from('<H', self.rec, q)[0] + 2
        self.rec[q:q] = span
        struct.pack_into('<I', self.rec, cnt_off, cnt + 1)
        for off in (p, self.b3, 0):
            struct.pack_into('<I', self.rec, off, u32(self.rec, off) + len(span))

    def set_color(self, argb):
        """Grundfarbe des ganzen Texts (bestehender Farb-Span der Vorlage)."""
        p, n = self._text_pos()
        q = p + 8 + 2 * n + 4
        for _ in range(u32(self.rec, p + 8 + 2 * n)):
            ssz, typ = struct.unpack_from('<HH', self.rec, q)
            if typ == self.COLOR:
                struct.pack_into('<I', self.rec, q + 18, argb)
            q += ssz + 2

    def set_rect(self, left, top, right, bottom):
        L, T, R, B = self.rect
        mx, my = (L + R) / 2, (T + B) / 2
        new = {L: left, T: top, R: right, B: bottom, mx: (left + right) / 2, my: (top + bottom) / 2}
        olds = {dbl(k): dbl(v) for k, v in new.items()}
        end = len(self.rec) - 32
        i = self.HDR
        while i <= end - 8:
            chunk = bytes(self.rec[i:i + 8])
            if chunk in olds:
                self.rec[i:i + 8] = olds[chunk]
                i += 8
            else:
                i += 1

    def renew_identity(self):
        node = random.getrandbits(48) | 0x010000000000
        uid = str(uuid.uuid1(node=node)).encode()
        self.rec[self.UUID:self.UUID + 36] = uid
        now = int(time.time() * 1e6)
        struct.pack_into('<Q', self.rec, self.T_CREATE, now)
        struct.pack_into('<Q', self.rec, self.T_MOD, now)
        self.rec[-32:] = H(bytes(self.rec[:-32]))

    def copy(self):
        return TextBox(bytes(self.rec))

    def set_page_size(self, w, h):
        struct.pack_into('<II', self.rec, 0x75, w, h)


IMG_BLOCK = b'\x06\x00\x3e\x00\x00\x00\x02\x00'   # Bildblock; direkt danach u32 Medien-ID


def set_media_id(rec, mid):
    """Setzt in einem Bild-Datensatz (Seitenobjekt oder eingebettet) die Nummer der Bilddatei."""
    rec = bytearray(rec)
    i = rec.find(IMG_BLOCK)
    if i < 0:
        raise ValueError('kein Bildblock')
    struct.pack_into('<I', rec, i + len(IMG_BLOCK), mid)
    return bytes(rec)
