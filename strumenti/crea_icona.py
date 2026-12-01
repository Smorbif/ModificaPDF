"""Genera assets/icona.ico e assets/icona.png in stile Windows 11.

Riquadro arrotondato con sfumatura blu, documento bianco con angolo piegato e
una matita: resta riconoscibile anche a 16×16 pixel.
"""

from pathlib import Path
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

LATO = 1024
CARTELLA = Path(__file__).resolve().parent.parent / "assets"


def _sfumatura(lato: int, alto: tuple[int, int, int], basso: tuple[int, int, int]) -> Image.Image:
    """Sfumatura diagonale da alto-sinistra a basso-destra."""
    piccola = Image.new("RGB", (2, 2))
    medio = tuple((a + b) // 2 for a, b in zip(alto, basso))
    piccola.putdata([alto, medio, medio, basso])
    return piccola.resize((lato, lato), Image.BILINEAR)


def disegna() -> Image.Image:
    img = Image.new("RGBA", (LATO, LATO), (0, 0, 0, 0))

    # Riquadro di fondo arrotondato con sfumatura e leggera ombra.
    margine, raggio = 64, 210
    maschera = Image.new("L", (LATO, LATO), 0)
    ImageDraw.Draw(maschera).rounded_rectangle([margine, margine, LATO - margine, LATO - margine], radius=raggio, fill=255)
    ombra = Image.new("RGBA", (LATO, LATO), (8, 30, 80, 0))
    ombra.putalpha(maschera.point(lambda v: v * 70 // 255).filter(ImageFilter.GaussianBlur(28)))
    img.alpha_composite(ombra, (0, 18))
    fondo = _sfumatura(LATO, (64, 156, 255), (40, 72, 214)).convert("RGBA")
    fondo.putalpha(maschera)
    img.alpha_composite(fondo)
    # Riflesso chiaro nella metà superiore.
    riflesso = Image.new("L", (LATO, LATO), 0)
    ImageDraw.Draw(riflesso).ellipse([-300, -700, LATO + 300, 470], fill=40)
    riflesso = ImageChops.multiply(riflesso, maschera)
    bianco = Image.new("RGBA", (LATO, LATO), (255, 255, 255, 0))
    bianco.putalpha(riflesso)
    img.alpha_composite(bianco)

    d = ImageDraw.Draw(img)

    # Documento bianco con angolo piegato e ombra morbida.
    x0, y0, x1, y1, piega = 300, 210, 690, 800, 130
    pagina = [(x0, y0), (x1 - piega, y0), (x1, y0 + piega), (x1, y1), (x0, y1)]
    ombra_pagina = Image.new("L", (LATO, LATO), 0)
    ImageDraw.Draw(ombra_pagina).polygon([(x + 10, y + 22) for x, y in pagina], fill=110)
    strato = Image.new("RGBA", (LATO, LATO), (10, 30, 90, 0))
    strato.putalpha(ombra_pagina.filter(ImageFilter.GaussianBlur(18)))
    img.alpha_composite(strato)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, y0, x1, y1], radius=36, fill=(255, 255, 255, 255))
    # Taglio dell'angolo e piega.
    d.polygon([(x1 - piega, y0 - 2), (x1 + 2, y0 - 2), (x1 + 2, y0 + piega)], fill=(0, 0, 0, 0))
    img_alpha = img.getchannel("A")
    fondo_angolo = fondo.crop((0, 0, LATO, LATO))
    angolo = Image.new("L", (LATO, LATO), 0)
    ImageDraw.Draw(angolo).polygon([(x1 - piega, y0 - 2), (x1 + 2, y0 - 2), (x1 + 2, y0 + piega)], fill=255)
    img.paste(fondo_angolo, (0, 0), angolo)
    img.putalpha(ImageChops.lighter(img_alpha, ImageChops.multiply(angolo, maschera)))
    d = ImageDraw.Draw(img)
    d.polygon([(x1 - piega, y0), (x1 - piega, y0 + piega - 24), (x1 - piega + 24, y0 + piega), (x1, y0 + piega)],
              fill=(201, 220, 255, 255))

    # Righe di testo.
    for i, lunghezza in enumerate((250, 300, 220, 280)):
        y = 400 + i * 80
        d.rounded_rectangle([x0 + 60, y, x0 + 60 + lunghezza, y + 34], radius=17, fill=(196, 212, 240, 255))

    # Matita arancione in diagonale, in basso a destra.
    matita = Image.new("RGBA", (LATO, LATO), (0, 0, 0, 0))
    m = ImageDraw.Draw(matita)
    cx, larghezza, inizio, fine = 512, 112, 150, 640
    m.rounded_rectangle([cx - larghezza // 2, inizio, cx + larghezza // 2, fine], radius=26, fill=(255, 166, 43, 255))
    m.rectangle([cx - larghezza // 2, inizio + 70, cx + larghezza // 2, inizio + 100], fill=(230, 120, 20, 255))
    m.rounded_rectangle([cx - larghezza // 2, inizio - 20, cx + larghezza // 2, inizio + 70], radius=26,
                        fill=(255, 120, 140, 255))
    m.polygon([(cx - larghezza // 2, fine), (cx + larghezza // 2, fine), (cx, fine + 140)], fill=(255, 224, 178, 255))
    m.polygon([(cx - 26, fine + 82), (cx + 26, fine + 82), (cx, fine + 140)], fill=(40, 44, 60, 255))
    matita = matita.rotate(-38, resample=Image.BICUBIC, center=(cx, 512))
    ombra_matita = Image.new("RGBA", (LATO, LATO), (10, 30, 90, 0))
    ombra_matita.putalpha(matita.getchannel("A").point(lambda v: v * 90 // 255).filter(ImageFilter.GaussianBlur(14)))
    img.alpha_composite(ombra_matita, (196, 120))
    img.alpha_composite(matita, (180, 100))

    # Ritaglia tutto entro il riquadro arrotondato.
    img.putalpha(ImageChops.multiply(img.getchannel("A"), ImageChops.lighter(maschera, Image.new("L", (LATO, LATO), 0))))
    return img


def main() -> None:
    CARTELLA.mkdir(exist_ok=True)
    img = disegna()
    img.resize((256, 256), Image.LANCZOS).save(CARTELLA / "icona.png")
    img.save(CARTELLA / "icona.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64),
                                             (128, 128), (256, 256)])
    print("Icona creata in", CARTELLA)


if __name__ == "__main__":
    main()
