"""Genera assets/icona.ico e assets/icona.png (pagina PDF con matita)."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LATO = 1024
CARTELLA = Path(__file__).resolve().parent.parent / "assets"


def _font(dimensione: int) -> ImageFont.ImageFont:
    for nome in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nome, dimensione)
        except OSError:
            continue
    return ImageFont.load_default(dimensione)


def disegna() -> Image.Image:
    img = Image.new("RGBA", (LATO, LATO), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Ombra leggera e pagina con angolo piegato.
    x0, y0, x1, y1, piega = 190, 70, 790, 950, 170
    pagina = [(x0, y0), (x1 - piega, y0), (x1, y0 + piega), (x1, y1), (x0, y1)]
    ombra = [(x + 18, y + 22) for x, y in pagina]
    d.polygon(ombra, fill=(0, 0, 0, 60))
    d.polygon(pagina, fill=(255, 255, 255, 255), outline=(170, 178, 190, 255))
    d.line(pagina + [pagina[0]], fill=(150, 158, 170, 255), width=14, joint="curve")
    d.polygon([(x1 - piega, y0), (x1 - piega, y0 + piega), (x1, y0 + piega)], fill=(214, 220, 229, 255))
    d.line([(x1 - piega, y0), (x1 - piega, y0 + piega), (x1, y0 + piega)], fill=(150, 158, 170, 255), width=14)

    # Righe di testo.
    for i, lunghezza in enumerate((420, 360, 440, 300)):
        y = 300 + i * 85
        d.rounded_rectangle([x0 + 70, y, x0 + 70 + lunghezza, y + 30], radius=15, fill=(196, 203, 214, 255))

    # Fascia rossa "PDF".
    d.rounded_rectangle([110, 640, 640, 860], radius=48, fill=(214, 40, 40, 255))
    testo = "PDF"
    font = _font(170)
    riquadro = d.textbbox((0, 0), testo, font=font)
    larghezza, altezza = riquadro[2] - riquadro[0], riquadro[3] - riquadro[1]
    d.text((375 - larghezza / 2 - riquadro[0], 750 - altezza / 2 - riquadro[1]), testo, font=font, fill="white")

    # Matita blu in diagonale.
    matita = Image.new("RGBA", (LATO, LATO), (0, 0, 0, 0))
    m = ImageDraw.Draw(matita)
    cx, lung, larg = LATO // 2, 620, 120
    m.rounded_rectangle([cx - larg // 2, 120, cx + larg // 2, 120 + lung], radius=24, fill=(22, 135, 255, 255))
    m.rectangle([cx - larg // 2, 120 + lung - 90, cx + larg // 2, 120 + lung], fill=(11, 92, 194, 255))
    m.rounded_rectangle([cx - larg // 2, 100, cx + larg // 2, 190], radius=24, fill=(240, 150, 160, 255))
    punta = 120 + lung
    m.polygon([(cx - larg // 2, punta), (cx + larg // 2, punta), (cx, punta + 150)], fill=(244, 214, 160, 255))
    m.polygon([(cx - 22, punta + 100), (cx + 22, punta + 100), (cx, punta + 150)], fill=(40, 44, 52, 255))
    matita = matita.rotate(-40, resample=Image.BICUBIC, center=(cx, LATO // 2))
    img.alpha_composite(matita, (150, -40))
    return img


def main() -> None:
    CARTELLA.mkdir(exist_ok=True)
    img = disegna()
    img.resize((256, 256), Image.LANCZOS).save(CARTELLA / "icona.png")
    img.save(CARTELLA / "icona.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Icona creata in", CARTELLA)


if __name__ == "__main__":
    main()
