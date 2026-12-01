"""Icone a linee sottili per la barra degli strumenti, disegnate con Pillow.

Le icone vengono disegnate in grande e poi ridotte, così restano nitide a ogni
dimensione (anche su schermi ad alta risoluzione) senza file immagine esterni.
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

# Le coordinate sono su una griglia 64×64; il disegno avviene a 4× e poi viene ridotto.
_GRIGLIA = 64
_SOVRA = 4


def _punti(punti, scala):
    return [(x * scala, y * scala) for x, y in punti]


def _linee(d: ImageDraw.ImageDraw, punti, colore, spessore, scala, chiusa=False):
    punti = _punti(punti, scala)
    if chiusa:
        punti = punti + [punti[0]]
    d.line(punti, fill=colore, width=spessore, joint="curve")
    raggio = spessore / 2
    for x, y in punti:
        d.ellipse([x - raggio, y - raggio, x + raggio, y + raggio], fill=colore)


def _rettangolo(d, x0, y0, x1, y1, colore, spessore, scala, raggio=6):
    d.rounded_rectangle([x0 * scala, y0 * scala, x1 * scala, y1 * scala], radius=raggio * scala,
                        outline=colore, width=spessore)


def _lente(d, colore, spessore, scala):
    d.ellipse([10 * scala, 10 * scala, 42 * scala, 42 * scala], outline=colore, width=spessore)
    _linee(d, [(38, 38), (54, 54)], colore, spessore, scala)


def _disegna(nome: str, d: ImageDraw.ImageDraw, colore, spessore: int, scala: int) -> None:
    if nome == "apri":
        _linee(d, [(6, 50), (6, 14), (24, 14), (30, 20), (52, 20), (52, 28)], colore, spessore, scala)
        _linee(d, [(6, 50), (16, 28), (60, 28), (50, 50)], colore, spessore, scala, chiusa=True)
    elif nome == "salva":
        _rettangolo(d, 8, 8, 56, 56, colore, spessore, scala, raggio=7)
        _linee(d, [(20, 8), (20, 22), (42, 22), (42, 8)], colore, spessore, scala)
        _rettangolo(d, 18, 34, 46, 56, colore, spessore, scala, raggio=3)
    elif nome == "stampa":
        _linee(d, [(18, 22), (18, 8), (46, 8), (46, 22)], colore, spessore, scala)
        _linee(d, [(16, 46), (8, 46), (8, 26), (12, 22), (52, 22), (56, 26), (56, 46), (48, 46)], colore, spessore, scala)
        _linee(d, [(18, 36), (46, 36), (46, 56), (18, 56)], colore, spessore, scala, chiusa=True)
    elif nome == "modifica":
        angolo = math.radians(-45)
        cos, sin = math.cos(angolo), math.sin(angolo)

        def ruota(x, y):  # matita orizzontale ruotata di 45°, centrata
            x, y = x - 32, y - 32
            return (32 + x * cos - y * sin, 32 + x * sin + y * cos)

        corpo = [ruota(x, y) for x, y in [(16, 25), (56, 25), (56, 39), (16, 39)]]
        punta = [ruota(x, y) for x, y in [(16, 25), (4, 32), (16, 39)]]
        _linee(d, corpo, colore, spessore, scala, chiusa=True)
        _linee(d, punta, colore, spessore, scala)
        _linee(d, [ruota(47, 25), ruota(47, 39)], colore, spessore, scala)
    elif nome == "aggiungi":
        _linee(d, [(6, 12), (38, 12)], colore, spessore, scala)
        _linee(d, [(22, 12), (22, 54)], colore, spessore, scala)
        _linee(d, [(48, 30), (48, 56)], colore, spessore, scala)
        _linee(d, [(35, 43), (61, 43)], colore, spessore, scala)
    elif nome == "zoom_piu":
        _lente(d, colore, spessore, scala)
        _linee(d, [(26, 18), (26, 34)], colore, spessore, scala)
        _linee(d, [(18, 26), (34, 26)], colore, spessore, scala)
    elif nome == "zoom_meno":
        _lente(d, colore, spessore, scala)
        _linee(d, [(18, 26), (34, 26)], colore, spessore, scala)
    elif nome == "adatta":
        for punti in ([(8, 22), (8, 8), (22, 8)], [(42, 8), (56, 8), (56, 22)],
                      [(56, 42), (56, 56), (42, 56)], [(22, 56), (8, 56), (8, 42)]):
            _linee(d, punti, colore, spessore, scala)
    elif nome == "altro":
        for x in (14, 32, 50):
            r = 4.5
            d.ellipse([(x - r) * scala, (32 - r) * scala, (x + r) * scala, (32 + r) * scala], fill=colore)
    elif nome == "copia_stile":
        # Contagocce: preleva lo stile da un testo.
        _linee(d, [(40, 10), (54, 24)], colore, spessore, scala)
        _linee(d, [(36, 16), (48, 28), (20, 56), (8, 56), (8, 44)], colore, spessore, scala, chiusa=True)
    elif nome in ("annulla", "ripeti"):
        # Freccia curva: verso sinistra per annullare, specchiata per ripetere.
        def x(v):
            return v if nome == "annulla" else 64 - v

        punti = []
        for i in range(0, 181, 15):
            a = math.radians(-90 + i)
            punti.append((x(34 + 18 * math.cos(a)), 34 + 14 * math.sin(a)))
        punti = [(x(12), 20)] + punti + [(x(22), 48)]
        _linee(d, punti, colore, spessore, scala)
        _linee(d, [(x(22), 10), (x(12), 20), (x(22), 30)], colore, spessore, scala)
    elif nome == "unisci":
        # Due pagine sovrapposte con un «+»: unire più PDF.
        _rettangolo(d, 8, 6, 38, 42, colore, spessore, scala, raggio=4)
        d.rounded_rectangle([24 * scala, 20 * scala, 56 * scala, 58 * scala], radius=4 * scala,
                            fill=(250, 250, 250, 255), outline=colore, width=spessore)
        _linee(d, [(40, 31), (40, 47)], colore, spessore, scala)
        _linee(d, [(32, 39), (48, 39)], colore, spessore, scala)
    elif nome == "su":
        _linee(d, [(16, 38), (32, 22), (48, 38)], colore, spessore, scala)
    elif nome == "giu":
        _linee(d, [(16, 26), (32, 42), (48, 26)], colore, spessore, scala)
    elif nome == "rimuovi":
        _linee(d, [(18, 18), (46, 46)], colore, spessore, scala)
        _linee(d, [(46, 18), (18, 46)], colore, spessore, scala)
    elif nome == "elimina":
        _linee(d, [(8, 16), (56, 16)], colore, spessore, scala)
        _linee(d, [(24, 16), (24, 8), (40, 8), (40, 16)], colore, spessore, scala)
        _linee(d, [(14, 16), (18, 56), (46, 56), (50, 16)], colore, spessore, scala)
        _linee(d, [(27, 26), (27, 46)], colore, spessore, scala)
        _linee(d, [(37, 26), (37, 46)], colore, spessore, scala)
    elif nome == "firma":
        # Firma a mano su una riga.
        punti = []
        for i in range(0, 41):
            t = i / 40
            x = 8 + t * 46
            y = 30 - 14 * math.sin(t * math.pi * 3) * (1 - t * 0.5)
            punti.append((x, y))
        _linee(d, punti, colore, spessore, scala)
        _linee(d, [(6, 52), (58, 52)], colore, spessore, scala)
    elif nome == "colore":
        d.ellipse([8 * scala, 8 * scala, 56 * scala, 56 * scala], outline=colore, width=spessore)
    else:
        raise ValueError(f"Icona sconosciuta: {nome}")


NOMI = ("apri", "salva", "stampa", "modifica", "aggiungi", "zoom_piu", "zoom_meno", "adatta", "altro", "copia_stile", "annulla", "ripeti", "unisci", "su", "giu", "rimuovi", "elimina", "firma")


def crea_icona(nome: str, lato: int, colore: str = "#1f2328", spessore_px: float = 1.6) -> Image.Image:
    """Restituisce l'icona `nome` come immagine RGBA quadrata di `lato` pixel."""
    grande = lato * _SOVRA
    scala = grande / _GRIGLIA
    immagine = Image.new("RGBA", (grande, grande), (0, 0, 0, 0))
    d = ImageDraw.Draw(immagine)
    spessore = max(1, round(spessore_px * _SOVRA))
    _disegna(nome, d, colore, spessore, scala)
    return immagine.resize((lato, lato), Image.LANCZOS)
