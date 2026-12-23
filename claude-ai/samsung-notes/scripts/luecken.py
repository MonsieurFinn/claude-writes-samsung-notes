"""Findet Schreiblinien (gepunktet "......" oder durchgezogen "____") auf dem Bild einer Seite.

Arbeitet nur mit dem gerenderten Bild, geht also auch bei eingescannten Arbeitsblaettern.
finde(bild, dpi) -> Liste von Luecken in PDF-Punkten, von oben nach unten, je Luecke:
  {'linien': [[x0, x1, y], ...], 'im_satz': bool}
  im_satz = True : kurze Luecke in/an gedrucktem Text ("max. ...... Std.")
  im_satz = False: freie Schreiblinie(n); gleich lange Linien untereinander sind EINE Luecke
"""
import numpy as np

DPI = 200


def _komponenten(a):
    """Zusammenhaengende dunkle Flecken: Liste (x0, y0, x1, y1), Grenzen einschliesslich."""
    eltern, box = [], []

    def wurzel(i):
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]; i = eltern[i]
        return i

    vor = []
    for y in range(a.shape[0]):
        d = np.flatnonzero(np.diff(np.concatenate(([0], a[y].astype(np.int8), [0]))))
        jetzt, j = [], 0
        for s, e in zip(d[::2].tolist(), d[1::2].tolist()):          # dunkler Abschnitt [s, e)
            nr = None
            while j < len(vor) and vor[j][1] < s:
                j += 1
            k = j
            while k < len(vor) and vor[k][0] <= e:
                w = wurzel(vor[k][2])
                if nr is None:
                    nr = w
                elif w != nr:
                    eltern[w] = nr
                    b, c = box[nr], box[w]
                    box[nr] = [min(b[0], c[0]), min(b[1], c[1]), max(b[2], c[2]), max(b[3], c[3])]
                k += 1
            if nr is None:
                nr = len(eltern); eltern.append(nr); box.append([s, y, e - 1, y])
            else:
                b = box[nr]
                box[nr] = [min(b[0], s), b[1], max(b[2], e - 1), y]
            jetzt.append((s, e, nr))
        vor = jetzt
    return [tuple(box[i]) for i in range(len(eltern)) if eltern[i] == i]


def _punktketten(punkte):
    """Reihen aus mindestens 4 gleichmaessig verteilten Punkten auf einer Hoehe: [(x0, x1, y)]."""
    zeilen = {}
    for x, y in punkte:
        zeilen.setdefault(int(y) // 4, []).append((x, y))
    benutzt, ketten = set(), []
    for x, y in sorted(punkte):
        if (x, y) in benutzt:
            continue
        kette, abst = [(x, y)], None
        while True:
            lx, ly = kette[-1]
            weit = 20 if abst is None else 2.4 * abst                 # einzelne fehlende Punkte ueberspringen
            kand = [p for z in (-1, 0, 1) for p in zeilen.get(int(ly) // 4 + z, ())
                    if p not in benutzt and 4 <= p[0] - lx <= weit and abs(p[1] - ly) <= 2.5]
            if not kand:
                break
            n = min(kand)
            if abst and n[0] - lx < 0.6 * abst:                       # unregelmaessig -> kein Punktmuster
                break
            kette.append(n)
            dx = sorted(b[0] - a_[0] for a_, b in zip(kette, kette[1:]))
            abst = dx[len(dx) // 2]
        if len(kette) >= 4:
            dx = [b[0] - a_[0] for a_, b in zip(kette, kette[1:])]
            gut = sum(abs(d - abst) <= 0.3 * abst + 1 for d in dx)
            if gut >= 0.75 * len(dx):
                benutzt.update(kette)
                ys = sorted(p[1] for p in kette)
                ketten.append((kette[0][0] - 2, kette[-1][0] + 2, ys[len(ys) // 2]))
    return ketten


def finde(bild, dpi=DPI):
    a = np.asarray(bild.convert('L')) < 140
    k = dpi / 200
    komp = _komponenten(a)
    punkte = [((x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1 in komp
              if x1 - x0 < 8 * k and y1 - y0 < 8 * k and (x1 - x0 + 1) * (y1 - y0 + 1) >= 4]
    linien = [ln + (False,) for ln in _punktketten(punkte)]
    linien += [(x0, x1, (y0 + y1) / 2, True) for x0, y0, x1, y1 in komp if x1 - x0 > 100 * k and y1 - y0 <= 5 * k]
    schrift = [c for c in komp if 9 * k <= c[3] - c[1] <= 60 * k and c[2] - c[0] <= 90 * k]

    gut = []
    for x0, x1, y, voll in linien:
        oben = a[max(0, int(y - 15 * k)):max(1, int(y - 3 * k)), int(x0):int(x1) + 1]
        if oben.size == 0 or oben.mean() > 0.04:                      # Raster, Bild oder unterstrichener Text
            continue
        if voll:                                                      # Bruchstueck eines Rahmens / einer Trennlinie?
            h0, h1, r = max(0, int(y - 4 * k)), int(y + 4 * k) + 1, int(14 * k)
            enden = (a[h0:h1, max(0, int(x0) - r):int(x0)], a[h0:h1, int(x1) + 1:int(x1) + 1 + r],
                     a[int(y + 6 * k):int(y + 13 * k), int(x0):int(x1) + 1])
            if enden[0].any() or enden[1].any() or (enden[2].size and enden[2].mean() > 0.15):
                continue
        nah = [c for c in schrift if c[1] < y - 2 * k and c[3] > y - 24 * k
               and (-4 * k <= x0 - c[2] <= 60 * k or -4 * k <= c[0] - x1 <= 60 * k)]
        if nah or x1 - x0 > 60 * k:                                   # winzige Punktreihe ohne Text: Bildmuster
            gut.append((x0, x1, y, bool(nah)))
    gut.sort(key=lambda g: (g[2], g[0]))

    gruppen = []
    for x0, x1, y, satz in gut:
        if not satz:
            for g in gruppen:                                         # naechste Linie desselben Schreibfelds?
                if g['im_satz']:
                    continue
                lx0, lx1, ly = g['linien'][-1]
                hoehe = g['linien'][-1][2] - g['linien'][-2][2] if len(g['linien']) > 1 else None
                if (abs(lx0 - x0) < 18 * k and abs(lx1 - x1) < 18 * k and 20 * k < y - ly < 95 * k
                        and (hoehe is None or abs((y - ly) - hoehe) < 0.25 * hoehe)
                        and a[int(ly + 6 * k):int(y - 6 * k), int(x0) + 4:int(x1) - 4].mean() < 0.02):
                    g['linien'].append((x0, x1, y))
                    break
            else:
                gruppen.append({'linien': [(x0, x1, y)], 'im_satz': False})
        else:
            gruppen.append({'linien': [(x0, x1, y)], 'im_satz': True})
    f = 72 / dpi
    for g in gruppen:
        g['linien'] = [[round(v * f, 1) for v in ln] for ln in g['linien']]
    return gruppen
