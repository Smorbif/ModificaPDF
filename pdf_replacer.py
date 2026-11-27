"""Modifica le singole parole selezionate nell'editor visuale PDF."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

import pymupdf


@dataclass(frozen=True)
class TestoPdf:
    rect: pymupdf.Rect
    testo: str
    dimensione: float
    colore: tuple[float, float, float]
    origine: tuple[float, float]
    fontname: str
    font_fallback: str
    fontbuffer: bytes | None
    larghezza_massima: float
    rotazione: int


def _colore_rgb(valore: int) -> tuple[float, float, float]:
    return (
        ((valore >> 16) & 255) / 255,
        ((valore >> 8) & 255) / 255,
        (valore & 255) / 255,
    )


def _normalizza_font(nome: str) -> str:
    nome = re.sub(r"^[A-Z]{6}\+", "", nome)
    return re.sub(r"[^a-z0-9]", "", nome.casefold())


def _font_fallback(span: dict) -> str:
    nome = span.get("font", "").casefold()
    flags = int(span.get("flags", 0))
    grassetto = bool(flags & 16) or any(parola in nome for parola in ("bold", "demi", "heavy"))
    # Nei flag PyMuPDF: 2 = corsivo, 4 = serif, 8 = monospazio, 16 = grassetto.
    corsivo = bool(flags & 2) or any(parola in nome for parola in ("italic", "oblique"))
    monospazio = bool(flags & 8) or "courier" in nome or "mono" in nome
    serif = bool(flags & 4) or "times" in nome or "serif" in nome
    if monospazio:
        famiglia = "co"
    elif serif:
        famiglia = "ti"
    else:
        famiglia = "he"
    nomi = {
        ("he", False, False): "helv",
        ("he", True, False): "hebo",
        ("he", False, True): "heit",
        ("he", True, True): "hebi",
        ("ti", False, False): "tiro",
        ("ti", True, False): "tibo",
        ("ti", False, True): "tiit",
        ("ti", True, True): "tibi",
        ("co", False, False): "cour",
        ("co", True, False): "cobo",
        ("co", False, True): "coit",
        ("co", True, True): "cobi",
    }
    return nomi[(famiglia, grassetto, corsivo)]


def _font_risorsa(doc: pymupdf.Document, pagina: pymupdf.Page, span: dict) -> tuple[str, bytes | None]:
    nome_estratto = _normalizza_font(span.get("font", ""))
    for font in pagina.get_fonts(full=True):
        xref, _, _, nome_base, nome_risorsa = font[:5]
        if not nome_estratto or _normalizza_font(nome_base) != nome_estratto:
            continue
        fontbuffer = None
        if xref:
            try:
                _, _, _, fontbuffer = doc.extract_font(xref)
            except Exception:
                fontbuffer = None
        return f"/{nome_risorsa}", fontbuffer or None
    return _font_fallback(span), None


def parole_testo(doc: pymupdf.Document, indice_pagina: int) -> list[TestoPdf]:
    """Estrae le singole parole con coordinate, baseline e stile del font."""
    pagina = doc[indice_pagina]
    dati_testo = pagina.get_text("rawdict")
    righe: dict[tuple[int, int], dict] = {}
    for indice_blocco, blocco in enumerate(dati_testo.get("blocks", [])):
        for indice_riga, riga in enumerate(blocco.get("lines", [])):
            righe[(indice_blocco, indice_riga)] = riga

    parole = []
    for parola in pagina.get_text("words"):
        x0, y0, x1, y1, testo, indice_blocco, indice_riga, _ = parola[:8]
        parole.append({
            "rect": pymupdf.Rect(x0, y0, x1, y1),
            "testo": testo,
            "chiave_riga": (indice_blocco, indice_riga),
        })

    selezioni: list[TestoPdf] = []
    font_cache: dict[str, tuple[str, bytes | None]] = {}
    for parola in parole:
        riga = righe.get(parola["chiave_riga"])
        if riga is None:
            continue
        rettangolo = parola["rect"]
        span_stile = None
        area_migliore = 0.0
        for span in riga.get("spans", []):
            intersezione = rettangolo & pymupdf.Rect(span["bbox"])
            if intersezione.get_area() > area_migliore:
                span_stile = span
                area_migliore = intersezione.get_area()
        if span_stile is None:
            continue

        parole_successive = [
            altra["rect"].x0
            for altra in parole
            if altra["chiave_riga"] == parola["chiave_riga"]
            and altra["rect"].x0 > rettangolo.x1 - 0.25
        ]
        bordo_destro = min(parole_successive) if parole_successive else rettangolo.x1
        direzione = span_stile.get("dir", (1.0, 0.0))
        rotazione = int(round((-math.degrees(math.atan2(direzione[1], direzione[0]))) % 360))
        nome_font = span_stile.get("font", "")
        if nome_font not in font_cache:
            font_cache[nome_font] = _font_risorsa(doc, pagina, span_stile)
        fontname, fontbuffer = font_cache[nome_font]
        fallback = _font_fallback(span_stile)
        origine_span = span_stile.get("origin", (rettangolo.x0, rettangolo.y1))
        for carattere in span_stile.get("chars", []):
            if (pymupdf.Rect(carattere["bbox"]) & rettangolo).get_area() > 0:
                origine_span = carattere.get("origin", origine_span)
                break
        testo_parola = parola["testo"]
        dimensione = float(span_stile.get("size", 10.0))
        try:
            font_misura = pymupdf.Font(fontbuffer=fontbuffer) if fontbuffer else pymupdf.Font(fontname=fallback)
            if fontbuffer and not all(font_misura.has_glyph(ord(carattere)) for carattere in testo_parola):
                font_misura = pymupdf.Font(fontname=fallback)
        except Exception:
            font_misura = pymupdf.Font(fontname=fallback)
        larghezza_originale = font_misura.text_length(testo_parola, fontsize=dimensione)
        origine_x = float(origine_span[0])

        selezioni.append(TestoPdf(
            rect=rettangolo,
            testo=testo_parola,
            dimensione=dimensione,
            colore=_colore_rgb(int(span_stile.get("color", 0))),
            origine=(origine_x, float(origine_span[1])),
            fontname=fontname,
            font_fallback=fallback,
            fontbuffer=fontbuffer,
            larghezza_massima=max(
                rettangolo.width,
                bordo_destro - origine_x - 0.5,
                larghezza_originale + 0.2,
            ),
            rotazione=rotazione,
        ))
    return selezioni


def _copia_documento(doc: pymupdf.Document) -> pymupdf.Document:
    return pymupdf.open(stream=doc.tobytes(), filetype="pdf")


def modifica_testo(
    doc: pymupdf.Document,
    indice_pagina: int,
    selezione: TestoPdf,
    testo_nuovo: str,
) -> pymupdf.Document:
    """Sostituisce una parola mantenendo baseline, dimensione e font originali."""
    if "\n" in testo_nuovo or "\r" in testo_nuovo:
        raise ValueError("Modifica una parola alla volta; il testo deve stare su una sola riga.")
    if selezione.rotazione not in {0, 90, 180, 270}:
        raise ValueError("Questo testo usa una rotazione non supportata.")

    copia = _copia_documento(doc)
    try:
        if testo_nuovo == selezione.testo:
            return copia
        pagina = copia[indice_pagina]
        fontname = selezione.fontname
        if testo_nuovo.strip():
            font = None
            if selezione.fontbuffer:
                try:
                    font = pymupdf.Font(fontbuffer=selezione.fontbuffer)
                except Exception:
                    font = None
            if font is not None and all(font.has_glyph(ord(carattere)) for carattere in testo_nuovo):
                font_per_misura = font
            else:
                fontname = selezione.font_fallback
                font_per_misura = pymupdf.Font(fontname=fontname)

            larghezza = font_per_misura.text_length(testo_nuovo, fontsize=selezione.dimensione)
            if larghezza > selezione.larghezza_massima:
                raise ValueError(
                    "Il testo nuovo supera lo spazio disponibile prima della parola successiva. "
                    "Accorcialo per mantenere posizione, font e dimensione originali."
                )

        pagina.add_redact_annot(selezione.rect, fill=(1, 1, 1), cross_out=False)
        pagina.apply_redactions(images=0, graphics=0)
        if testo_nuovo:
            pagina.insert_text(
                pymupdf.Point(*selezione.origine),
                testo_nuovo,
                fontname=fontname,
                fontsize=selezione.dimensione,
                color=selezione.colore,
                rotate=selezione.rotazione,
                overlay=True,
            )
        return copia
    except Exception:
        copia.close()
        raise


def aggiungi_testo(
    doc: pymupdf.Document,
    indice_pagina: int,
    punto: tuple[float, float],
    testo: str,
) -> pymupdf.Document:
    """Inserisce testo nel punto selezionato della pagina."""
    copia = _copia_documento(doc)
    try:
        if testo.strip():
            copia[indice_pagina].insert_text(
                pymupdf.Point(*punto),
                testo,
                fontname="helv",
                fontsize=12,
                color=(0, 0, 0),
                overlay=True,
            )
        return copia
    except Exception:
        copia.close()
        raise
