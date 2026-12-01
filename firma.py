"""Firma del PDF: firma grafica (disegnata, generata dal nome o da immagine) e firma con certificato.

La firma grafica è un'immagine PNG trasparente che viene inserita sulla pagina.
La firma con certificato (PAdES, tramite pyHanko) usa un file .p12/.pfx e va applicata
per ultima: qualsiasi modifica successiva al file la rende non valida.
"""

from __future__ import annotations

import io
import logging
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

# Caratteri corsivi inclusi (licenza OFL, vedi assets/fonts).
STILI_NOME = {
    "Elegante": "AlexBrush-Regular.ttf",
    "Classica": "GreatVibes-Regular.ttf",
    "A mano": "HerrVonMuellerhoff-Regular.ttf",
    "Veloce": "MrsSaintDelafield-Regular.ttf",
}
COLORI_FIRMA = {"Blu": (20, 48, 140), "Nero": (25, 25, 30)}


def _percorso_risorsa(*parti: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath("assets", *parti)


def cartella_impostazioni() -> Path:
    """Cartella dell'utente in cui ricordare la firma (es. %APPDATA%\\EditorPDF)."""
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    cartella = Path(base) / "EditorPDF"
    cartella.mkdir(parents=True, exist_ok=True)
    return cartella


def carica_firma_salvata() -> Image.Image | None:
    percorso = cartella_impostazioni() / "firma.png"
    try:
        return Image.open(percorso).convert("RGBA") if percorso.exists() else None
    except Exception:
        return None


def salva_firma(immagine: Image.Image) -> None:
    immagine.save(cartella_impostazioni() / "firma.png")


def dimentica_firma() -> None:
    try:
        (cartella_impostazioni() / "firma.png").unlink(missing_ok=True)
    except OSError:
        pass


def _ritaglia(immagine: Image.Image, margine: int = 12) -> Image.Image | None:
    """Ritaglia la firma al suo contenuto (None se l'immagine è vuota)."""
    riquadro = immagine.getchannel("A").getbbox()
    if riquadro is None:
        return None
    x0, y0, x1, y1 = riquadro
    return immagine.crop((max(0, x0 - margine), max(0, y0 - margine),
                          min(immagine.width, x1 + margine), min(immagine.height, y1 + margine)))


def ricolora(immagine: Image.Image, colore: tuple[int, int, int]) -> Image.Image:
    """Stessa firma (stessa trasparenza) in un altro colore."""
    nuova = Image.new("RGBA", immagine.size, colore + (0,))
    nuova.putalpha(immagine.getchannel("A"))
    return nuova


def immagine_da_tratti(tratti: list[list[tuple[float, float]]], larghezza: int, altezza: int,
                       colore: tuple[int, int, int], spessore: float = 2.6, scala: int = 4) -> Image.Image | None:
    """Disegna i tratti fatti col mouse ad alta risoluzione, con bordi morbidi."""
    immagine = Image.new("RGBA", (larghezza * scala, altezza * scala), colore + (0,))
    d = ImageDraw.Draw(immagine)
    w = max(1, round(spessore * scala))
    for tratto in tratti:
        punti = [(x * scala, y * scala) for x, y in tratto]
        if len(punti) == 1:
            x, y = punti[0]
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=colore + (255,))
            continue
        d.line(punti, fill=colore + (255,), width=w, joint="curve")
        for x, y in punti:
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=colore + (255,))
    immagine = immagine.resize((larghezza * 2, altezza * 2), Image.LANCZOS)
    return _ritaglia(immagine)


def immagine_da_nome(nome: str, stile: str, colore: tuple[int, int, int]) -> Image.Image | None:
    """Firma generata dal nome con un carattere corsivo."""
    nome = " ".join(nome.split())
    if not nome:
        return None
    font = ImageFont.truetype(str(_percorso_risorsa("fonts", STILI_NOME[stile])), 160)
    sinistra, alto, destra, basso = font.getbbox(nome)
    margine = 40
    immagine = Image.new("RGBA", (destra - sinistra + 2 * margine, basso - alto + 2 * margine), colore + (0,))
    ImageDraw.Draw(immagine).text((margine - sinistra, margine - alto), nome, font=font, fill=colore + (255,))
    return _ritaglia(immagine)


def immagine_da_file(percorso: str | Path, colore: tuple[int, int, int] | None = None) -> Image.Image | None:
    """Carica la foto/scansione di una firma: lo sfondo chiaro diventa trasparente."""
    originale = ImageOps.exif_transpose(Image.open(percorso)).convert("RGBA")
    if max(originale.size) > 2000:
        originale.thumbnail((2000, 2000))
    grigio = ImageOps.grayscale(originale.convert("RGB"))
    # Inchiostro = pixel scuri; la trasparenza originale (PNG) viene rispettata.
    inchiostro = grigio.point(lambda v: 0 if v > 200 else (255 if v < 120 else int((200 - v) * 255 / 80)))
    alfa = ImageOps.autocontrast(inchiostro)
    alfa = Image.composite(alfa, Image.new("L", alfa.size, 0), originale.getchannel("A"))
    if colore is None:
        risultato = originale.copy()
    else:
        risultato = Image.new("RGBA", originale.size, colore + (0,))
    risultato.putalpha(alfa)
    return _ritaglia(risultato)


def png(immagine: Image.Image) -> bytes:
    uscita = io.BytesIO()
    immagine.save(uscita, format="PNG")
    return uscita.getvalue()


# ---------------------------------------------------------------------------- certificato


def carica_certificato(percorso: str | Path, password: str):
    """Apre il file .p12/.pfx; errore chiaro se la password è sbagliata."""
    from pyhanko.sign import signers

    logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
    firmatario = signers.SimpleSigner.load_pkcs12(str(percorso), passphrase=password.encode("utf-8") or None)
    if firmatario is None:
        raise ValueError("Impossibile aprire il certificato: la password è sbagliata o il file non è valido.")
    return firmatario


def nome_titolare(firmatario) -> str:
    try:
        soggetto = firmatario.signing_cert.subject.native
        return soggetto.get("common_name") or firmatario.signing_cert.subject.human_friendly
    except Exception:
        return "titolare del certificato"


def firma_con_certificato(dati_pdf: bytes, firmatario, motivo: str = "", luogo: str = "") -> bytes:
    """Aggiunge una firma digitale PAdES (SHA-256) al PDF e restituisce i byte firmati."""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers

    scrittore = IncrementalPdfFileWriter(io.BytesIO(dati_pdf))
    esistenti = {nome for nome, _, _ in fields.enumerate_sig_fields(scrittore)}
    numero = 1
    while f"Firma{numero}" in esistenti:
        numero += 1
    metadati = signers.PdfSignatureMetadata(
        field_name=f"Firma{numero}",
        reason=motivo or None,
        location=luogo or None,
        md_algorithm="sha256",
    )
    uscita = io.BytesIO()
    signers.sign_pdf(scrittore, metadati, signer=firmatario, output=uscita)
    return uscita.getvalue()


def autotest() -> bool:
    """Prova completa senza interfaccia (usata dalla build): firma generata, certificato di prova, firma PAdES."""
    import datetime
    import tempfile

    import pymupdf
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature

    logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
    for stile in STILI_NOME:
        if immagine_da_nome("Prova Firma", stile, COLORI_FIRMA["Blu"]) is None:
            raise RuntimeError(f"stile {stile} non disponibile")
    chiave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Autotest")])
    adesso = datetime.datetime.now(datetime.timezone.utc)
    certificato = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chiave.public_key())
                   .serial_number(1).not_valid_before(adesso - datetime.timedelta(days=1))
                   .not_valid_after(adesso + datetime.timedelta(days=1)).sign(chiave, hashes.SHA256()))
    with tempfile.TemporaryDirectory() as cartella:
        p12 = Path(cartella) / "prova.p12"
        p12.write_bytes(pkcs12.serialize_key_and_certificates(
            b"prova", chiave, certificato, None, serialization.BestAvailableEncryption(b"pw")))
        firmatario = carica_certificato(p12, "pw")
        documento = pymupdf.open()
        pagina = documento.new_page()
        immagine = immagine_da_nome("Prova Firma", "Elegante", COLORI_FIRMA["Blu"])
        pagina.insert_image(pymupdf.Rect(300, 700, 450, 750), stream=png(immagine))
        firmati = firma_con_certificato(documento.tobytes(), firmatario, "Autotest", "")
    lettore = PdfFileReader(io.BytesIO(firmati))
    stato = validate_pdf_signature(lettore.embedded_signatures[0])
    return bool(stato.intact) and nome_titolare(firmatario) == "Autotest"
