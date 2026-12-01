"""Modifica le singole parole selezionate nell'editor visuale PDF."""

from __future__ import annotations

from dataclasses import dataclass
import difflib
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


def _font_risorsa(
    doc: pymupdf.Document, pagina: pymupdf.Page, span: dict, testo: str = ""
) -> tuple[str, bytes | None]:
    """Trova il font incorporato usato da uno span.

    Più font possono avere lo stesso nome (es. l'originale ridotto alle sole lettere usate e
    una copia completa aggiunta da una modifica): si preferisce quello che contiene davvero
    tutte le lettere di `testo`.
    """
    nome_estratto = _normalizza_font(span.get("font", ""))
    candidati: list[tuple[str, bytes | None]] = []
    visti: set[int] = set()
    for font in pagina.get_fonts(full=True):
        xref, _, _, nome_base, nome_risorsa = font[:5]
        if not nome_estratto or _normalizza_font(nome_base) != nome_estratto or xref in visti:
            continue
        visti.add(xref)
        fontbuffer = None
        if xref:
            try:
                _, _, _, fontbuffer = doc.extract_font(xref)
            except Exception:
                fontbuffer = None
        candidati.append((f"/{nome_risorsa}", fontbuffer or None))
    if not candidati:
        return _font_fallback(span), None
    if testo.strip() and len(candidati) > 1:
        for candidato in candidati:
            if candidato[1]:
                try:
                    if _font_ha_glifi(_font_da_buffer(candidato[1]), testo):
                        return candidato
                except Exception:
                    continue
    return candidati[0]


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
    font_cache: dict[tuple[str, str], tuple[str, bytes | None]] = {}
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
                testo_span = "".join(c.get("c", "") for c in span_stile.get("chars", []))
                if (nome_font, testo_span) not in font_cache:
                    font_cache[(nome_font, testo_span)] = _font_risorsa(doc, pagina, span_stile, testo_span)
                fontname, fontbuffer = font_cache[(nome_font, testo_span)]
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


# ---------------------------------------------------------------------------- modifica di righe intere


@dataclass(frozen=True)
class StileCarattere:
    """Stile di un tratto di riga: font (incorporato o standard), dimensione e colore."""

    fontbuffer: bytes | None
    font_fallback: str
    dimensione: float
    colore: tuple[float, float, float]
    nome_font: str


@dataclass(frozen=True)
class CarattereRiga:
    c: str
    x: float  # origine (baseline) del carattere
    y: float
    avanzamento: float  # distanza dal carattere successivo nel PDF originale
    stile: int  # indice in RigaPdf.stili
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True)
class RigaPdf:
    """Una riga di testo orizzontale, con posizione e stile di ogni carattere."""

    rect: pymupdf.Rect
    testo: str
    caratteri: tuple[CarattereRiga, ...]
    stili: tuple[StileCarattere, ...]
    limite_destro: float

    def indice_vicino(self, x: float) -> int:
        """Posizione del cursore (0…len) più vicina alla coordinata x."""
        for indice, carattere in enumerate(self.caratteri):
            if x < (carattere.bbox[0] + carattere.bbox[2]) / 2:
                return indice
        return len(self.caratteri)


_CACHE_FONT_STANDARD: dict[str, pymupdf.Font] = {}


def _font_standard(nome: str) -> pymupdf.Font:
    if nome not in _CACHE_FONT_STANDARD:
        _CACHE_FONT_STANDARD[nome] = pymupdf.Font(fontname=nome)
    return _CACHE_FONT_STANDARD[nome]


def _font_stile(stile: StileCarattere) -> pymupdf.Font | None:
    if not stile.fontbuffer:
        return None
    try:
        return _font_da_buffer(stile.fontbuffer)
    except Exception:
        return None


def righe_testo(doc: pymupdf.Document, indice_pagina: int) -> list[RigaPdf]:
    """Estrae le righe di testo orizzontali della pagina, carattere per carattere."""
    pagina = doc[indice_pagina]
    flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    dati = pagina.get_text("rawdict", flags=flags)
    limite_destro = pagina.rect.x1 - 12
    font_cache: dict[tuple[str, str], tuple[str, bytes | None]] = {}
    righe: list[RigaPdf] = []
    for blocco in dati.get("blocks", []):
        if blocco.get("type", 0) != 0:
            continue
        for riga in blocco.get("lines", []):
            direzione = riga.get("dir", (1.0, 0.0))
            if abs(direzione[1]) > 0.01 or direzione[0] <= 0:
                continue  # solo testo orizzontale
            stili: list[StileCarattere] = []
            indici_stile: dict[tuple, int] = {}
            grezzi: list[tuple[dict, int, dict]] = []
            for span in riga.get("spans", []):
                nome = span.get("font", "")
                testo_span = "".join(c.get("c", "") for c in span.get("chars", []))
                chiave_font = (nome, testo_span)
                if chiave_font not in font_cache:
                    font_cache[chiave_font] = _font_risorsa(doc, pagina, span, testo_span)
                _, fontbuffer = font_cache[chiave_font]
                chiave = (nome, round(float(span.get("size", 10.0)), 2), int(span.get("color", 0)), fontbuffer)
                if chiave not in indici_stile:
                    indici_stile[chiave] = len(stili)
                    stili.append(StileCarattere(
                        fontbuffer=fontbuffer,
                        font_fallback=_font_fallback(span),
                        dimensione=float(span.get("size", 10.0)) or 10.0,
                        colore=_colore_rgb(int(span.get("color", 0))),
                        nome_font=re.sub(r"^[A-Z]{6}\+", "", nome),
                    ))
                for carattere in span.get("chars", []):
                    grezzi.append((carattere, indici_stile[chiave], span))
            if not grezzi or not "".join(c["c"] for c, _, _ in grezzi).strip():
                continue

            caratteri: list[CarattereRiga] = []
            for posizione, (carattere, indice_stile, span) in enumerate(grezzi):
                x, y = (float(v) for v in carattere.get("origin", carattere["bbox"][:2]))
                bbox = tuple(float(v) for v in carattere["bbox"])
                stile = stili[indice_stile]
                if posizione + 1 < len(grezzi):
                    avanzamento = float(grezzi[posizione + 1][0]["origin"][0]) - x
                else:
                    avanzamento = -1.0
                if avanzamento <= 0:
                    font = _font_stile(stile) or _font_standard(stile.font_fallback)
                    try:
                        avanzamento = font.text_length(carattere["c"], fontsize=stile.dimensione)
                    except Exception:
                        avanzamento = bbox[2] - bbox[0]
                caratteri.append(CarattereRiga(carattere["c"], x, y, avanzamento, indice_stile, bbox))

            rect = pymupdf.Rect()
            for carattere in caratteri:
                rect |= pymupdf.Rect(carattere.bbox)
            dimensione = max(s.dimensione for s in stili)
            if rect.height < dimensione * 0.5:
                base = caratteri[0].y
                rect = pymupdf.Rect(rect.x0, base - dimensione * 0.8, rect.x1, base + dimensione * 0.25)
            righe.append(RigaPdf(
                rect=rect,
                testo="".join(c.c for c in caratteri),
                caratteri=tuple(caratteri),
                stili=tuple(stili),
                limite_destro=max(limite_destro, rect.x1),
            ))
    return righe


def _area_da_cancellare(rect: pymupdf.Rect) -> pymupdf.Rect:
    """Restringe un poco l'area: i box di lettere e righe vicine spesso si toccano."""
    margine_x = min(0.6, rect.width * 0.08)
    margine_y = rect.height * 0.2
    return pymupdf.Rect(rect.x0 + margine_x, rect.y0 + margine_y, rect.x1 - margine_x, rect.y1 - margine_y)


def _componi_riga(
    riga: RigaPdf, elementi: list[tuple[str, int, float | None, float]]
) -> tuple[list[tuple[str, float, float, pymupdf.Font, float, tuple]], bool]:
    """Calcola posizione e font di ogni carattere. elementi: (carattere, stile, avanzamento|None, y)."""
    x = riga.caratteri[0].x if riga.caratteri else riga.rect.x0
    piazzati = []
    usato_standard = False
    # Le lettere nuove sono raggruppate in parole: se al font del PDF manca anche una sola
    # lettera, tutta la parola nuova usa il font standard (niente parole con font misti).
    parola_standard: list[bool] = [False] * len(elementi)
    inizio = 0
    while inizio < len(elementi):
        fine = inizio
        while fine < len(elementi) and not elementi[fine][0].isspace():
            fine += 1
        nuove = [k for k in range(inizio, fine) if elementi[k][2] is None]
        if nuove:
            mancante = False
            for k in nuove:
                font = _font_stile(riga.stili[elementi[k][1]])
                if font is None or not _font_ha_glifi(font, elementi[k][0]):
                    mancante = True
                    break
            if mancante:
                for k in nuove:
                    parola_standard[k] = True
        inizio = fine + 1
    for posizione, (carattere, indice_stile, avanzamento, y) in enumerate(elementi):
        stile = riga.stili[indice_stile]
        font = _font_stile(stile)
        if carattere.isspace() or font is None or parola_standard[posizione] \
                or not _font_ha_glifi(font, carattere):
            if parola_standard[posizione] and font is not None:
                usato_standard = True
            font = _font_standard(stile.font_fallback)
        if avanzamento is None:
            avanzamento = font.text_length(carattere, fontsize=stile.dimensione)
        piazzati.append((carattere, x, y, font, stile.dimensione, stile.colore))
        x += avanzamento
    if x > riga.limite_destro + 0.5:
        raise ValueError(
            "Il testo nuovo è troppo lungo: supererebbe il margine destro della pagina. "
            "Accorcialo oppure continua su un'altra riga con «Aggiungi testo»."
        )
    return piazzati, usato_standard


def _scrivi_caratteri(pagina: pymupdf.Page, piazzati) -> None:
    """Scrive i caratteri nell'ordine di lettura, un tratto per colore alla volta.

    L'ordine conta: così il PDF continua a riconoscere la riga come una sola, e la si
    può modificare di nuovo.
    """
    scrittore = None
    colore_corrente = None
    for carattere, x, y, font, dimensione, colore in piazzati:
        if carattere.isspace():
            continue  # lo spazio resta come distanza tra le lettere
        if scrittore is None or colore != colore_corrente:
            if scrittore is not None:
                scrittore.write_text(pagina, overlay=True)
            scrittore = pymupdf.TextWriter(pagina.rect, color=colore)
            colore_corrente = colore
        scrittore.append((x, y), carattere, font=font, fontsize=dimensione)
    if scrittore is not None:
        scrittore.write_text(pagina, overlay=True)


def modifica_riga(
    doc: pymupdf.Document, indice_pagina: int, riga: RigaPdf, testo_nuovo: str
) -> tuple[pymupdf.Document, bool]:
    """Riscrive una riga intera: il testo dopo le parti aggiunte scorre a destra.

    Le lettere invariate mantengono font, colore e spaziatura originali; quelle nuove
    prendono lo stile della lettera vicina.
    """
    if "\n" in testo_nuovo or "\r" in testo_nuovo:
        raise ValueError("Il testo deve stare su una sola riga.")
    originale = riga.caratteri
    elementi: list[tuple[str, int, float | None, float]] = []
    confronto = difflib.SequenceMatcher(None, riga.testo, testo_nuovo, autojunk=False)
    for operazione, i1, i2, j1, j2 in confronto.get_opcodes():
        if operazione == "equal":
            for k in range(i1, i2):
                c = originale[k]
                elementi.append((c.c, c.stile, c.avanzamento, c.y))
            continue
        if operazione == "delete":
            continue
        # insert / replace: lo stile viene dalla lettera sostituita o da quella precedente.
        riferimento = originale[min(i1, len(originale) - 1)] if operazione == "replace" or i1 == 0 \
            else originale[i1 - 1]
        for carattere in testo_nuovo[j1:j2]:
            elementi.append((carattere, riferimento.stile, None, riferimento.y))

    copia = _copia_documento(doc)
    try:
        pagina = copia[indice_pagina]
        piazzati, usato_standard = _componi_riga(riga, elementi)
        pagina.add_redact_annot(_area_da_cancellare(riga.rect), fill=(1, 1, 1), cross_out=False)
        pagina.apply_redactions(images=0, graphics=0)
        _scrivi_caratteri(pagina, piazzati)
        return copia, usato_standard
    except Exception:
        copia.close()
        raise


def caratteri_in_area(riga: RigaPdf, area: pymupdf.Rect) -> set[int]:
    """Indici dei caratteri della riga il cui centro cade nell'area selezionata."""
    scelti = set()
    for indice, c in enumerate(riga.caratteri):
        centro = pymupdf.Point((c.bbox[0] + c.bbox[2]) / 2, (c.bbox[1] + c.bbox[3]) / 2)
        if area.contains(centro):
            scelti.add(indice)
    return scelti


def testo_selezionato(righe_e_indici: list[tuple[RigaPdf, set[int]]]) -> str:
    return "\n".join(
        "".join(c.c for i, c in enumerate(riga.caratteri) if i in indici).strip()
        for riga, indici in righe_e_indici
    )


def elimina_caratteri(
    doc: pymupdf.Document, indice_pagina: int, righe_e_indici: list[tuple[RigaPdf, set[int]]]
) -> pymupdf.Document:
    """Elimina i caratteri selezionati; il resto di ogni riga si ricompatta verso sinistra."""
    copia = _copia_documento(doc)
    try:
        pagina = copia[indice_pagina]
        da_scrivere = []
        for riga, indici in righe_e_indici:
            elementi = []
            for indice, c in enumerate(riga.caratteri):
                if indice in indici:
                    continue
                # Evita spazi doppi (o iniziali) dove è stata tolta una parola.
                if c.c.isspace() and (not elementi or elementi[-1][0].isspace()):
                    continue
                elementi.append((c.c, c.stile, c.avanzamento, c.y))
            while elementi and elementi[-1][0].isspace():
                elementi.pop()
            if elementi:
                piazzati, _ = _componi_riga(riga, elementi)
                da_scrivere.append(piazzati)
            pagina.add_redact_annot(_area_da_cancellare(riga.rect), fill=(1, 1, 1), cross_out=False)
        pagina.apply_redactions(images=0, graphics=0)
        for piazzati in da_scrivere:
            _scrivi_caratteri(pagina, piazzati)
        return copia
    except Exception:
        copia.close()
        raise


# ---------------------------------------------------------------------------- unione di più PDF


def _matrice_raddrizzamento(rotazione: int, box: pymupdf.Rect) -> pymupdf.Matrix:
    """Matrice (spazio utente PDF, y verso l'alto) che applica la rotazione di visualizzazione."""
    x0, y0, x1, y1 = box.x0, box.y0, box.x1, box.y1
    if rotazione == 90:
        return pymupdf.Matrix(0, -1, 1, 0, -y0, x1)
    if rotazione == 180:
        return pymupdf.Matrix(-1, 0, 0, -1, x1, y1)
    return pymupdf.Matrix(0, 1, -1, 0, y1, -x0)  # 270


def _box_pdf(doc: pymupdf.Document, xref: int, chiave: str) -> pymupdf.Rect | None:
    tipo, valore = doc.xref_get_key(xref, chiave)
    if tipo != "array":
        return None
    try:
        numeri = [float(v) for v in valore.strip("[]").split()]
    except ValueError:
        return None
    if len(numeri) != 4:
        return None
    return pymupdf.Rect(min(numeri[0], numeri[2]), min(numeri[1], numeri[3]),
                        max(numeri[0], numeri[2]), max(numeri[1], numeri[3]))


def _scrivi_box(doc: pymupdf.Document, xref: int, chiave: str, rect: pymupdf.Rect) -> None:
    doc.xref_set_key(xref, chiave, "[%g %g %g %g]" % (rect.x0, rect.y0, rect.x1, rect.y1))


def _nuovo_stream(doc: pymupdf.Document, contenuto: bytes) -> int:
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, contenuto)
    return xref


def raddrizza_pagine(doc: pymupdf.Document) -> int:
    """Elimina la rotazione (/Rotate) delle pagine incorporandola nel contenuto.

    L'aspetto della pagina resta identico, ma testo estratto, firme, testo aggiunto e
    aree da cancellare usano finalmente le stesse coordinate che si vedono a schermo.
    Restituisce il numero di pagine raddrizzate.
    """
    raddrizzate = 0
    for pagina in doc:
        rotazione = pagina.rotation % 360
        if rotazione not in (90, 180, 270):
            continue
        xref = pagina.xref
        mediabox = pagina.mediabox
        # mediabox di PyMuPDF è già in spazio PDF (y verso l'alto) ma può essere ereditato:
        # lo si riscrive comunque esplicitamente sulla pagina.
        matrice = _matrice_raddrizzamento(rotazione, mediabox)

        def trasforma(rect: pymupdf.Rect) -> pymupdf.Rect:
            return (rect * matrice).normalize()

        cropbox = _box_pdf(doc, xref, "CropBox")
        if cropbox is None:
            cropbox = pymupdf.Rect(pagina.cropbox.x0, mediabox.y1 - pagina.cropbox.y1,
                                   pagina.cropbox.x1, mediabox.y1 - pagina.cropbox.y0)

        # Contenuto: "q <matrice> cm ... Q" attorno al contenuto originale (reso bilanciato).
        pagina.wrap_contents()
        contenuti = pagina.get_contents()
        prima = _nuovo_stream(doc, b"q %g %g %g %g %g %g cm\n" % tuple(matrice))
        dopo = _nuovo_stream(doc, b"\nQ\n")
        elenco = " ".join(f"{x} 0 R" for x in [prima, *contenuti, dopo])
        doc.xref_set_key(xref, "Contents", f"[{elenco}]")

        # Annotazioni (link, campi, note…): si spostano con la pagina e l'aspetto ruota con loro.
        tipo, annotazioni = doc.xref_get_key(xref, "Annots")
        riferimenti = []
        if tipo == "array":
            riferimenti = [int(v) for v in re.findall(r"(\d+) 0 R", annotazioni)]
        elif tipo == "xref":
            interno = doc.xref_object(int(annotazioni.split()[0]))
            riferimenti = [int(v) for v in re.findall(r"(\d+) 0 R", interno)]
        lineare = pymupdf.Matrix(matrice.a, matrice.b, matrice.c, matrice.d, 0, 0)
        for annotazione in riferimenti:
            rect = _box_pdf(doc, annotazione, "Rect")
            if rect is not None:
                _scrivi_box(doc, annotazione, "Rect", trasforma(rect))
            tipo_q, quad = doc.xref_get_key(annotazione, "QuadPoints")
            if tipo_q == "array":
                numeri = [float(v) for v in quad.strip("[]").split()]
                punti = []
                for i in range(0, len(numeri) - 1, 2):
                    punto = pymupdf.Point(numeri[i], numeri[i + 1]) * matrice
                    punti += [punto.x, punto.y]
                doc.xref_set_key(annotazione, "QuadPoints", "[" + " ".join("%g" % v for v in punti) + "]")
            for stream in _stream_aspetto(doc, annotazione):
                tipo_m, valore = doc.xref_get_key(stream, "Matrix")
                originale = pymupdf.Matrix(1, 0, 0, 1, 0, 0)
                if tipo_m == "array":
                    try:
                        originale = pymupdf.Matrix(*[float(v) for v in valore.strip("[]").split()])
                    except (TypeError, ValueError):
                        pass
                nuova = originale * lineare
                doc.xref_set_key(stream, "Matrix", "[%g %g %g %g %g %g]" % tuple(nuova))

        _scrivi_box(doc, xref, "MediaBox", trasforma(mediabox))
        _scrivi_box(doc, xref, "CropBox", trasforma(cropbox))
        for chiave in ("TrimBox", "BleedBox", "ArtBox"):
            box = _box_pdf(doc, xref, chiave)
            if box is not None:
                _scrivi_box(doc, xref, chiave, trasforma(box))
        doc.xref_set_key(xref, "Rotate", "0")
        raddrizzate += 1
    return raddrizzate


def _stream_aspetto(doc: pymupdf.Document, annotazione: int) -> list[int]:
    """Xref degli stream di aspetto (/AP /N, /D, /R e relativi stati) di un'annotazione."""
    risultato = []
    for chiave in ("AP/N", "AP/D", "AP/R"):
        tipo, valore = doc.xref_get_key(annotazione, chiave)
        if tipo == "xref":
            numero = int(valore.split()[0])
            if doc.xref_is_stream(numero):
                risultato.append(numero)
            else:  # dizionario di stati (es. caselle di controllo)
                risultato += [int(v) for v in re.findall(r"(\d+) 0 R", doc.xref_object(numero))]
        elif tipo == "dict":
            risultato += [int(v) for v in re.findall(r"(\d+) 0 R", valore)]
    return [x for x in risultato if doc.xref_is_stream(x)]


# ---------------------------------------------------------------------------- firme grafiche

# Chiave privata scritta sull'immagine della firma: permette di riconoscerla in seguito
# (anche dopo il salvataggio) per selezionarla, spostarla, ridimensionarla o eliminarla.
CHIAVE_FIRMA = "EditorPDFFirma"


@dataclass(frozen=True)
class FirmaPdf:
    xref: int
    rect: pymupdf.Rect


def inserisci_firma(doc: pymupdf.Document, indice_pagina: int, rect: pymupdf.Rect,
                    immagine: bytes) -> tuple[pymupdf.Document, FirmaPdf]:
    """Copia del documento con l'immagine della firma inserita (e marcata) nel rettangolo."""
    copia = _copia_documento(doc)
    pagina = copia[indice_pagina]
    xref = pagina.insert_image(rect, stream=immagine, keep_proportion=True, overlay=True)
    copia.xref_set_key(xref, CHIAVE_FIRMA, "true")
    firme = [f for f in firme_pagina(copia, indice_pagina) if f.xref == xref]
    vicina = min(firme, key=lambda f: _distanza_rect(f.rect, rect)) if firme else FirmaPdf(xref, rect)
    return copia, vicina


def _distanza_rect(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    return abs(a.x0 - b.x0) + abs(a.y0 - b.y0) + abs(a.x1 - b.x1) + abs(a.y1 - b.y1)


def _e_firma(doc: pymupdf.Document, xref: int) -> bool:
    try:
        return doc.xref_get_key(xref, CHIAVE_FIRMA)[1] == "true"
    except Exception:
        return False


def _disegni_firme(doc: pymupdf.Document, indice_pagina: int):
    """Ogni disegno di firma nel contenuto della pagina: (rect, xref, xref contenuto, inizio, fine, nome)."""
    pagina = doc[indice_pagina]
    nomi = {}
    for voce in pagina.get_images(full=True):
        if voce[9] == 0 and _e_firma(doc, voce[0]):  # solo immagini usate direttamente dalla pagina
            nomi[voce[7]] = voce[0]
    if not nomi:
        return []
    schema = re.compile(rb"q\s+((?:[-+]?[\d.]+\s+){6})cm\s*/([^\s/<>\[\]()]+)\s+Do\s*Q")
    trasformazione = pagina.transformation_matrix
    risultato = []
    for contenuto in pagina.get_contents():
        dati = doc.xref_stream(contenuto) or b""
        for trovato in schema.finditer(dati):
            nome = trovato.group(2).decode("latin-1")
            if nome not in nomi:
                continue
            try:
                matrice = pymupdf.Matrix(*[float(v) for v in trovato.group(1).split()])
            except (TypeError, ValueError):
                continue
            rect = (pymupdf.Rect(0, 0, 1, 1) * matrice * trasformazione).normalize()
            risultato.append((rect, nomi[nome], contenuto, trovato.start(), trovato.end(), nome))
    return risultato


def firme_pagina(doc: pymupdf.Document, indice_pagina: int) -> list[FirmaPdf]:
    """Firme grafiche inserite dall'editor presenti sulla pagina, con la loro posizione."""
    return [FirmaPdf(xref, rect) for rect, xref, *_ in _disegni_firme(doc, indice_pagina)]


def _immagine_firma(doc: pymupdf.Document, xref: int) -> bytes:
    """PNG (con trasparenza) dell'immagine di una firma."""
    pixmap = pymupdf.Pixmap(doc, xref)
    if not pixmap.alpha:
        maschera = doc.xref_get_key(xref, "SMask")
        if maschera[0] == "xref":
            pixmap = pymupdf.Pixmap(pixmap, pymupdf.Pixmap(doc, int(maschera[1].split()[0])))
    return pixmap.tobytes("png")


def _togli_firma(doc: pymupdf.Document, indice_pagina: int, firma: FirmaPdf) -> None:
    """Toglie dal contenuto della pagina il disegno di quella firma (in quella posizione)."""
    pagina = doc[indice_pagina]
    disegni = [d for d in _disegni_firme(doc, indice_pagina) if d[1] == firma.xref]
    if not disegni:
        raise ValueError("Firma non trovata sulla pagina.")
    _, _, contenuto, inizio, fine, nome = min(disegni, key=lambda d: _distanza_rect(d[0], firma.rect))
    dati = doc.xref_stream(contenuto)
    doc.update_stream(contenuto, dati[:inizio] + dati[fine:])
    ancora_usata = any(
        re.search(rb"/" + re.escape(nome.encode("latin-1")) + rb"\s+Do", doc.xref_stream(x) or b"")
        for x in pagina.get_contents()
    )
    if not ancora_usata:
        try:
            doc.xref_set_key(pagina.xref, f"Resources/XObject/{nome}", "null")
        except Exception:
            pass


def elimina_firma(doc: pymupdf.Document, indice_pagina: int, firma: FirmaPdf) -> pymupdf.Document:
    copia = _copia_documento(doc)
    _togli_firma(copia, indice_pagina, firma)
    return copia


def sposta_firma(doc: pymupdf.Document, indice_pagina: int, firma: FirmaPdf,
                 nuovo_rect: pymupdf.Rect) -> tuple[pymupdf.Document, FirmaPdf]:
    """Sposta e/o ridimensiona una firma: la toglie e la reinserisce nel nuovo rettangolo."""
    immagine = _immagine_firma(doc, firma.xref)
    copia = _copia_documento(doc)
    _togli_firma(copia, indice_pagina, firma)
    return inserisci_firma(copia, indice_pagina, nuovo_rect, immagine)


def conta_pagine(percorso) -> int:
    """Numero di pagine di un PDF su disco (errore chiaro se non è un PDF valido o è protetto)."""
    with pymupdf.open(percorso) as doc:
        if doc.needs_pass and not doc.authenticate(""):
            raise ValueError("è protetto da password")
        if not doc.is_pdf:
            raise ValueError("non è un file PDF")
        return doc.page_count


def unisci_pdf(sorgenti: list) -> pymupdf.Document:
    """Unisce in ordine più PDF (documenti aperti o percorsi) in un nuovo documento."""
    if len(sorgenti) < 2:
        raise ValueError("Servono almeno due PDF da unire.")
    risultato = pymupdf.open()
    try:
        for sorgente in sorgenti:
            if isinstance(sorgente, pymupdf.Document):
                risultato.insert_pdf(sorgente)
                continue
            with pymupdf.open(sorgente) as doc:
                if doc.needs_pass and not doc.authenticate(""):
                    raise ValueError(f"«{sorgente}» è protetto da password.")
                risultato.insert_pdf(doc)
        # Ricarica da byte: documento compatto e indipendente dai file di partenza.
        return pymupdf.open(stream=risultato.tobytes(garbage=3, deflate=True), filetype="pdf")
    finally:
        risultato.close()


# ---------------------------------------------------------------------------- ordine delle pagine


def sposta_pagina(doc: pymupdf.Document, da: int, a: int) -> pymupdf.Document:
    """Restituisce una copia del documento con la pagina `da` spostata alla posizione `a`."""
    totale = doc.page_count
    if not (0 <= da < totale and 0 <= a < totale):
        raise ValueError("Posizione di pagina non valida.")
    ordine = list(range(totale))
    ordine.insert(a, ordine.pop(da))
    copia = _copia_documento(doc)
    copia.select(ordine)
    return pymupdf.open(stream=copia.tobytes(garbage=3, deflate=True), filetype="pdf")


def elimina_pagina(doc: pymupdf.Document, indice: int) -> pymupdf.Document:
    if doc.page_count <= 1:
        raise ValueError("Il PDF deve avere almeno una pagina.")
    copia = _copia_documento(doc)
    copia.delete_page(indice)
    return pymupdf.open(stream=copia.tobytes(garbage=3, deflate=True), filetype="pdf")
