"""Modifica le singole parole selezionate nell'editor visuale PDF."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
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
    nome_font: str = ""

    @property
    def grassetto(self) -> bool:
        return self.font_fallback in {"hebo", "hebi", "tibo", "tibi", "cobo", "cobi"}

    @property
    def corsivo(self) -> bool:
        return self.font_fallback in {"heit", "hebi", "tiit", "tibi", "coit", "cobi"}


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
    # Il flag "serif" è spesso impostato anche su font senza grazie: il nome ha la precedenza.
    nomi_sans = ("sans", "arial", "helvetica", "calibri", "verdana", "segoe", "tahoma", "roboto", "frutiger", "univers", "futura", "gothic")
    nomi_serif = ("times", "serif", "roman", "georgia", "garamond", "cambria", "book", "palatino", "minion")
    if any(parola in nome for parola in nomi_sans):
        serif = False
    elif any(parola in nome for parola in nomi_serif):
        serif = True
    else:
        serif = bool(flags & 4)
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


_CACHE_GLIFI: dict[tuple[int, int], bool] = {}
_CACHE_FONT: dict[str, pymupdf.Font] = {}


def _font_da_buffer(fontbuffer: bytes) -> pymupdf.Font:
    """Restituisce (e conserva) un oggetto Font per i byte di un font incorporato."""
    chiave = hashlib.md5(fontbuffer).hexdigest()
    if chiave not in _CACHE_FONT:
        _CACHE_FONT[chiave] = pymupdf.Font(fontbuffer=fontbuffer)
    return _CACHE_FONT[chiave]


def _glifo_visibile(font: pymupdf.Font, codice: int) -> bool:
    """Disegna il carattere in miniatura e controlla che lasci un segno sulla pagina."""
    chiave = (id(font), codice)
    if chiave not in _CACHE_GLIFI:
        visibile = False
        prova = pymupdf.open()
        try:
            pagina = prova.new_page(width=40, height=40)
            scrittore = pymupdf.TextWriter(pagina.rect)
            scrittore.append((8, 30), chr(codice), font=font, fontsize=24)
            scrittore.write_text(pagina)
            pixmap = pagina.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False)
            visibile = min(pixmap.samples) < 200
        except Exception:
            visibile = False
        finally:
            prova.close()
        _CACHE_GLIFI[chiave] = visibile
    return _CACHE_GLIFI[chiave]


def _font_ha_glifi(font: pymupdf.Font, testo: str) -> bool:
    """Vero se il font contiene davvero tutti i caratteri del testo.

    I font "subset" spesso dichiarano un carattere nella tabella cmap ma con il glifo vuoto:
    per questo oltre a has_glyph si controlla che il glifo disegni qualcosa.
    """
    for carattere in testo:
        if carattere.isspace():
            continue
        codice = ord(carattere)
        if not font.has_glyph(codice) or not _glifo_visibile(font, codice):
            return False
    return True


def _parole_da_riga(riga: dict) -> list[list[tuple[dict, dict]]]:
    """Divide una riga in parole: ogni parola è una lista di (carattere, span)."""
    parole: list[list[tuple[dict, dict]]] = []
    corrente: list[tuple[dict, dict]] = []
    for span in riga.get("spans", []):
        dimensione = float(span.get("size", 10.0)) or 10.0
        for carattere in span.get("chars", []):
            if carattere.get("c", "").isspace():
                if corrente:
                    parole.append(corrente)
                corrente = []
                continue
            if corrente:
                # Interrompe la parola anche senza spazio se c'è un salto evidente.
                precedente = pymupdf.Rect(corrente[-1][0]["bbox"])
                if pymupdf.Rect(carattere["bbox"]).x0 - precedente.x1 > dimensione * 0.6:
                    parole.append(corrente)
                    corrente = []
            corrente.append((carattere, span))
    if corrente:
        parole.append(corrente)
    return parole


def _rettangolo_parola(caratteri: list[tuple[dict, dict]], span: dict) -> pymupdf.Rect:
    rettangolo = pymupdf.Rect()
    for carattere, _ in caratteri:
        rettangolo |= pymupdf.Rect(carattere["bbox"])
    # Alcuni font (es. testo piccolo o font con metriche errate) danno box quasi vuoti:
    # in quel caso il box viene ricostruito da baseline e dimensione del carattere.
    dimensione = float(span.get("size", 10.0)) or 10.0
    origine_y = float(caratteri[0][0].get("origin", (0, rettangolo.y1))[1])
    if rettangolo.is_empty or rettangolo.height < dimensione * 0.5:
        x0 = min(float(c.get("origin", (rettangolo.x0, 0))[0]) for c, _ in caratteri)
        x1 = max(rettangolo.x1, x0 + dimensione * 0.3)
        rettangolo = pymupdf.Rect(x0, origine_y - dimensione * 0.8, x1, origine_y + dimensione * 0.25)
    if rettangolo.width < 1:
        rettangolo.x1 = rettangolo.x0 + max(1.0, dimensione * 0.3)
    return rettangolo


def parole_testo(doc: pymupdf.Document, indice_pagina: int) -> list[TestoPdf]:
    """Estrae le singole parole con coordinate, baseline e stile del font."""
    pagina = doc[indice_pagina]
    # Solo blocchi di testo; le immagini non servono e non devono alterare l'estrazione.
    flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    dati_testo = pagina.get_text("rawdict", flags=flags)

    selezioni: list[TestoPdf] = []
    font_cache: dict[str, tuple[str, bytes | None]] = {}
    misura_cache: dict[tuple[str, str], pymupdf.Font] = {}
    for blocco in dati_testo.get("blocks", []):
        if blocco.get("type", 0) != 0:
            continue
        for riga in blocco.get("lines", []):
            parole_riga = _parole_da_riga(riga)
            rettangoli = []
            for caratteri in parole_riga:
                conteggio: dict[int, int] = {}
                for _, span in caratteri:
                    conteggio[id(span)] = conteggio.get(id(span), 0) + 1
                span_stile = max((span for _, span in caratteri), key=lambda span: conteggio[id(span)])
                rettangoli.append((caratteri, span_stile, _rettangolo_parola(caratteri, span_stile)))

            for posizione, (caratteri, span_stile, rettangolo) in enumerate(rettangoli):
                testo_parola = "".join(carattere.get("c", "") for carattere, _ in caratteri)
                if not testo_parola.strip():
                    continue
                successive = [altro[2].x0 for altro in rettangoli[posizione + 1:] if altro[2].x0 > rettangolo.x1 - 0.25]
                bordo_destro = min(successive) if successive else rettangolo.x1
                direzione = riga.get("dir", span_stile.get("dir", (1.0, 0.0)))
                rotazione = int(round((-math.degrees(math.atan2(direzione[1], direzione[0]))) % 360))
                nome_font = span_stile.get("font", "")
                if nome_font not in font_cache:
                    font_cache[nome_font] = _font_risorsa(doc, pagina, span_stile)
                fontname, fontbuffer = font_cache[nome_font]
                fallback = _font_fallback(span_stile)
                origine = caratteri[0][0].get("origin", span_stile.get("origin", (rettangolo.x0, rettangolo.y1)))
                dimensione = float(span_stile.get("size", 10.0)) or 10.0

                chiave_misura = (nome_font, fallback)
                if chiave_misura not in misura_cache:
                    try:
                        misura_cache[chiave_misura] = (
                            _font_da_buffer(fontbuffer) if fontbuffer else pymupdf.Font(fontname=fallback)
                        )
                    except Exception:
                        misura_cache[chiave_misura] = pymupdf.Font(fontname=fallback)
                font_misura = misura_cache[chiave_misura]
                if fontbuffer and not _font_ha_glifi(font_misura, testo_parola):
                    font_misura = pymupdf.Font(fontname=fallback)
                larghezza_originale = font_misura.text_length(testo_parola, fontsize=dimensione)
                origine_x = float(origine[0])

                selezioni.append(TestoPdf(
                    rect=rettangolo,
                    testo=testo_parola,
                    dimensione=dimensione,
                    colore=_colore_rgb(int(span_stile.get("color", 0))),
                    origine=(origine_x, float(origine[1])),
                    fontname=fontname,
                    font_fallback=fallback,
                    fontbuffer=fontbuffer,
                    larghezza_massima=max(
                        rettangolo.width,
                        bordo_destro - origine_x - 0.5,
                        larghezza_originale + 0.2,
                    ),
                    rotazione=rotazione,
                    nome_font=re.sub(r"^[A-Z]{6}\+", "", nome_font),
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
        fontname = selezione.font_fallback
        fontbuffer_da_inserire = None
        if testo_nuovo.strip():
            font = None
            if selezione.fontbuffer:
                try:
                    font = _font_da_buffer(selezione.fontbuffer)
                except Exception:
                    font = None
            if font is not None and _font_ha_glifi(font, testo_nuovo):
                # Il font originale viene incorporato di nuovo come font a sé: riusare la risorsa
                # esistente (spesso un font CID) produce testo codificato male, non più
                # riconoscibile né modificabile.
                font_per_misura = font
                fontbuffer_da_inserire = selezione.fontbuffer
                fontname = "ME" + hashlib.md5(selezione.fontbuffer).hexdigest()[:10]
            else:
                font_per_misura = pymupdf.Font(fontname=fontname)

            larghezza = font_per_misura.text_length(testo_nuovo, fontsize=selezione.dimensione)
            if larghezza > selezione.larghezza_massima:
                raise ValueError(
                    "Il testo nuovo supera lo spazio disponibile prima della parola successiva. "
                    "Accorcialo per mantenere posizione, font e dimensione originali."
                )

        # L'area da cancellare viene ristretta un poco: i box dei caratteri vicini (lettere
        # adiacenti, righe sopra e sotto) spesso si toccano e verrebbero cancellati anch'essi.
        rect = pymupdf.Rect(selezione.rect)
        margine_x = min(0.6, rect.width * 0.08)
        margine_y = rect.height * 0.2
        area = pymupdf.Rect(rect.x0 + margine_x, rect.y0 + margine_y, rect.x1 - margine_x, rect.y1 - margine_y)
        pagina.add_redact_annot(area, fill=(1, 1, 1), cross_out=False)
        pagina.apply_redactions(images=0, graphics=0)
        if testo_nuovo:
            if fontbuffer_da_inserire is not None:
                try:
                    pagina.insert_font(fontname=fontname, fontbuffer=fontbuffer_da_inserire)
                except Exception:
                    fontname = selezione.font_fallback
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


FAMIGLIE_STANDARD = {"Helvetica": "he", "Times": "ti", "Courier": "co"}


@dataclass(frozen=True)
class StileTesto:
    """Stile del testo da aggiungere: font, dimensione, grassetto/corsivo e colore."""

    famiglia: str = "Helvetica"
    dimensione: float = 12.0
    grassetto: bool = False
    corsivo: bool = False
    colore: tuple[float, float, float] = (0.0, 0.0, 0.0)
    # Font incorporato preso da un testo del PDF (None = font standard della famiglia).
    fontbuffer: bytes | None = None
    nome_font: str = ""

    @property
    def font_standard(self) -> str:
        """Nome del font standard PDF equivalente (es. "hebo" = Helvetica grassetto)."""
        prefisso = FAMIGLIE_STANDARD.get(self.famiglia, "he")
        suffissi = {
            ("he", False, False): "lv", ("he", True, False): "bo", ("he", False, True): "it", ("he", True, True): "bi",
            ("ti", False, False): "ro", ("ti", True, False): "bo", ("ti", False, True): "it", ("ti", True, True): "bi",
            ("co", False, False): "ur", ("co", True, False): "bo", ("co", False, True): "it", ("co", True, True): "bi",
        }
        return prefisso + suffissi[(prefisso, self.grassetto, self.corsivo)]


def stile_da_testo(testo: TestoPdf) -> StileTesto:
    """Ricava lo stile di un testo esistente, per scrivere testo nuovo identico."""
    famiglie = {"he": "Helvetica", "ti": "Times", "co": "Courier"}
    return StileTesto(
        famiglia=famiglie.get(testo.font_fallback[:2], "Helvetica"),
        dimensione=round(testo.dimensione, 1),
        grassetto=testo.grassetto,
        corsivo=testo.corsivo,
        colore=testo.colore,
        fontbuffer=testo.fontbuffer,
        nome_font=testo.nome_font,
    )


def aggiungi_testo(
    doc: pymupdf.Document,
    indice_pagina: int,
    punto: tuple[float, float],
    testo: str,
    stile: StileTesto | None = None,
) -> tuple[pymupdf.Document, bool]:
    """Inserisce testo nel punto selezionato con lo stile scelto.

    Restituisce il nuovo documento e True se il font del PDF non conteneva tutti i
    caratteri ed è stato usato il font standard equivalente.
    """
    stile = stile or StileTesto()
    copia = _copia_documento(doc)
    try:
        usato_standard = False
        if testo.strip():
            pagina = copia[indice_pagina]
            fontname = stile.font_standard
            if stile.fontbuffer:
                try:
                    font = _font_da_buffer(stile.fontbuffer)
                except Exception:
                    font = None
                if font is not None and _font_ha_glifi(font, testo):
                    nome = "ME" + hashlib.md5(stile.fontbuffer).hexdigest()[:10]
                    try:
                        pagina.insert_font(fontname=nome, fontbuffer=stile.fontbuffer)
                        fontname = nome
                    except Exception:
                        usato_standard = True
                else:
                    usato_standard = True
            pagina.insert_text(
                pymupdf.Point(*punto),
                testo,
                fontname=fontname,
                fontsize=stile.dimensione,
                color=stile.colore,
                overlay=True,
            )
        return copia, usato_standard
    except Exception:
        copia.close()
        raise
