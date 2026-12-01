"""Editor visuale per modificare righe di testo nei PDF."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk
from tkinter import font as tkfont

try:
    import sv_ttk
except ModuleNotFoundError:  # il tema è facoltativo: senza, l'app usa un tema ttk standard
    sv_ttk = None

try:
    import pymupdf
    from PIL import Image, ImageDraw, ImageTk
except ModuleNotFoundError as errore:
    if errore.name not in {"pymupdf", "PIL"}:
        raise
    finestra_errore = tk.Tk()
    finestra_errore.withdraw()
    messagebox.showerror(
        "Dipendenza mancante",
        "Manca una libreria necessaria.\n\n"
        "Avvia Avvia.bat oppure apri PowerShell in questa cartella ed esegui:\n"
        "py -m pip install -r requirements.txt",
    )
    finestra_errore.destroy()
    raise SystemExit(1)

import firma
from icone import crea_icona
from pdf_replacer import (
    FAMIGLIE_STANDARD,
    RigaPdf,
    caratteri_in_area,
    elimina_caratteri,
    modifica_riga,
    conta_pagine,
    elimina_pagina,
    sposta_pagina,
    righe_testo,
    testo_selezionato,
    unisci_pdf,
    StileTesto,
    TestoPdf,
    aggiungi_testo,
    modifica_testo,
    parole_testo,
    raddrizza_pagine,
    FirmaPdf,
    elimina_firma,
    firme_pagina,
    inserisci_firma,
    sposta_firma,
    stile_da_testo,
)

MARGINE_SUPERIORE = 20
MARGINE_LATERALE = 24
SPAZIO_TRA_PAGINE = 24
COLORE_SELEZIONE = "#1687ff"
COLORE_ACCENTO = "#005fb8"
COLORE_SFONDO = "#f3f3f3"
COLORE_BARRA = "#fafafa"
COLORE_BORDO = "#d5d9e0"
COLORE_INFO = "#fafafa"
COLORE_AREA = "#e6e8eb"
COLORE_TESTO = "#1f2328"
COLORE_TESTO_SECONDARIO = "#5b6370"
TOLLERANZA_CLIC_PX = 4


def _font_tk(font_fallback: str, dimensione_px: float) -> tuple:
    """Converte il font standard PDF (es. "hebo") in un font Tk di dimensione simile."""
    famiglie = {"he": "Arial", "ti": "Times New Roman", "co": "Courier New"}
    stile = font_fallback[2:]
    font: list = [famiglie.get(font_fallback[:2], "Arial"), -max(8, round(dimensione_px))]
    if stile in {"bo", "bi"}:
        font.append("bold")
    if stile in {"it", "bi"}:
        font.append("italic")
    return tuple(font)


def _colore_hex(colore: tuple[float, float, float]) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(componente * 255))) for componente in colore)


class Suggerimento:
    """Piccolo riquadro di aiuto che compare tenendo il mouse su un controllo."""

    def __init__(self, widget: tk.Widget, testo: str, ritardo_ms: int = 600) -> None:
        self.widget, self.testo, self.ritardo_ms = widget, testo, ritardo_ms
        self._attesa: str | None = None
        self._finestra: tk.Toplevel | None = None
        widget.bind("<Enter>", self._pianifica, add="+")
        widget.bind("<Leave>", self._nascondi, add="+")
        widget.bind("<ButtonPress>", self._nascondi, add="+")

    def _pianifica(self, _evento=None) -> None:
        self._nascondi()
        self._attesa = self.widget.after(self.ritardo_ms, self._mostra)

    def _mostra(self) -> None:
        self._attesa = None
        x = self.widget.winfo_rootx() + 4
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self._finestra = finestra = tk.Toplevel(self.widget)
        finestra.wm_overrideredirect(True)
        finestra.wm_geometry(f"+{x}+{y}")
        cornice = tk.Frame(finestra, background=COLORE_BORDO, padx=1, pady=1)
        cornice.pack()
        tk.Label(cornice, text=self.testo, justify="left", background="#ffffff", foreground=COLORE_TESTO,
                 padx=8, pady=4, font=("Segoe UI", 9)).pack()

    def _nascondi(self, _evento=None) -> None:
        if self._attesa is not None:
            self.widget.after_cancel(self._attesa)
            self._attesa = None
        if self._finestra is not None:
            self._finestra.destroy()
            self._finestra = None


class PannelloPagine:
    """Miniature delle pagine a sinistra: clic per andare alla pagina, trascina o ↑/↓ per spostarla."""

    LARGHEZZA = 132

    def __init__(self, editor: "EditorPdf", genitore) -> None:
        self.editor = editor
        scala = editor.scala_ui
        self.larghezza = round(self.LARGHEZZA * scala)
        self.margine = round(14 * scala)
        self.spazio = round(26 * scala)
        self.selezionata = 0
        self.corrente = 0
        self.posizioni: list[tuple[int, int, int]] = []  # (y, larghezza, altezza) di ogni miniatura
        self.immagini: dict[int, ImageTk.PhotoImage] = {}
        self._trascina: dict | None = None
        self._pianificato = False

        cornice = ttk.Frame(genitore, style="Barra.TFrame")
        cornice.pack(side="left", fill="y")
        intestazione = ttk.Frame(cornice, style="Barra.TFrame", padding=(10, 6, 6, 4))
        intestazione.pack(fill="x")
        ttk.Label(intestazione, text="PAGINE", style="InfoTitolo.TLabel", background=COLORE_BARRA).pack(side="left")
        icone = editor.icone
        for icona, comando, aiuto in (
            ("elimina", self._elimina, "Elimina la pagina selezionata (Ctrl+Z per annullare)"),
            ("giu", lambda: self._sposta(1), "Sposta la pagina selezionata giù"),
            ("su", lambda: self._sposta(-1), "Sposta la pagina selezionata su"),
        ):
            pulsante = ttk.Button(intestazione, image=icone[icona], style="Toolbutton", command=comando)
            pulsante.pack(side="right")
            Suggerimento(pulsante, aiuto)
        contenitore = ttk.Frame(cornice, style="Barra.TFrame")
        contenitore.pack(fill="both", expand=True)
        larghezza_canvas = self.larghezza + 2 * self.margine
        self.canvas = tk.Canvas(contenitore, width=larghezza_canvas, background=COLORE_BARRA,
                                highlightthickness=0, yscrollincrement=20)
        barra = ttk.Scrollbar(contenitore, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=lambda a, b: (barra.set(a, b), self._pianifica()))
        self.canvas.pack(side="left", fill="y")
        barra.pack(side="left", fill="y")
        tk.Frame(genitore, width=1, background=COLORE_BORDO).pack(side="left", fill="y")
        self.canvas.bind("<ButtonPress-1>", self._premi)
        self.canvas.bind("<B1-Motion>", self._muovi)
        self.canvas.bind("<ButtonRelease-1>", self._rilascia)
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 40), "units"))
        self.canvas.bind("<Button-4>", lambda _e: self.canvas.yview_scroll(-3, "units"))
        self.canvas.bind("<Button-5>", lambda _e: self.canvas.yview_scroll(3, "units"))
        self.canvas.bind("<Configure>", lambda _e: self._pianifica())

    # -------------------------------------------------------------- disegno
    def ricostruisci(self) -> None:
        documento = self.editor.documento
        self.canvas.delete("all")
        self.immagini.clear()
        self.posizioni = []
        if documento is None:
            return
        y = self.margine
        for pagina in documento:
            rapporto = pagina.rect.height / max(1, pagina.rect.width)
            larghezza = self.larghezza
            altezza = round(larghezza * rapporto)
            if altezza > self.larghezza * 1.6:  # pagine molto lunghe: limita l'altezza
                altezza = round(self.larghezza * 1.6)
                larghezza = round(altezza / rapporto)
            self.posizioni.append((y, larghezza, altezza))
            y += altezza + self.spazio
        # Fondo dell'area scorrevole: dopo l'ultima miniatura e il suo numero.
        fine = y + self.margine
        self.selezionata = min(self.selezionata, documento.page_count - 1)
        for indice, (y, larghezza, altezza) in enumerate(self.posizioni):
            x = self.margine + (self.larghezza - larghezza) // 2
            self.canvas.create_rectangle(x - 4, y - 4, x + larghezza + 4, y + altezza + 4, outline="", width=2,
                                         tags=("cornice", f"cornice{indice}"))
            self.canvas.create_rectangle(x, y, x + larghezza, y + altezza, fill="white", outline="#d0d3d8",
                                         tags=(f"foglio{indice}",))
            self.canvas.create_rectangle(x, y, x + larghezza, y + altezza, outline="#c9cdd3", tags=("bordo",))
            self.canvas.create_text(self.margine + self.larghezza // 2, y + altezza + 11, text=str(indice + 1),
                                    fill=COLORE_TESTO_SECONDARIO, font=self.editor.font_ui, tags=(f"numero{indice}",))
        self.canvas.configure(scrollregion=(0, 0, self.larghezza + 2 * self.margine, fine))
        self._evidenzia()
        self._pianifica()

    def aggiorna_pagina(self, indice: int) -> None:
        if indice in self.immagini:
            self.canvas.delete(f"miniatura{indice}")
            del self.immagini[indice]
        self._pianifica()

    def _pianifica(self) -> None:
        if not self._pianificato:
            self._pianificato = True
            self.canvas.after_idle(self._renderizza_visibili)

    def _renderizza_visibili(self) -> None:
        self._pianificato = False
        documento = self.editor.documento
        if documento is None or not self.posizioni:
            return
        alto = self.canvas.canvasy(0)
        basso = alto + max(1, self.canvas.winfo_height())
        for indice, (y, larghezza, altezza) in enumerate(self.posizioni):
            if y + altezza < alto - 200 or y > basso + 200 or indice in self.immagini:
                continue
            if indice >= documento.page_count:
                break
            pagina = documento[indice]
            scala = larghezza / pagina.rect.width
            pixmap = pagina.get_pixmap(matrix=pymupdf.Matrix(scala, scala), alpha=False)
            foto = ImageTk.PhotoImage(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
            self.immagini[indice] = foto
            x = self.margine + (self.larghezza - larghezza) // 2
            self.canvas.create_image(x, y, image=foto, anchor="nw", tags=(f"miniatura{indice}",))
        self.canvas.tag_raise("bordo")
        self.canvas.tag_raise("indicatore")

    def _evidenzia(self) -> None:
        self.canvas.itemconfigure("cornice", outline="", fill="")
        self.canvas.itemconfigure(f"cornice{self.corrente}", outline="#c9d6ea")
        self.canvas.itemconfigure(f"cornice{self.selezionata}", outline=COLORE_ACCENTO)

    def segna_corrente(self, indice: int) -> None:
        if indice != self.corrente:
            self.corrente = indice
            self._evidenzia()

    def seleziona(self, indice: int, scorri: bool = True) -> None:
        if not self.posizioni:
            return
        self.selezionata = max(0, min(indice, len(self.posizioni) - 1))
        self._evidenzia()
        y, _, altezza = self.posizioni[self.selezionata]
        alto = self.canvas.canvasy(0)
        visibile = self.canvas.winfo_height()
        totale = self.posizioni[-1][0] + self.posizioni[-1][2] + self.spazio + self.margine
        if y < alto or y + altezza + self.spazio > alto + visibile:
            self.canvas.yview_moveto(max(0.0, (y - self.margine) / max(1, totale)))
        if scorri:
            self.editor.vai_a_pagina(self.selezionata)

    # -------------------------------------------------------------- interazione
    def _indice_in(self, y: float) -> int | None:
        for indice, (y0, _, altezza) in enumerate(self.posizioni):
            if y0 - self.spazio / 2 <= y <= y0 + altezza + self.spazio / 2:
                return indice
        return None

    def _destinazione(self, y: float) -> int:
        """Posizione finale (0…n-1) della pagina trascinata, in base al punto di rilascio."""
        for indice, (y0, _, altezza) in enumerate(self.posizioni):
            if y < y0 + altezza / 2:
                return indice
        return len(self.posizioni)

    def _premi(self, evento) -> None:
        y = self.canvas.canvasy(evento.y)
        indice = self._indice_in(y)
        if indice is None:
            return
        self._trascina = {"da": indice, "y": evento.y, "attivo": False}
        self.seleziona(indice)

    def _muovi(self, evento) -> None:
        if self._trascina is None:
            return
        if not self._trascina["attivo"] and abs(evento.y - self._trascina["y"]) < 6:
            return
        self._trascina["attivo"] = True
        self.canvas.configure(cursor="fleur")
        y = self.canvas.canvasy(evento.y)
        posizione = self._destinazione(y)
        if posizione < len(self.posizioni):
            linea = self.posizioni[posizione][0] - self.spazio // 2 + 2
        else:
            ultimo = self.posizioni[-1]
            linea = ultimo[0] + ultimo[2] + self.spazio // 2
        self.canvas.delete("indicatore")
        self.canvas.create_line(self.margine - 6, linea, self.margine + self.larghezza + 6, linea,
                                fill=COLORE_ACCENTO, width=3, tags="indicatore")
        # Scorrimento automatico vicino ai bordi.
        if evento.y < 30:
            self.canvas.yview_scroll(-1, "units")
        elif evento.y > self.canvas.winfo_height() - 30:
            self.canvas.yview_scroll(1, "units")

    def _rilascia(self, evento) -> None:
        stato, self._trascina = self._trascina, None
        self.canvas.delete("indicatore")
        self.canvas.configure(cursor="")
        if not stato or not stato["attivo"]:
            return
        da = stato["da"]
        posizione = self._destinazione(self.canvas.canvasy(evento.y))
        a = posizione - 1 if posizione > da else posizione
        if a != da:
            self.editor.sposta_pagina(da, a)

    def _sposta(self, verso: int) -> None:
        if not self.posizioni:
            return
        a = self.selezionata + verso
        if 0 <= a < len(self.posizioni):
            self.editor.sposta_pagina(self.selezionata, a)

    def _elimina(self) -> None:
        if self.posizioni:
            self.editor.elimina_pagina(self.selezionata)


class FinestraFirma:
    """Crea la firma (dal nome, disegnata o da immagine) e, se vuoi, scegli il certificato."""

    LARGHEZZA_DISEGNO = 520
    ALTEZZA_DISEGNO = 170

    def __init__(self, editor: "EditorPdf") -> None:
        self.editor = editor
        self.tratti: list[list[tuple[float, float]]] = []
        self.immagine_caricata = None
        self.salvata = firma.carica_firma_salvata()
        self._anteprime: dict[str, ImageTk.PhotoImage] = {}
        self._attesa = None

        self.finestra = finestra = tk.Toplevel(editor.finestra)
        finestra.title("Firma il documento")
        finestra.transient(editor.finestra)
        finestra.configure(background=COLORE_SFONDO)
        finestra.resizable(False, False)
        corpo = ttk.Frame(finestra, padding=16)
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Firma il documento", font=(editor.font_ui[0], 14, "bold")).pack(anchor="w")
        ttk.Label(corpo, text="Crea la firma, poi clicca sulla pagina nel punto in cui metterla.",
                  foreground=COLORE_TESTO_SECONDARIO).pack(anchor="w", pady=(2, 10))

        self.schede = ttk.Notebook(corpo)
        self.schede.pack(fill="x")
        if self.salvata is not None:
            self._scheda_salvata()
        self._scheda_nome()
        self._scheda_disegna()
        self._scheda_immagine()

        opzioni = ttk.Frame(corpo, padding=(0, 10, 0, 0))
        opzioni.pack(fill="x")
        ttk.Label(opzioni, text="Colore").pack(side="left", padx=(0, 8))
        self.var_colore = tk.StringVar(value="Blu")
        for nome in firma.COLORI_FIRMA:
            ttk.Radiobutton(opzioni, text=nome, value=nome, variable=self.var_colore,
                            command=self._aggiorna_anteprime).pack(side="left", padx=(0, 10))
        self.var_ricorda = tk.BooleanVar(value=True)
        ttk.Checkbutton(opzioni, text="Ricorda questa firma su questo computer",
                        variable=self.var_ricorda).pack(side="right")

        ttk.Separator(corpo).pack(fill="x", pady=12)
        self.var_certificato = tk.BooleanVar(value=False)
        ttk.Checkbutton(corpo, text="Firma anche digitalmente con un certificato (.p12 / .pfx)",
                        variable=self.var_certificato, command=self._mostra_certificato).pack(anchor="w")
        self.riquadro_cert = ttk.Frame(corpo, padding=(24, 8, 0, 0))
        self.var_file = tk.StringVar()
        self.var_password = tk.StringVar()
        self.var_motivo = tk.StringVar(value="Approvazione del documento")
        self.var_luogo = tk.StringVar()
        righe = (("Certificato", self.var_file), ("Password", self.var_password),
                 ("Motivo", self.var_motivo), ("Luogo", self.var_luogo))
        for riga, (etichetta, variabile) in enumerate(righe):
            ttk.Label(self.riquadro_cert, text=etichetta).grid(row=riga, column=0, sticky="w", padx=(0, 10), pady=3)
            campo = ttk.Entry(self.riquadro_cert, textvariable=variabile, width=44,
                              show="•" if etichetta == "Password" else "")
            campo.grid(row=riga, column=1, sticky="ew", pady=3)
        ttk.Button(self.riquadro_cert, text="Sfoglia…", command=self._scegli_certificato).grid(
            row=0, column=2, padx=(8, 0))
        ttk.Label(self.riquadro_cert, foreground=COLORE_TESTO_SECONDARIO, wraplength=520, justify="left",
                  text="Il PDF firmato viene salvato subito in un nuovo file. Dopo la firma digitale non "
                       "modificarlo più: ogni modifica renderebbe la firma non valida.").grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))

        self.piede = ttk.Frame(corpo, padding=(0, 14, 0, 0))
        self.piede.pack(fill="x")
        ttk.Button(self.piede, text=" Posiziona sulla pagina", image=editor.icone["firma"], compound="left",
                   style="Accent.TButton", command=self._conferma).pack(side="right")
        ttk.Button(self.piede, text="Annulla", command=finestra.destroy).pack(side="right", padx=(0, 8))
        finestra.bind("<Escape>", lambda _evento: finestra.destroy())
        self._aggiorna_anteprime()
        finestra.grab_set()
        self.campo_nome.focus_set() if self.salvata is None else finestra.focus_set()

    # -------------------------------------------------------------- schede
    def _scheda_salvata(self) -> None:
        scheda = ttk.Frame(self.schede, padding=12)
        self.schede.add(scheda, text="Firma salvata")
        self.etichetta_salvata = ttk.Label(scheda)
        self.etichetta_salvata.pack(pady=(10, 10))
        ttk.Button(scheda, text="Dimentica questa firma", command=self._dimentica).pack()

    def _scheda_nome(self) -> None:
        scheda = ttk.Frame(self.schede, padding=12)
        self.scheda_nome = scheda
        self.schede.add(scheda, text="Scrivi il nome")
        riga = ttk.Frame(scheda)
        riga.pack(fill="x")
        ttk.Label(riga, text="Nome e cognome").pack(side="left", padx=(0, 10))
        self.var_nome = tk.StringVar()
        self.campo_nome = ttk.Entry(riga, textvariable=self.var_nome, width=36)
        self.campo_nome.pack(side="left", fill="x", expand=True)
        self.var_nome.trace_add("write", lambda *_a: self._pianifica_anteprime())
        griglia = ttk.Frame(scheda, padding=(0, 10, 0, 0))
        griglia.pack(fill="x")
        self.var_stile = tk.StringVar(value=next(iter(firma.STILI_NOME)))
        self.scelte_stile: dict[str, ttk.Radiobutton] = {}
        for numero, stile in enumerate(firma.STILI_NOME):
            scelta = ttk.Radiobutton(griglia, text=stile, value=stile, variable=self.var_stile, compound="top",
                                     style="Modalita.Toolbutton")
            scelta.grid(row=numero // 2, column=numero % 2, sticky="nsew", padx=4, pady=4)
            griglia.columnconfigure(numero % 2, weight=1, uniform="stili")
            self.scelte_stile[stile] = scelta

    def _scheda_disegna(self) -> None:
        scheda = ttk.Frame(self.schede, padding=12)
        self.scheda_disegna = scheda
        self.schede.add(scheda, text="Disegna")
        self.lavagna = tk.Canvas(scheda, width=self.LARGHEZZA_DISEGNO, height=self.ALTEZZA_DISEGNO,
                                 background="white", highlightthickness=1, highlightbackground=COLORE_BORDO,
                                 cursor="pencil")
        self.lavagna.pack()
        y = self.ALTEZZA_DISEGNO - 40
        self.lavagna.create_line(24, y, self.LARGHEZZA_DISEGNO - 24, y, fill="#c8ccd2", dash=(4, 3))
        self.lavagna.create_text(28, y + 14, text="Firma qui con il mouse", anchor="w", fill="#9aa0a8")
        self.lavagna.bind("<ButtonPress-1>", self._inizia_tratto)
        self.lavagna.bind("<B1-Motion>", self._continua_tratto)
        ttk.Button(scheda, text="Cancella", command=self._cancella_disegno).pack(anchor="e", pady=(8, 0))

    def _scheda_immagine(self) -> None:
        scheda = ttk.Frame(self.schede, padding=12)
        self.scheda_immagine = scheda
        self.schede.add(scheda, text="Carica immagine")
        ttk.Label(scheda, text="Foto o scansione della tua firma su fondo chiaro (PNG o JPG): "
                               "lo sfondo diventa trasparente.", foreground=COLORE_TESTO_SECONDARIO).pack(anchor="w")
        ttk.Button(scheda, text=" Scegli immagine…", image=self.editor.icone["apri"], compound="left",
                   command=self._carica_immagine).pack(anchor="w", pady=(8, 8))
        self.etichetta_immagine = ttk.Label(scheda)
        self.etichetta_immagine.pack()

    # -------------------------------------------------------------- azioni
    def _colore(self) -> tuple[int, int, int]:
        return firma.COLORI_FIRMA[self.var_colore.get()]

    def _foto(self, chiave: str, immagine, lato_max: tuple[int, int]):
        if immagine is None:
            return ""
        copia = immagine.copy()
        copia.thumbnail(lato_max, Image.LANCZOS)
        sfondo = Image.new("RGBA", copia.size, (255, 255, 255, 255))
        sfondo.alpha_composite(copia)
        self._anteprime[chiave] = ImageTk.PhotoImage(sfondo)
        return self._anteprime[chiave]

    def _pianifica_anteprime(self) -> None:
        if self._attesa is not None:
            self.finestra.after_cancel(self._attesa)
        self._attesa = self.finestra.after(150, self._aggiorna_anteprime)

    def _aggiorna_anteprime(self) -> None:
        self._attesa = None
        colore = self._colore()
        nome = self.var_nome.get().strip() or "Nome Cognome"
        for stile, scelta in self.scelte_stile.items():
            scelta.configure(image=self._foto("stile_" + stile, firma.immagine_da_nome(nome, stile, colore),
                                              (240, 70)))
        if self.salvata is not None:
            self.etichetta_salvata.configure(image=self._foto("salvata", firma.ricolora(self.salvata, colore),
                                                              (480, 140)))
        if self.immagine_caricata is not None:
            self.etichetta_immagine.configure(image=self._foto(
                "caricata", firma.ricolora(self.immagine_caricata, colore), (480, 140)))
        for tratto_id in self.lavagna.find_withtag("tratto"):
            self.lavagna.itemconfigure(tratto_id, fill="#%02x%02x%02x" % colore)

    def _inizia_tratto(self, evento) -> None:
        self.tratti.append([(evento.x, evento.y)])
        colore = "#%02x%02x%02x" % self._colore()
        self.lavagna.create_oval(evento.x - 1, evento.y - 1, evento.x + 1, evento.y + 1, fill=colore, outline="",
                                 tags="tratto")

    def _continua_tratto(self, evento) -> None:
        if not self.tratti:
            return
        x0, y0 = self.tratti[-1][-1]
        self.tratti[-1].append((evento.x, evento.y))
        self.lavagna.create_line(x0, y0, evento.x, evento.y, width=2.6, capstyle="round", smooth=True,
                                 fill="#%02x%02x%02x" % self._colore(), tags="tratto")

    def _cancella_disegno(self) -> None:
        self.tratti.clear()
        self.lavagna.delete("tratto")

    def _carica_immagine(self) -> None:
        percorso = filedialog.askopenfilename(parent=self.finestra, title="Immagine della firma",
                                              filetypes=[("Immagini", "*.png *.jpg *.jpeg *.bmp *.gif"),
                                                         ("Tutti i file", "*.*")])
        if not percorso:
            return
        try:
            immagine = firma.immagine_da_file(percorso)
        except Exception as errore:
            messagebox.showerror("Immagine non valida", str(errore), parent=self.finestra)
            return
        if immagine is None:
            messagebox.showerror("Immagine non valida", "Nell'immagine non si vede nessuna firma.",
                                 parent=self.finestra)
            return
        self.immagine_caricata = immagine
        self._aggiorna_anteprime()

    def _dimentica(self) -> None:
        firma.dimentica_firma()
        self.salvata = None
        self.schede.forget(0)

    def _mostra_certificato(self) -> None:
        if self.var_certificato.get():
            self.riquadro_cert.pack(fill="x", before=self.piede)
        else:
            self.riquadro_cert.pack_forget()

    def _scegli_certificato(self) -> None:
        percorso = filedialog.askopenfilename(parent=self.finestra, title="Certificato di firma",
                                              filetypes=[("Certificati", "*.p12 *.pfx"), ("Tutti i file", "*.*")])
        if percorso:
            self.var_file.set(percorso)

    def immagine_scelta(self):
        """Immagine della firma della scheda attiva (None se non è stata creata)."""
        colore = self._colore()
        scheda = self.schede.nametowidget(self.schede.select())
        if scheda is self.scheda_nome:
            return firma.immagine_da_nome(self.var_nome.get(), self.var_stile.get(), colore)
        if scheda is self.scheda_disegna:
            return firma.immagine_da_tratti(self.tratti, self.LARGHEZZA_DISEGNO, self.ALTEZZA_DISEGNO, colore)
        if scheda is self.scheda_immagine:
            return firma.ricolora(self.immagine_caricata, colore) if self.immagine_caricata else None
        return firma.ricolora(self.salvata, colore) if self.salvata else None

    def _conferma(self) -> None:
        immagine = self.immagine_scelta()
        if immagine is None:
            messagebox.showinfo("Firma mancante", "Scrivi il nome, disegna la firma o carica un'immagine.",
                                parent=self.finestra)
            return
        firmatario = None
        if self.var_certificato.get():
            percorso = self.var_file.get().strip()
            if not percorso or not Path(percorso).is_file():
                messagebox.showerror("Certificato mancante", "Scegli il file del certificato (.p12 o .pfx).",
                                     parent=self.finestra)
                return
            try:
                firmatario = firma.carica_certificato(percorso, self.var_password.get())
            except Exception as errore:
                messagebox.showerror("Certificato non valido", str(errore), parent=self.finestra)
                return
        if self.var_ricorda.get():
            try:
                firma.salva_firma(immagine)
            except OSError:
                pass
        self.finestra.grab_release()
        self.finestra.destroy()
        self.editor.inizia_firma(immagine, firmatario, self.var_motivo.get().strip(), self.var_luogo.get().strip())


class FinestraUnisci:
    """Finestra per scegliere e ordinare i PDF da unire."""

    def __init__(self, editor: "EditorPdf") -> None:
        self.editor = editor
        self.voci: list[dict] = []
        self.finestra = finestra = tk.Toplevel(editor.finestra)
        finestra.title("Unisci PDF")
        finestra.transient(editor.finestra)
        finestra.configure(background=COLORE_SFONDO)

        corpo = ttk.Frame(finestra, padding=16)
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Unisci PDF", font=(editor.font_ui[0], 14, "bold")).pack(anchor="w")
        ttk.Label(corpo, text="Aggiungi i PDF e mettili nell'ordine in cui devono comparire. "
                              "Il risultato si apre nell'editor: poi lo salvi con Ctrl+S.",
                  foreground=COLORE_TESTO_SECONDARIO, wraplength=round(660 * editor.scala_ui), justify="left").pack(anchor="w", pady=(2, 10))

        # Il piede (Annulla / Unisci) va impacchettato prima dell'elenco: così resta sempre
        # visibile anche quando la finestra è più bassa del necessario.
        piede = ttk.Frame(corpo, padding=(0, 14, 0, 0))
        piede.pack(side="bottom", fill="x")

        centro = ttk.Frame(corpo)
        centro.pack(fill="both", expand=True)
        centro.columnconfigure(0, weight=1)
        centro.rowconfigure(0, weight=1)
        self.elenco = ttk.Treeview(centro, columns=("nome", "pagine", "cartella"), show="headings",
                                   selectmode="extended")
        for colonna, titolo, larghezza, ancora in (("nome", "File", 240, "w"), ("pagine", "Pagine", 70, "center"),
                                                    ("cartella", "Cartella", 260, "w")):
            self.elenco.heading(colonna, text=titolo, anchor=ancora)
            self.elenco.column(colonna, width=larghezza, anchor=ancora, stretch=colonna != "pagine")
        self.elenco.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(centro, orient="vertical", command=self.elenco.yview)
        barra.grid(row=0, column=1, sticky="ns")
        self.elenco.configure(yscrollcommand=barra.set)
        self.elenco.bind("<<TreeviewSelect>>", lambda _evento: self._aggiorna())
        self.elenco.bind("<Delete>", lambda _evento: self._rimuovi())

        laterale = ttk.Frame(centro, padding=(12, 0, 0, 0))
        laterale.grid(row=0, column=2, sticky="n")
        icone = editor.icone
        ttk.Button(laterale, text=" Aggiungi PDF…", image=icone["apri"], compound="left",
                   command=self._aggiungi).pack(fill="x")
        self.pulsante_su = ttk.Button(laterale, text=" Sposta su", image=icone["su"], compound="left",
                                      command=lambda: self._sposta(-1))
        self.pulsante_su.pack(fill="x", pady=(14, 4))
        self.pulsante_giu = ttk.Button(laterale, text=" Sposta giù", image=icone["giu"], compound="left",
                                       command=lambda: self._sposta(1))
        self.pulsante_giu.pack(fill="x")
        self.pulsante_rimuovi = ttk.Button(laterale, text=" Rimuovi", image=icone["rimuovi"], compound="left",
                                           command=self._rimuovi)
        self.pulsante_rimuovi.pack(fill="x", pady=(14, 0))

        self.riepilogo = ttk.Label(piede, foreground=COLORE_TESTO_SECONDARIO)
        self.riepilogo.pack(side="left")
        self.pulsante_unisci = ttk.Button(piede, text=" Unisci e apri", image=icone["unisci"], compound="left",
                                          style="Accent.TButton", command=self._unisci)
        self.pulsante_unisci.pack(side="right")
        ttk.Button(piede, text="Annulla", command=finestra.destroy).pack(side="right", padx=(0, 8))
        finestra.bind("<Escape>", lambda _evento: finestra.destroy())

        if editor.documento is not None and editor.percorso_originale is not None:
            nome = editor.percorso_originale.name + (" (aperto, con le modifiche)" if editor.modificato else " (aperto)")
            self.voci.append({"nome": nome, "percorso": None, "documento": editor.documento,
                              "pagine": editor.documento.page_count, "cartella": str(editor.percorso_originale.parent)})
        self._ridisegna()
        # Dimensioni calcolate dal contenuto reale (tiene conto del ridimensionamento DPI di Windows).
        finestra.update_idletasks()
        scala = editor.scala_ui
        larghezza = max(round(720 * scala), finestra.winfo_reqwidth())
        altezza = max(round(440 * scala), finestra.winfo_reqheight())
        finestra.minsize(min(larghezza, round(620 * scala)), finestra.winfo_reqheight())
        finestra.geometry(f"{larghezza}x{altezza}")
        finestra.grab_set()
        finestra.focus_set()
        if not self.voci:
            finestra.after(50, self._aggiungi)

    def _ridisegna(self, selezionati: list[int] | None = None) -> None:
        self.elenco.delete(*self.elenco.get_children())
        for indice, voce in enumerate(self.voci):
            self.elenco.insert("", "end", iid=str(indice), values=(voce["nome"], voce["pagine"], voce["cartella"]))
        for indice in selezionati or []:
            self.elenco.selection_add(str(indice))
        self._aggiorna()

    def _selezionati(self) -> list[int]:
        return sorted(int(iid) for iid in self.elenco.selection())

    def _aggiorna(self) -> None:
        selezionati = self._selezionati()
        totale = sum(voce["pagine"] for voce in self.voci)
        self.riepilogo.configure(text=f"{len(self.voci)} PDF · {totale} pagine in totale")
        self.pulsante_unisci.state(["!disabled"] if len(self.voci) >= 2 else ["disabled"])
        self.pulsante_rimuovi.state(["!disabled"] if selezionati else ["disabled"])
        self.pulsante_su.state(["!disabled"] if selezionati and selezionati[0] > 0 else ["disabled"])
        self.pulsante_giu.state(["!disabled"] if selezionati and selezionati[-1] < len(self.voci) - 1
                                else ["disabled"])

    def _aggiungi(self) -> None:
        cartella = self.voci[-1]["cartella"] if self.voci else None
        percorsi = filedialog.askopenfilenames(parent=self.finestra, title="Scegli i PDF da unire",
                                               initialdir=cartella, filetypes=[("File PDF", "*.pdf")])
        errori = []
        for percorso in percorsi:
            try:
                pagine = conta_pagine(percorso)
            except Exception as errore:
                errori.append(f"{Path(percorso).name}: {errore}")
                continue
            percorso = Path(percorso)
            self.voci.append({"nome": percorso.name, "percorso": percorso, "documento": None,
                              "pagine": pagine, "cartella": str(percorso.parent)})
        if errori:
            messagebox.showwarning("Alcuni file non sono stati aggiunti", "\n".join(errori), parent=self.finestra)
        self._ridisegna()

    def _sposta(self, verso: int) -> None:
        selezionati = self._selezionati()
        if not selezionati:
            return
        ordine = selezionati if verso < 0 else list(reversed(selezionati))
        for indice in ordine:
            nuovo = indice + verso
            if 0 <= nuovo < len(self.voci):
                self.voci[indice], self.voci[nuovo] = self.voci[nuovo], self.voci[indice]
        self._ridisegna([indice + verso for indice in selezionati])

    def _rimuovi(self) -> None:
        for indice in reversed(self._selezionati()):
            del self.voci[indice]
        self._ridisegna()

    def _unisci(self) -> None:
        if len(self.voci) < 2:
            return
        if self.editor.modificato and not any(v["documento"] is not None for v in self.voci):
            if not messagebox.askyesno("Modifiche non salvate",
                                       "Il PDF aperto ha modifiche non salvate e non è tra quelli da unire.\n"
                                       "Vuoi chiuderlo e perdere le modifiche?", parent=self.finestra):
                return
        try:
            self.finestra.configure(cursor="watch")
            self.finestra.update_idletasks()
            unito = unisci_pdf([voce["documento"] or voce["percorso"] for voce in self.voci])
        except Exception as errore:
            self.finestra.configure(cursor="")
            messagebox.showerror("Unione non riuscita", str(errore), parent=self.finestra)
            return
        cartella = Path(self.voci[0]["cartella"])
        pagine, file = unito.page_count, len(self.voci)
        self.finestra.grab_release()
        self.finestra.destroy()
        self.editor._apri_unione(unito, cartella, pagine, file)


class EditorPdf:
    def __init__(self, finestra: tk.Tk) -> None:
        self.finestra = finestra
        self.finestra.title("Editor visuale PDF")
        self.finestra.geometry("1120x820")
        self.finestra.minsize(760, 560)
        self._massimizza()
        self.finestra.protocol("WM_DELETE_WINDOW", self._chiudi)

        self.documento: pymupdf.Document | None = None
        self.percorso_originale: Path | None = None
        self.modificato = False
        # Annulla/ripeti: versioni precedenti e successive del documento (PDF in byte).
        self.cronologia: list[bytes] = []
        self.rifai: list[bytes] = []
        # Lunghezza della cronologia al momento dell'ultimo salvataggio (per sapere se ci sono modifiche).
        self._cronologia_salvata = 0
        # Ultima posizione del mouse sulla pagina (indice, x, y) per Ctrl+V.
        self.ultima_posizione: tuple[int, float, float] | None = None
        # Firma grafica in attesa di essere posizionata sulla pagina.
        self.firma_in_corso: dict | None = None
        # Vero se il PDF contiene firme digitali (modificarlo le invalida).
        self.firmato = False
        # Vero per un documento creato qui (es. unione di PDF) e non ancora salvato.
        self.documento_nuovo = False
        # Copia su cui salva Ctrl+S dopo il primo «Salva copia…».
        self.percorso_salvataggio: Path | None = None
        self.modalita = "modifica"
        self.zoom = 1.0
        self.scala_pagina = 1.0
        # Per ogni pagina: [x, y, larghezza, altezza] in pixel del canvas.
        self.disposizione: list[list[int]] = []
        self.larghezza_contenuto = 0
        self.altezza_contenuto = 0
        self.immagini: dict[int, ImageTk.PhotoImage] = {}
        self.parole: dict[int, list[TestoPdf]] = {}
        self.righe: dict[int, list[RigaPdf]] = {}
        # Selezione trascinando col mouse: {"pagina", "righe": [(RigaPdf, indici)]}.
        self.selezione: dict | None = None
        # Firma grafica selezionata sulla pagina (si sposta, si ridimensiona, si elimina).
        self.firma_selezionata: dict | None = None
        self.firme: dict[int, list[FirmaPdf]] = {}
        self._trascina: dict | None = None
        self.editor: dict | None = None
        self._editor_occupato = False
        # Ultimo testo del PDF sotto il mouse o selezionato (per «Copia stile»).
        self.ultimo_testo: TestoPdf | None = None
        # Font del PDF copiati con «Copia stile»: etichetta -> stile completo.
        self.font_documento: dict[str, StileTesto] = {}
        self._render_pianificato = False

        self._crea_interfaccia()
        self.finestra.after(100, self._mostra_istruzioni)

    # ------------------------------------------------------------------ interfaccia

    def _imposta_stile(self) -> None:
        """Tema in stile Windows 11 (Sun Valley) con caratteri e icone del sistema."""
        stile = ttk.Style(self.finestra)
        if sv_ttk is not None:
            sv_ttk.set_theme("light", self.finestra)
        elif "clam" in stile.theme_names():
            stile.theme_use("clam")
        famiglie = set(tkfont.families(self.finestra))
        famiglia = next((f for f in ("Segoe UI Variable Text", "Segoe UI", "Inter") if f in famiglie), "TkDefaultFont")
        self.font_ui = (famiglia, 10)
        self.font_ui_grassetto = (famiglia, 10, "bold")
        self.font_titolo = (famiglia, 9, "bold")
        # Fattore per gli schermi ad alta risoluzione (100% = 96 dpi).
        self.scala_ui = max(1.0, self.finestra.winfo_fpixels("1i") / 96)
        self.finestra.configure(background=COLORE_SFONDO)
        self.finestra.option_add("*Menu.font", self.font_ui)
        self.finestra.option_add("*TCombobox*Listbox.font", self.font_ui)

        stile.configure(".", font=self.font_ui)
        stile.configure("Barra.TFrame", background=COLORE_BARRA)
        stile.configure("Barra.TLabel", background=COLORE_BARRA, foreground=COLORE_TESTO)
        stile.configure("Pagina.TLabel", background=COLORE_BARRA, foreground=COLORE_TESTO_SECONDARIO)
        stile.configure("Toolbutton", font=self.font_ui, padding=(8, 5))
        stile.configure("Accent.TButton", font=self.font_ui_grassetto, padding=(10, 5))
        stile.configure("Scheda.TFrame", background=COLORE_INFO)
        stile.configure("Info.TFrame", background=COLORE_INFO)
        stile.configure("Info.TLabel", background=COLORE_INFO, foreground=COLORE_TESTO_SECONDARIO)
        stile.configure("InfoTitolo.TLabel", background=COLORE_INFO, foreground=COLORE_TESTO_SECONDARIO,
                        font=self.font_titolo)
        stile.configure("InfoValore.TLabel", background=COLORE_INFO, foreground=COLORE_TESTO, font=self.font_ui_grassetto)
        stile.configure("Info.TCheckbutton", background=COLORE_INFO)
        stile.configure("Stato.TFrame", background=COLORE_SFONDO)
        stile.configure("Stato.TLabel", background=COLORE_SFONDO, foreground=COLORE_TESTO_SECONDARIO)

        lato = round(18 * self.scala_ui)
        spessore = 1.45 * self.scala_ui
        self.icone: dict[str, ImageTk.PhotoImage] = {}
        for nome in ("apri", "salva", "stampa", "modifica", "aggiungi", "zoom_piu", "zoom_meno", "adatta", "altro",
                     "copia_stile", "annulla", "ripeti", "unisci", "su", "giu", "rimuovi", "elimina", "firma"):
            self.icone[nome] = ImageTk.PhotoImage(crea_icona(nome, lato, COLORE_TESTO, spessore))
        self.icone["salva_bianca"] = ImageTk.PhotoImage(crea_icona("salva", lato, "#ffffff", spessore))
        for nome in ("modifica", "aggiungi"):
            self.icone[nome + "_attiva"] = ImageTk.PhotoImage(crea_icona(nome, lato, COLORE_ACCENTO, spessore))

        # Pulsanti della modalità: sfondo arrotondato disegnato qui, azzurro quando la modalità è attiva.
        def sfondo(colore: tuple[int, int, int, int]) -> ImageTk.PhotoImage:
            lato_img = 4 * 24
            immagine = Image.new("RGBA", (lato_img, lato_img), (0, 0, 0, 0))
            ImageDraw.Draw(immagine).rounded_rectangle([0, 0, lato_img - 1, lato_img - 1], radius=4 * 5, fill=colore)
            return ImageTk.PhotoImage(immagine.resize((24, 24), Image.LANCZOS))

        self._sfondi_modalita = {
            "normale": sfondo((0, 0, 0, 0)),
            "sopra": sfondo((0, 0, 0, 14)),
            "premuto": sfondo((0, 0, 0, 26)),
            "attivo": sfondo((0, 95, 184, 32)),
            "attivo_sopra": sfondo((0, 95, 184, 46)),
        }
        try:
            stile.element_create(
                "Modalita.background", "image", self._sfondi_modalita["normale"],
                ("selected", "active", self._sfondi_modalita["attivo_sopra"]),
                ("selected", self._sfondi_modalita["attivo"]),
                ("pressed", self._sfondi_modalita["premuto"]),
                ("active", self._sfondi_modalita["sopra"]),
                border=6, sticky="nsew",
            )
        except tk.TclError:
            pass  # elemento già creato (seconda finestra nello stesso processo)
        stile.layout("Modalita.Toolbutton", [
            ("Modalita.background", {"sticky": "nsew", "children": [
                ("Toolbutton.padding", {"sticky": "nsew", "children": [
                    ("Toolbutton.label", {"side": "left", "expand": 1}),
                ]}),
            ]}),
        ])
        stile.configure("Modalita.Toolbutton", padding=(10, 5), anchor="center", font=self.font_ui,
                        foreground=COLORE_TESTO, background=COLORE_BARRA)
        stile.map("Modalita.Toolbutton", foreground=[("selected", COLORE_ACCENTO)],
                  background=[("selected", COLORE_BARRA), ("active", COLORE_BARRA)])

    def _crea_menu_altro(self, genitore) -> ttk.Menubutton:
        """Menu «⋯» con tutti i comandi e le scorciatoie (sostituisce la vecchia barra dei menu)."""
        pulsante = ttk.Menubutton(genitore, image=self.icone["altro"], style="Toolbutton", direction="below")
        menu = tk.Menu(pulsante, tearoff=False, font=self.font_ui, relief="flat", borderwidth=1,
                       activebackground="#e5f1fb", activeforeground=COLORE_TESTO, background="#ffffff",
                       foreground=COLORE_TESTO)
        menu.add_command(label="Apri PDF…", accelerator="Ctrl+O", command=self._apri_pdf)
        menu.add_command(label="Salva", accelerator="Ctrl+S", command=self._scorciatoia_salva)
        menu.add_command(label="Salva copia con nome…", accelerator="Ctrl+Maiusc+S", command=self._salva_copia)
        menu.add_command(label="Stampa…", accelerator="Ctrl+P", command=self._stampa)
        menu.add_command(label="Unisci PDF…", accelerator="Ctrl+U", command=self._unisci_pdf)
        menu.add_command(label="Firma il documento…", command=self._apri_firma)
        menu.add_separator()
        menu.add_command(label="Annulla", accelerator="Ctrl+Z", command=self._annulla)
        menu.add_command(label="Ripeti", accelerator="Ctrl+Y", command=self._ripeti)
        menu.add_command(label="Copia testo sotto il mouse", accelerator="Ctrl+C", command=self._copia)
        menu.add_command(label="Incolla nel punto del mouse", accelerator="Ctrl+V", command=self._incolla)
        menu.add_separator()
        menu.add_radiobutton(label="Modifica testo", accelerator="Ctrl+E", variable=self.modalita_var,
                             value="modifica", command=lambda: self._imposta_modalita("modifica"))
        menu.add_radiobutton(label="Aggiungi testo", accelerator="Ctrl+T", variable=self.modalita_var,
                             value="aggiungi", command=lambda: self._imposta_modalita("aggiungi"))
        menu.add_separator()
        menu.add_command(label="Ingrandisci", accelerator="Ctrl++", command=lambda: self._cambia_zoom(1.18))
        menu.add_command(label="Riduci", accelerator="Ctrl+−", command=lambda: self._cambia_zoom(0.85))
        menu.add_command(label="Adatta alla larghezza", accelerator="Ctrl+0", command=self._zoom_adatta)
        menu.add_separator()
        menu.add_command(label="Esci", command=self._chiudi)
        pulsante.configure(menu=menu)
        return pulsante

    def _crea_interfaccia(self) -> None:
        self._imposta_stile()
        self.modalita_var = tk.StringVar(value=self.modalita)
        self._crea_barra_strumenti()
        self._crea_scheda_testo()
        self._crea_area_pagine()
        self._crea_scorciatoie()
        self._aggiorna_annulla()
        self._mostra_info_font(None)

    def _crea_barra_strumenti(self) -> None:
        barra = ttk.Frame(self.finestra, style="Barra.TFrame", padding=(10, 6))
        barra.pack(fill="x")

        def separatore() -> None:
            ttk.Separator(barra, orient="vertical").pack(side="left", fill="y", padx=8, pady=4)

        def pulsante(testo: str, icona: str, comando, suggerimento: str | None = None) -> ttk.Button:
            widget = ttk.Button(barra, text=testo, image=self.icone[icona], compound="left" if testo else "image",
                                style="Toolbutton", command=comando)
            widget.pack(side="left", padx=1)
            if suggerimento:
                Suggerimento(widget, suggerimento)
            return widget

        pulsante(" Apri", "apri", self._apri_pdf, "Apri un PDF (Ctrl+O)")
        pulsante(" Stampa", "stampa", self._stampa, "Stampa (Ctrl+P)")
        pulsante(" Unisci", "unisci", self._unisci_pdf, "Unisci due o più PDF in uno (Ctrl+U)")
        pulsante(" Firma", "firma", self._apri_firma, "Firma il documento: firma grafica e, se vuoi,\n"
                                                       "firma digitale con certificato .p12/.pfx")
        separatore()
        self.pulsante_annulla = pulsante("", "annulla", self._annulla, "Annulla (Ctrl+Z)")
        self.pulsante_ripeti = pulsante("", "ripeti", self._ripeti, "Ripeti (Ctrl+Y)")
        separatore()

        for valore, testo, icona, suggerimento in (
            ("modifica", " Modifica testo", "modifica", "Clicca una parola per modificarla (Ctrl+E)"),
            ("aggiungi", " Aggiungi testo", "aggiungi", "Clicca sulla pagina per scrivere testo nuovo (Ctrl+T)"),
        ):
            scelta = ttk.Radiobutton(barra, text=testo, compound="left", style="Modalita.Toolbutton",
                                     image=(self.icone[icona], "selected", self.icone[icona + "_attiva"]),
                                     variable=self.modalita_var, value=valore,
                                     command=lambda v=valore: self._imposta_modalita(v))
            scelta.pack(side="left", padx=1)
            Suggerimento(scelta, suggerimento)
        separatore()

        pulsante("", "zoom_meno", lambda: self._cambia_zoom(0.85), "Riduci (Ctrl+− o Ctrl+rotella)")
        self.etichetta_zoom = ttk.Label(barra, text="100%", width=5, anchor="center", style="Barra.TLabel")
        self.etichetta_zoom.pack(side="left")
        pulsante("", "zoom_piu", lambda: self._cambia_zoom(1.18), "Ingrandisci (Ctrl++ o Ctrl+rotella)")
        pulsante("", "adatta", self._zoom_adatta, "Adatta alla larghezza (Ctrl+0)")

        menu_altro = self._crea_menu_altro(barra)
        menu_altro.pack(side="right", padx=(6, 0))
        Suggerimento(menu_altro, "Altri comandi")
        salva = ttk.Button(barra, text=" Salva", image=self.icone["salva_bianca"], compound="left",
                           style="Accent.TButton", command=self._scorciatoia_salva)
        salva.pack(side="right")
        Suggerimento(salva, "Salva il PDF modificato (Ctrl+S).\nLa prima volta chiede dove salvare la copia.\n"
                            "«Salva copia con nome…» è nel menu ⋯ (Ctrl+Maiusc+S).")
        tk.Frame(self.finestra, height=1, background=COLORE_BORDO).pack(fill="x")

    def _crea_scheda_testo(self) -> None:
        """Scheda con il carattere del testo nel PDF e lo stile del testo da aggiungere."""
        scheda = ttk.Frame(self.finestra, style="Scheda.TFrame", padding=(16, 8, 16, 10))
        scheda.pack(fill="x")
        # Le etichette stanno in una colonna a sé, larga quanto la più lunga: così non vengono
        # mai tagliate o coperte, qualunque sia il carattere del sistema.
        scheda.columnconfigure(1, weight=1)

        ttk.Label(scheda, text="TESTO NEL PDF", style="InfoTitolo.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 16))
        riga_info = ttk.Frame(scheda, style="Info.TFrame")
        riga_info.grid(row=0, column=1, sticky="ew")
        self.info_font = tk.StringVar()
        self.info_valori: dict[str, tk.StringVar] = {}
        self.info_vuoto = ttk.Label(riga_info, textvariable=self.info_font, style="Info.TLabel")
        self.info_campi = ttk.Frame(riga_info, style="Info.TFrame")
        for chiave, etichetta in (("font", "Font"), ("dimensione", "Dimensione"), ("stile", "Stile"), ("colore", "Colore")):
            ttk.Label(self.info_campi, text=etichetta, style="Info.TLabel").pack(side="left", padx=(0, 6))
            if chiave == "colore":
                self.campione_colore = tk.Frame(self.info_campi, width=12, height=12, background="#000000",
                                                highlightthickness=1, highlightbackground=COLORE_BORDO)
                self.campione_colore.pack(side="left", padx=(0, 5))
            variabile = tk.StringVar()
            self.info_valori[chiave] = variabile
            ttk.Label(self.info_campi, textvariable=variabile, style="InfoValore.TLabel").pack(side="left", padx=(0, 22))

        ttk.Label(scheda, text="TESTO DA AGGIUNGERE", style="InfoTitolo.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 16), pady=(8, 0))
        self.riga_stile = ttk.Frame(scheda, style="Info.TFrame")
        self.riga_stile.grid(row=1, column=1, sticky="ew", pady=(8, 0))

        self.var_font = tk.StringVar(value="Helvetica")
        self.combo_font = ttk.Combobox(self.riga_stile, textvariable=self.var_font, state="readonly", width=22,
                                       values=list(FAMIGLIE_STANDARD))
        self.combo_font.pack(side="left")
        Suggerimento(self.combo_font, "Font del testo da aggiungere")

        self.var_dimensione = tk.StringVar(value="12")
        dimensione = ttk.Spinbox(self.riga_stile, from_=4, to=144, increment=0.5, width=5,
                                 textvariable=self.var_dimensione)
        dimensione.pack(side="left", padx=(8, 4))
        Suggerimento(dimensione, "Dimensione in punti")
        ttk.Label(self.riga_stile, text="pt", style="Info.TLabel").pack(side="left", padx=(0, 12))

        self.var_grassetto = tk.BooleanVar(value=False)
        self.var_corsivo = tk.BooleanVar(value=False)
        self.check_grassetto = ttk.Checkbutton(self.riga_stile, text="Grassetto", variable=self.var_grassetto,
                                               style="Info.TCheckbutton")
        self.check_grassetto.pack(side="left", padx=(0, 8))
        self.check_corsivo = ttk.Checkbutton(self.riga_stile, text="Corsivo", variable=self.var_corsivo,
                                             style="Info.TCheckbutton")
        self.check_corsivo.pack(side="left", padx=(0, 12))

        self.colore_nuovo = "#000000"
        ttk.Label(self.riga_stile, text="Colore", style="Info.TLabel").pack(side="left", padx=(0, 6))
        self.pulsante_colore = tk.Frame(self.riga_stile, width=round(24 * self.scala_ui), height=round(24 * self.scala_ui),
                                        background=self.colore_nuovo, highlightthickness=2,
                                        highlightbackground="#ffffff", cursor="hand2")
        self.pulsante_colore.pack(side="left", padx=(0, 14))
        self.pulsante_colore.bind("<Button-1>", lambda _evento: self._scegli_colore())
        Suggerimento(self.pulsante_colore, "Scegli il colore")

        copia = ttk.Button(self.riga_stile, text=" Copia stile", image=self.icone["copia_stile"],
                           compound="left", command=self._copia_stile_ultimo)
        copia.pack(side="left")
        Suggerimento(copia, "Copia font, dimensione e colore dall'ultimo testo indicato.\n"
                            "Puoi anche fare clic con il tasto destro su un testo del PDF.")

        for variabile in (self.var_font, self.var_dimensione, self.var_grassetto, self.var_corsivo):
            variabile.trace_add("write", lambda *_argomenti: self._stile_cambiato())
        tk.Frame(self.finestra, height=1, background=COLORE_BORDO).pack(fill="x")

    def _crea_area_pagine(self) -> None:
        self.stato = tk.StringVar(value="Apri un PDF. Clicca su una parola per modificarla.")
        barra_stato = ttk.Frame(self.finestra, style="Stato.TFrame", padding=(14, 5))
        barra_stato.pack(fill="x", side="bottom")
        self.etichetta_pagina = ttk.Label(barra_stato, text="Nessun PDF aperto", style="Stato.TLabel")
        self.etichetta_pagina.pack(side="right", padx=(16, 0))
        ttk.Label(barra_stato, textvariable=self.stato, style="Stato.TLabel", anchor="w").pack(side="left", fill="x", expand=True)
        tk.Frame(self.finestra, height=1, background=COLORE_BORDO).pack(fill="x", side="bottom")

        corpo = ttk.Frame(self.finestra)
        corpo.pack(fill="both", expand=True)
        self.pannello_pagine = PannelloPagine(self, corpo)
        area = ttk.Frame(corpo)
        area.pack(side="left", fill="both", expand=True)
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(area, background=COLORE_AREA, highlightthickness=0, yscrollincrement=40)
        self.barra_verticale = ttk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        barra_orizzontale = ttk.Scrollbar(area, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(
            yscrollcommand=self._scorrimento_cambiato,
            xscrollcommand=barra_orizzontale.set,
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.barra_verticale.grid(row=0, column=1, sticky="ns")
        barra_orizzontale.grid(row=1, column=0, sticky="ew")
        self.canvas.bind("<ButtonPress-1>", self._premi_canvas)
        self.canvas.bind("<B1-Motion>", self._trascina_canvas)
        self.canvas.bind("<ButtonRelease-1>", self._rilascia_canvas)
        self.canvas.bind("<Motion>", self._movimento_mouse)
        self.canvas.bind("<MouseWheel>", self._scroll_mouse)
        self.canvas.bind("<Configure>", self._canvas_ridimensionato)
        self.canvas.bind("<Leave>", self._mouse_uscito)
        self.canvas.bind("<Button-3>", self._copia_stile_clic)
        # Linux/X11 invia la rotella come Button-4/5.
        self.canvas.bind("<Button-4>", lambda evento: self._scroll_mouse(evento, delta=120))
        self.canvas.bind("<Button-5>", lambda evento: self._scroll_mouse(evento, delta=-120))

    def _crea_scorciatoie(self) -> None:
        self.finestra.bind("<Prior>", lambda _evento: self.canvas.yview_scroll(-1, "pages"))
        self.finestra.bind("<Next>", lambda _evento: self.canvas.yview_scroll(1, "pages"))
        for sequenza in ("<Control-s>", "<Control-S>"):
            self.finestra.bind(sequenza, self._scorciatoia_salva)
        for sequenza in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            self.finestra.bind(sequenza, lambda _evento: self._cambia_zoom(1.18))
        for sequenza in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.finestra.bind(sequenza, lambda _evento: self._cambia_zoom(0.85))
        for sequenza in ("<Control-o>", "<Control-O>"):
            self.finestra.bind(sequenza, lambda _evento: self._apri_pdf())
        self.finestra.bind("<Control-Shift-S>", lambda _evento: self._salva_copia())
        for sequenza in ("<Control-u>", "<Control-U>"):
            self.finestra.bind(sequenza, lambda _evento: self._unisci_pdf())
        for sequenza in ("<Control-p>", "<Control-P>"):
            self.finestra.bind(sequenza, self._stampa)
        self.finestra.bind("<Control-0>", lambda _evento: self._zoom_adatta())
        for sequenza in ("<Control-z>", "<Control-Z>"):
            self.finestra.bind(sequenza, self._annulla)
        for sequenza in ("<Control-y>", "<Control-Y>", "<Control-Shift-Z>"):
            self.finestra.bind(sequenza, self._ripeti)
        for sequenza in ("<Control-c>", "<Control-C>"):
            self.finestra.bind(sequenza, self._copia)
        for sequenza in ("<Control-v>", "<Control-V>"):
            self.finestra.bind(sequenza, self._incolla)
        for sequenza in ("<Delete>", "<BackSpace>"):
            self.finestra.bind(sequenza, self._elimina_selezione)
        self.finestra.bind("<Escape>", lambda _evento: (self._annulla_selezione(), self._annulla_firma(),
                                                               self._deseleziona_firma()))
        for sequenza in ("<Control-e>", "<Control-E>"):
            self.finestra.bind(sequenza, lambda _evento: self._imposta_modalita("modifica"))
        for sequenza in ("<Control-t>", "<Control-T>"):
            self.finestra.bind(sequenza, lambda _evento: self._imposta_modalita("aggiungi"))

    def _mostra_istruzioni(self) -> None:
        self.canvas.create_text(
            24,
            26,
            anchor="nw",
            fill=COLORE_TESTO_SECONDARIO,
            text="Apri un PDF per visualizzarlo: le pagine scorrono una dopo l'altra.\n\n"
            "In modalità Modifica testo, clicca una parola e riscrivila direttamente sulla pagina:\n"
            "Invio conferma, Esc annulla.\n"
            "Usa Aggiungi testo per inserire testo in un punto della pagina.\n"
            "Ctrl + rotella del mouse: zoom.   Ctrl+S: salva.   Ctrl+P: stampa.\n"
            "Le modifiche restano in memoria finché non salvi una copia.",
            font=("Segoe UI", 13),
        )

    def _chiedi_di_scartare(self) -> bool:
        if not self.modificato:
            return True
        return messagebox.askyesno(
            "Modifiche non salvate",
            "Ci sono modifiche non salvate. Vuoi scartarle?",
        )

    # ------------------------------------------------------------------ apertura

    def _apri_pdf(self) -> None:
        if not self._chiedi_di_scartare():
            return
        percorso = filedialog.askopenfilename(
            title="Apri un PDF",
            filetypes=[("File PDF", "*.pdf")],
        )
        if not percorso:
            return
        try:
            nuovo_documento = pymupdf.open(percorso)
            if nuovo_documento.is_encrypted:
                nuovo_documento.close()
                raise ValueError("I PDF protetti da password non sono supportati.")
        except Exception as errore:
            messagebox.showerror("Impossibile aprire il PDF", str(errore))
            return

        self._carica_documento(nuovo_documento, Path(percorso))
        if self.firmato:
            self.stato.set(f"Aperto {self.percorso_originale.name}. Attenzione: contiene firme digitali, "
                           "che non saranno più valide se lo modifichi.")
        else:
            self.stato.set(
                f"Aperto {self.percorso_originale.name}. Clicca su una parola per modificarla."
            )

    def _massimizza(self) -> None:
        """Apre la finestra a tutto schermo (massimizzata, non a schermo intero)."""
        try:
            self.finestra.state("zoomed")  # Windows e macOS
        except tk.TclError:
            try:
                self.finestra.attributes("-zoomed", True)  # Linux
            except tk.TclError:
                pass

    def _carica_documento(self, documento: pymupdf.Document, percorso: Path) -> None:
        self._chiudi_editor()
        try:
            # Le pagine ruotate (/Rotate) usano coordinate interne diverse da quelle a schermo:
            # si raddrizzano subito (aspetto identico) così clic, firma e cancellazioni
            # finiscono esattamente dove si vede.
            raddrizza_pagine(documento)
        except Exception:
            pass
        if self.documento is not None:
            self.documento.close()
        self.documento = documento
        self.percorso_originale = percorso
        self.percorso_salvataggio = None
        self.documento_nuovo = False
        self.modificato = False
        self.finestra.title(f"Editor visuale PDF – {percorso.name}")
        self._annulla_firma()
        try:
            self.firmato = documento.get_sigflags() > 0
        except Exception:
            self.firmato = False
        self.cronologia.clear()
        self.rifai.clear()
        self._cronologia_salvata = 0
        self.ultima_posizione = None
        self._aggiorna_annulla()
        self.zoom = 1.0
        self._mostra_info_font(None)
        self._disponi_pagine()
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)

    def _zoom_adatta(self) -> None:
        """Torna allo zoom iniziale (pagina adattata alla larghezza della finestra)."""
        if self.documento is not None and self.zoom != 1.0:
            self._cambia_zoom(1.0 / self.zoom)

    def _cambia_zoom(self, fattore: float, evento=None) -> None:
        """Cambia lo zoom tenendo fermo il punto sotto il mouse (o il centro della vista)."""
        if self.documento is None:
            return
        # Una casella aperta va confermata prima di ridisporre le pagine.
        self._conferma_editor()
        if self.editor is not None:
            return
        zoom_nuovo = min(4.0, max(0.3, self.zoom * fattore))
        if abs(zoom_nuovo - self.zoom) < 1e-6:
            return
        if evento is not None:
            schermo_x, schermo_y = evento.x, evento.y
        else:
            schermo_x, schermo_y = self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2
        canvas_x = self.canvas.canvasx(schermo_x)
        canvas_y = self.canvas.canvasy(schermo_y)
        # Punto di riferimento in coordinate PDF: pagina sotto il mouse, o la più vicina.
        riferimento = None
        for indice, (x, y, larghezza, altezza) in enumerate(self.disposizione):
            if canvas_y <= y + altezza + SPAZIO_TRA_PAGINE or indice == len(self.disposizione) - 1:
                riferimento = (indice, (canvas_x - x) / self.scala_pagina, (canvas_y - y) / self.scala_pagina)
                break

        self.zoom = zoom_nuovo
        self._disponi_pagine()
        self.finestra.update_idletasks()
        if riferimento is None:
            return
        indice, x_pdf, y_pdf = riferimento
        x, y, _, _ = self.disposizione[indice]
        nuovo_x = x + x_pdf * self.scala_pagina
        nuovo_y = y + y_pdf * self.scala_pagina
        larghezza_totale = max(self.canvas.winfo_width(), self.larghezza_contenuto)
        self.canvas.xview_moveto(max(0.0, (nuovo_x - schermo_x) / larghezza_totale))
        self.canvas.yview_moveto(max(0.0, (nuovo_y - schermo_y) / self.altezza_contenuto))
        self._pianifica_render()

    # ------------------------------------------------------------------ disposizione e rendering

    def _disponi_pagine(self) -> None:
        """Dispone tutte le pagine una sotto l'altra e crea i segnaposto bianchi."""
        if self.documento is None:
            return
        self._chiudi_editor()
        self.canvas.delete("all")
        self.immagini.clear()
        self.parole.clear()
        self.righe.clear()
        self.firme.clear()

        dimensioni = [(pagina.rect.width, pagina.rect.height) for pagina in self.documento]
        larghezza_massima = max(larghezza for larghezza, _ in dimensioni)
        larghezza_canvas = max(self.canvas.winfo_width(), 820)
        self.scala_pagina = max(0.35, min(1.5, (larghezza_canvas - 70) / larghezza_massima) * self.zoom)

        self.disposizione = []
        y = MARGINE_SUPERIORE
        for indice, (larghezza, altezza) in enumerate(dimensioni):
            larghezza_px = round(larghezza * self.scala_pagina)
            altezza_px = round(altezza * self.scala_pagina)
            self.disposizione.append([MARGINE_LATERALE, y, larghezza_px, altezza_px])
            # Ombra morbida sotto la pagina (strati via via più chiari).
            for distanza, colore in ((4, "#dfe1e5"), (3, "#d6d9de"), (2, "#cdd1d6"), (1, "#c3c7cd")):
                self.canvas.create_rectangle(
                    MARGINE_LATERALE - distanza + 1,
                    y - distanza + 2,
                    MARGINE_LATERALE + larghezza_px + distanza - 1,
                    y + altezza_px + distanza + 1,
                    fill=colore,
                    outline="",
                    tags=("pagina", f"pagina{indice}"),
                )
            self.canvas.create_rectangle(
                MARGINE_LATERALE,
                y,
                MARGINE_LATERALE + larghezza_px,
                y + altezza_px,
                fill="white",
                outline="",
                tags=("pagina", f"pagina{indice}"),
            )
            y += altezza_px + SPAZIO_TRA_PAGINE
        self.pannello_pagine.ricostruisci()
        self.larghezza_contenuto = round(larghezza_massima * self.scala_pagina) + 2 * MARGINE_LATERALE
        self.etichetta_zoom.configure(text=f"{round(self.zoom * 100)}%")
        self.altezza_contenuto = y - SPAZIO_TRA_PAGINE + MARGINE_SUPERIORE
        self._centra_pagine()
        self._disegna_firma_selezionata()
        self._pianifica_render()

    def _centra_pagine(self) -> None:
        larghezza_vista = max(self.canvas.winfo_width(), self.larghezza_contenuto)
        for indice, disposizione in enumerate(self.disposizione):
            x_nuovo = (larghezza_vista - disposizione[2]) // 2
            spostamento = x_nuovo - disposizione[0]
            if spostamento:
                self.canvas.move(f"pagina{indice}", spostamento, 0)
                disposizione[0] = x_nuovo
        self.canvas.configure(scrollregion=(0, 0, larghezza_vista, self.altezza_contenuto))

    def _canvas_ridimensionato(self, _evento) -> None:
        if self.documento is None:
            return
        self._centra_pagine()
        self._pianifica_render()

    def _scorrimento_cambiato(self, inizio: str, fine: str) -> None:
        self.barra_verticale.set(inizio, fine)
        self._pianifica_render()

    def _pianifica_render(self) -> None:
        if self._render_pianificato:
            return
        self._render_pianificato = True
        self.canvas.after_idle(self._renderizza_visibili)

    def _renderizza_visibili(self) -> None:
        """Renderizza le pagine vicine alla zona visibile e libera quelle lontane."""
        self._render_pianificato = False
        if self.documento is None or not self.disposizione:
            return
        altezza_vista = max(self.canvas.winfo_height(), 1)
        y_alto = self.canvas.canvasy(0)
        y_basso = y_alto + altezza_vista
        da_tenere: set[int] = set()
        for indice, (_, y, _, altezza) in enumerate(self.disposizione):
            if y + altezza < y_alto - 2 * altezza_vista or y > y_basso + 2 * altezza_vista:
                continue
            da_tenere.add(indice)
            vicina = y + altezza >= y_alto - altezza_vista and y <= y_basso + altezza_vista
            if vicina and indice not in self.immagini:
                self._renderizza_pagina(indice)
        for indice in list(self.immagini):
            if indice not in da_tenere:
                self.canvas.delete(f"immagine{indice}")
                del self.immagini[indice]
        self._aggiorna_etichetta_pagina(y_alto + altezza_vista / 2)

    def _renderizza_pagina(self, indice: int) -> None:
        pagina = self.documento[indice]
        pixmap = pagina.get_pixmap(
            matrix=pymupdf.Matrix(self.scala_pagina, self.scala_pagina),
            alpha=False,
        )
        immagine = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        foto = ImageTk.PhotoImage(immagine)
        self.immagini[indice] = foto
        x, y, _, _ = self.disposizione[indice]
        self.canvas.create_image(
            x, y, image=foto, anchor="nw", tags=("pagina", f"pagina{indice}", f"immagine{indice}")
        )
        if self.editor is not None:
            self.canvas.tag_raise(self.editor["id"])

    def _invalida_pagina(self, indice: int) -> None:
        self.parole.pop(indice, None)
        self.righe.pop(indice, None)
        self.firme.pop(indice, None)
        self._deseleziona_firma()
        self.pannello_pagine.aggiorna_pagina(indice)
        self._annulla_selezione()
        if indice in self.immagini:
            self.canvas.delete(f"immagine{indice}")
            del self.immagini[indice]
        self._pianifica_render()

    def _aggiorna_etichetta_pagina(self, y_centro: float) -> None:
        corrente = 0
        for indice, (_, y, _, _) in enumerate(self.disposizione):
            if y <= y_centro:
                corrente = indice
        self.etichetta_pagina.configure(text=f"Pagina {corrente + 1} di {len(self.disposizione)}")
        self.pannello_pagine.segna_corrente(corrente)

    # ------------------------------------------------------------------ coordinate e testo

    def _posizione_pagina(self, evento) -> tuple[int, float, float] | None:
        """Restituisce (indice pagina, x, y) in coordinate PDF del punto sotto il mouse."""
        if self.documento is None:
            return None
        canvas_x = self.canvas.canvasx(evento.x)
        canvas_y = self.canvas.canvasy(evento.y)
        for indice, (x, y, larghezza, altezza) in enumerate(self.disposizione):
            if x <= canvas_x <= x + larghezza and y <= canvas_y <= y + altezza:
                return indice, (canvas_x - x) / self.scala_pagina, (canvas_y - y) / self.scala_pagina
        return None

    def _parole_pagina(self, indice: int) -> list[TestoPdf]:
        if indice not in self.parole:
            self.parole[indice] = parole_testo(self.documento, indice)
        return self.parole[indice]

    def _righe_pagina(self, indice: int) -> list[RigaPdf]:
        if indice not in self.righe:
            self.righe[indice] = righe_testo(self.documento, indice)
        return self.righe[indice]

    def _riga_sotto(self, indice: int, x: float, y: float) -> RigaPdf | None:
        tolleranza = TOLLERANZA_CLIC_PX / self.scala_pagina
        migliore, distanza_migliore = None, tolleranza
        for riga in reversed(self._righe_pagina(indice)):
            rect = riga.rect
            dx = max(rect.x0 - x, 0.0, x - rect.x1)
            dy = max(rect.y0 - y, 0.0, y - rect.y1)
            distanza = (dx * dx + dy * dy) ** 0.5
            if distanza < distanza_migliore or (distanza == 0 and migliore is None):
                migliore, distanza_migliore = riga, distanza
        return migliore

    def _testo_sotto(self, indice: int, x: float, y: float) -> TestoPdf | None:
        punto = pymupdf.Point(x, y)
        parole = self._parole_pagina(indice)
        # Il testo inserito con una modifica è in fondo all'elenco ed è disegnato sopra:
        # si cerca dall'ultimo per dargli la precedenza.
        for testo in reversed(parole):
            if testo.rect.contains(punto):
                return testo
        # Tolleranza per il testo piccolo: la parola più vicina entro pochi pixel a schermo.
        tolleranza = TOLLERANZA_CLIC_PX / self.scala_pagina
        migliore, distanza_migliore = None, tolleranza
        for testo in reversed(parole):
            rect = testo.rect
            dx = max(rect.x0 - x, 0.0, x - rect.x1)
            dy = max(rect.y0 - y, 0.0, y - rect.y1)
            distanza = (dx * dx + dy * dy) ** 0.5
            if distanza <= distanza_migliore:
                migliore, distanza_migliore = testo, distanza
        return migliore

    def _rettangolo_canvas(self, indice: int, rect: pymupdf.Rect) -> tuple[float, float, float, float]:
        x, y, _, _ = self.disposizione[indice]
        scala = self.scala_pagina
        return x + rect.x0 * scala, y + rect.y0 * scala, x + rect.x1 * scala, y + rect.y1 * scala

    def _scroll_mouse(self, evento, delta: int | None = None) -> str:
        delta = evento.delta if delta is None else delta
        if evento.state & 0x0004:  # Ctrl premuto: zoom
            self._cambia_zoom(1.1 if delta > 0 else 1 / 1.1, evento)
        else:
            self.canvas.yview_scroll(int(round(-delta / 40)), "units")
        return "break"

    def _mostra_info_font(self, testo: TestoPdf | None) -> None:
        if testo is None and self.editor is not None and self.editor["bersaglio"] is not None:
            testo = self.editor["bersaglio"]
        if testo is None:
            self.info_campi.pack_forget()
            self.info_font.set("—")
            self.info_vuoto.pack(side="left")
            return
        self.ultimo_testo = testo
        stile = [nome for nome, attivo in (("Grassetto", testo.grassetto), ("Corsivo", testo.corsivo)) if attivo]
        self.info_valori["font"].set(testo.nome_font or "sconosciuto")
        self.info_valori["dimensione"].set(f"{testo.dimensione:.1f} pt")
        self.info_valori["stile"].set(", ".join(stile) if stile else "Normale")
        colore = _colore_hex(testo.colore)
        self.info_valori["colore"].set(colore)
        self.campione_colore.configure(background=colore)
        self.info_vuoto.pack_forget()
        self.info_campi.pack(side="left")

    # ------------------------------------------------------------------ stile del testo da aggiungere

    def _stile_nuovo(self) -> StileTesto:
        """Legge dai controlli lo stile con cui aggiungere il testo."""
        try:
            dimensione = float(self.var_dimensione.get().replace(",", "."))
        except ValueError:
            dimensione = 12.0
        dimensione = min(144.0, max(2.0, dimensione))
        colore = tuple(int(self.colore_nuovo[i:i + 2], 16) / 255 for i in (1, 3, 5))
        scelta = self.var_font.get()
        if scelta in self.font_documento:
            base = self.font_documento[scelta]
            return StileTesto(
                famiglia=base.famiglia, dimensione=dimensione, grassetto=base.grassetto, corsivo=base.corsivo,
                colore=colore, fontbuffer=base.fontbuffer, nome_font=base.nome_font,
            )
        return StileTesto(
            famiglia=scelta if scelta in FAMIGLIE_STANDARD else "Helvetica",
            dimensione=dimensione,
            grassetto=self.var_grassetto.get(),
            corsivo=self.var_corsivo.get(),
            colore=colore,
        )

    def _stile_cambiato(self) -> None:
        """Aggiorna i controlli e l'anteprima della casella aperta dopo un cambio di stile."""
        scelta = self.var_font.get()
        if scelta in self.font_documento:
            # Un font del PDF ha già il suo peso e la sua inclinazione.
            base = self.font_documento[scelta]
            if self.var_grassetto.get() != base.grassetto:
                self.var_grassetto.set(base.grassetto)
            if self.var_corsivo.get() != base.corsivo:
                self.var_corsivo.set(base.corsivo)
            stato = ["disabled"]
        else:
            stato = ["!disabled"]
        self.check_grassetto.state(stato)
        self.check_corsivo.state(stato)

        if self.editor is None or self.editor["punto"] is None:
            return  # l'anteprima dello stile vale solo per la casella «Aggiungi testo»
        stile = self._stile_nuovo()
        dimensione = stile.dimensione * self.scala_pagina
        colore = _colore_hex(stile.colore)
        self.editor["campo"].configure(font=_font_tk(stile.font_standard, dimensione), foreground=colore,
                                       insertbackground=colore)
        x_pagina, y_pagina, _, _ = self.disposizione[self.editor["pagina"]]
        punto = self.editor["punto"]
        self.canvas.coords(self.editor["id"], x_pagina + punto[0] * self.scala_pagina - 2,
                           y_pagina + punto[1] * self.scala_pagina - dimensione - 2)
        self.canvas.itemconfigure(self.editor["id"], height=round(dimensione * 1.3 + 4))

    def _scegli_colore(self) -> None:
        _, colore = colorchooser.askcolor(color=self.colore_nuovo, title="Colore del testo", parent=self.finestra)
        if colore:
            self.colore_nuovo = colore
            self.pulsante_colore.configure(background=colore)
            self._stile_cambiato()

    def _applica_stile(self, testo: TestoPdf) -> None:
        """Imposta i controlli con lo stile di un testo del PDF."""
        stile = stile_da_testo(testo)
        if stile.fontbuffer and testo.nome_font:
            etichetta = f"{testo.nome_font} (dal PDF)"
            self.font_documento[etichetta] = stile
            self.combo_font.configure(values=list(FAMIGLIE_STANDARD) + list(self.font_documento))
            self.var_font.set(etichetta)
        else:
            self.var_font.set(stile.famiglia)
            self.var_grassetto.set(stile.grassetto)
            self.var_corsivo.set(stile.corsivo)
        dimensione = f"{stile.dimensione:.1f}".rstrip("0").rstrip(".")
        self.var_dimensione.set(dimensione)
        self.colore_nuovo = _colore_hex(stile.colore)
        self.pulsante_colore.configure(background=self.colore_nuovo)
        self._stile_cambiato()
        self.stato.set(
            f"Stile copiato ({testo.nome_font or stile.famiglia}, {dimensione} pt): "
            "clicca nel punto in cui vuoi aggiungere il testo."
        )

    def _copia_stile_ultimo(self) -> None:
        testo = self.editor["bersaglio"] if self.editor and self.editor["bersaglio"] else self.ultimo_testo
        if testo is None:
            messagebox.showinfo("Copia stile", "Passa con il mouse o clicca su un testo del PDF, poi riprova.\n"
                                "In alternativa fai clic con il tasto destro sul testo.")
            return
        self._applica_stile(testo)
        self._imposta_modalita("aggiungi", messaggio=False)

    def _copia_stile_clic(self, evento) -> None:
        """Tasto destro su un testo: ne copia lo stile e passa ad «Aggiungi testo»."""
        posizione = self._posizione_pagina(evento)
        if posizione is None:
            return
        testo = self._testo_sotto(*posizione)
        if testo is None:
            return
        self._conferma_editor()
        if self.editor is not None:
            return
        self._applica_stile(testo)
        self._imposta_modalita("aggiungi", messaggio=False)

    def _mouse_uscito(self, _evento) -> None:
        self.canvas.delete("evidenzia")
        self._mostra_info_font(None)

    def _movimento_mouse(self, evento) -> None:
        if self.firma_in_corso is not None:
            self._anteprima_firma(evento)
            return
        posizione = self._posizione_pagina(evento)
        self.ultima_posizione = posizione
        self.canvas.delete("evidenzia")
        if self._su_maniglia_firma(evento):
            self.canvas.configure(cursor="bottom_right_corner")
            return
        if posizione is None:
            self.canvas.configure(cursor="")
            self._mostra_info_font(None)
            return
        firma_sotto = self._firma_sotto(*posizione)
        if firma_sotto is not None:
            self.canvas.configure(cursor="fleur")
            self._mostra_info_font(None)
            if not self._e_firma_selezionata(posizione[0], firma_sotto):
                self.canvas.create_rectangle(*self._rettangolo_canvas(posizione[0], firma_sotto.rect),
                                             outline=COLORE_SELEZIONE, width=1, dash=(4, 2), tags="evidenzia")
            return
        testo = self._testo_sotto(*posizione)
        self._mostra_info_font(testo)
        if self.modalita == "aggiungi":
            self.canvas.configure(cursor="xterm")
            if testo is not None:
                # In aggiunta il testo esistente si evidenzia appena: tasto destro ne copia lo stile.
                self.canvas.create_rectangle(
                    *self._rettangolo_canvas(posizione[0], testo.rect),
                    outline=COLORE_SELEZIONE, width=1, dash=(3, 2), tags="evidenzia",
                )
            return
        riga = self._riga_sotto(*posizione)
        rect = riga.rect if riga is not None else (testo.rect if testo is not None else None)
        if rect is None:
            self.canvas.configure(cursor="")
            return
        self.canvas.configure(cursor="xterm")
        self.canvas.create_rectangle(
            *self._rettangolo_canvas(posizione[0], rect),
            outline=COLORE_SELEZIONE,
            width=2,
            tags="evidenzia",
        )

    def _clic_canvas(self, evento) -> None:
        if self.editor is not None:
            self._conferma_editor()
            if self.editor is not None:
                return
        posizione = self._posizione_pagina(evento)
        if posizione is None:
            return
        indice, x, y = posizione
        if self.modalita == "aggiungi":
            self._apri_editor(indice, punto=(x, y))
            return
        testo = self._testo_sotto(indice, x, y)
        riga = self._riga_sotto(indice, x, y)
        if riga is not None:
            self._apri_editor(indice, bersaglio=testo, riga=riga, x_clic=x)
        elif testo is not None:
            # Testo ruotato: si modifica parola per parola.
            self._apri_editor(indice, bersaglio=testo)

    # ------------------------------------------------------------------ selezione trascinando

    def _premi_canvas(self, evento) -> None:
        if self.firma_in_corso is not None:
            self._trascina = {"x": evento.x, "y": evento.y, "attivo": False, "firma": True}
            return
        if self.editor is None:
            # Firma già posizionata: clic per selezionarla, trascina per spostarla,
            # maniglia in basso a destra per ridimensionarla.
            if self._su_maniglia_firma(evento):
                self._trascina = {"x": evento.x, "y": evento.y, "attivo": False, "sposta_firma": "ridimensiona"}
                return
            posizione = self._posizione_pagina(evento)
            firma_sotto = self._firma_sotto(*posizione) if posizione is not None else None
            if firma_sotto is not None:
                self._annulla_selezione()
                self._seleziona_firma(posizione[0], firma_sotto)
                self._trascina = {"x": evento.x, "y": evento.y, "attivo": False, "sposta_firma": "sposta"}
                return
        self._deseleziona_firma()
        self._trascina = {"x": evento.x, "y": evento.y, "attivo": False}

    def _trascina_canvas(self, evento) -> None:
        if self.firma_in_corso is not None and self._trascina is not None:
            self._trascina["attivo"] = True
            self._anteprima_firma(evento, inizio=self._trascina)
            return
        if self._trascina is not None and "sposta_firma" in self._trascina:
            inizio = self._trascina
            if not inizio["attivo"] and abs(evento.x - inizio["x"]) + abs(evento.y - inizio["y"]) < 4:
                return
            inizio["attivo"] = True
            self._anteprima_sposta_firma(evento, inizio)
            return
        if self._trascina is None or self.modalita != "modifica" or self.editor is not None:
            return
        inizio = self._trascina
        if not inizio["attivo"] and abs(evento.x - inizio["x"]) + abs(evento.y - inizio["y"]) < 6:
            return
        inizio["attivo"] = True
        self.canvas.delete("evidenzia")
        self.canvas.delete("rettangolo_selezione")
        x0, y0 = self.canvas.canvasx(inizio["x"]), self.canvas.canvasy(inizio["y"])
        x1, y1 = self.canvas.canvasx(evento.x), self.canvas.canvasy(evento.y)
        self.canvas.create_rectangle(x0, y0, x1, y1, outline=COLORE_SELEZIONE, dash=(4, 2),
                                     tags="rettangolo_selezione")

    def _rilascia_canvas(self, evento) -> None:
        inizio, self._trascina = self._trascina, None
        if self.firma_in_corso is not None:
            if inizio is not None:
                self._posiziona_firma(evento, inizio if inizio["attivo"] else None)
            return
        if inizio is not None and "sposta_firma" in inizio:
            if inizio["attivo"]:
                self._applica_sposta_firma(evento, inizio)
            return
        self.canvas.delete("rettangolo_selezione")
        if inizio is None or not inizio["attivo"]:
            self._annulla_selezione()
            self._clic_canvas(evento)
            return
        self._seleziona_area(inizio["x"], inizio["y"], evento.x, evento.y)

    def _seleziona_area(self, sx0: float, sy0: float, sx1: float, sy1: float) -> None:
        """Seleziona i caratteri dentro il rettangolo trascinato (sulla pagina dove è iniziato)."""
        self._annulla_selezione()
        class _Punto:  # coordinate schermo -> pagina
            def __init__(self, x, y):
                self.x, self.y = x, y
        inizio = self._posizione_pagina(_Punto(sx0, sy0)) or self._posizione_pagina(_Punto(sx1, sy1))
        if inizio is None:
            return
        indice = inizio[0]
        x_pagina, y_pagina, _, _ = self.disposizione[indice]
        scala = self.scala_pagina
        def pdf(sx, sy):
            return ((self.canvas.canvasx(sx) - x_pagina) / scala, (self.canvas.canvasy(sy) - y_pagina) / scala)
        (ax, ay), (bx, by) = pdf(sx0, sy0), pdf(sx1, sy1)
        area = pymupdf.Rect(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
        scelte = []
        for riga in self._righe_pagina(indice):
            indici = caratteri_in_area(riga, area)
            if indici and any(not riga.caratteri[i].c.isspace() for i in indici):
                scelte.append((riga, indici))
        if not scelte:
            self.stato.set("Nessun testo nell'area selezionata.")
            return
        scelte.sort(key=lambda elemento: (round(elemento[0].rect.y0, 1), elemento[0].rect.x0))
        self.selezione = {"pagina": indice, "righe": scelte}
        for riga, indici in scelte:
            rect = pymupdf.Rect()
            for i in indici:
                rect |= pymupdf.Rect(riga.caratteri[i].bbox)
            self.canvas.create_rectangle(*self._rettangolo_canvas(indice, rect), fill="#9cc7ff",
                                         stipple="gray50", outline=COLORE_SELEZIONE, tags="selezione")
        self.canvas.focus_set()
        testo = testo_selezionato(scelte)
        anteprima = testo if len(testo) <= 40 else testo[:37] + "…"
        self.stato.set(f"Selezionato «{anteprima}»: Canc per eliminarlo, Ctrl+C per copiarlo, Esc per annullare.")

    def _annulla_selezione(self) -> None:
        if self.selezione is not None:
            self.selezione = None
            self.canvas.delete("selezione")

    def _elimina_selezione(self, _evento=None) -> str | None:
        if (self.firma_selezionata is not None and self.editor is None
                and not self._focus_su_testo(self.finestra.focus_get())):
            dati = self.firma_selezionata
            try:
                nuovo_documento = elimina_firma(self.documento, dati["pagina"], dati["firma"])
            except Exception as errore:
                messagebox.showerror("Firma non eliminata", str(errore), parent=self.finestra)
                return "break"
            self._sostituisci_documento(nuovo_documento, dati["pagina"])
            self.stato.set("Firma eliminata. Ctrl+Z per annullare.")
            return "break"
        if self.selezione is None or self.editor is not None or self._focus_su_testo(self.finestra.focus_get()):
            return None
        selezione = self.selezione
        try:
            nuovo_documento = elimina_caratteri(self.documento, selezione["pagina"], selezione["righe"])
        except Exception as errore:
            messagebox.showerror("Eliminazione non riuscita", str(errore), parent=self.finestra)
            return "break"
        self._annulla_selezione()
        self._sostituisci_documento(nuovo_documento, selezione["pagina"])
        self.stato.set("Testo eliminato. Ctrl+Z per annullare.")
        return "break"

    def _imposta_modalita(self, modalita: str, messaggio: bool = True) -> None:
        self._conferma_editor()
        self.modalita = modalita
        self.modalita_var.set(modalita)
        if not messaggio:
            return
        if modalita == "modifica":
            self.stato.set("Clicca sulla parola da modificare. Tasto destro su un testo per copiarne lo stile.")
        else:
            self.stato.set("Scegli font, dimensione e colore qui sopra, poi clicca nel punto in cui aggiungere testo.")

    # ------------------------------------------------------------------ editor sulla pagina

    def _apri_editor(
        self,
        indice: int,
        bersaglio: TestoPdf | None = None,
        punto: tuple[float, float] | None = None,
        riga: RigaPdf | None = None,
        x_clic: float | None = None,
    ) -> None:
        """Mostra una casella di testo sovrapposta alla riga, alla parola o al punto scelto."""
        self._chiudi_editor()
        self._annulla_selezione()
        x_pagina, y_pagina, larghezza_pagina, _ = self.disposizione[indice]
        scala = self.scala_pagina
        if riga is not None:
            conteggio: dict[int, int] = {}
            for carattere in riga.caratteri:
                conteggio[carattere.stile] = conteggio.get(carattere.stile, 0) + 1
            stile = riga.stili[max(conteggio, key=conteggio.get)]
            x = x_pagina + riga.rect.x0 * scala - 3
            y = y_pagina + riga.rect.y0 * scala - 2
            font = _font_tk(stile.font_fallback, stile.dimensione * scala)
            altezza_minima = abs(font[1]) * 1.35 + 4
            altezza = max(riga.rect.height * scala + 4, altezza_minima)
            y -= (altezza - (riga.rect.height * scala + 4)) / 2
            larghezza = max(riga.rect.width + 40, riga.limite_destro - riga.rect.x0) * scala + 6
            larghezza = min(larghezza, x_pagina + larghezza_pagina - x + 2)
            colore = _colore_hex(stile.colore)
            valore = riga.testo
        elif bersaglio is not None:
            x = x_pagina + bersaglio.rect.x0 * scala - 2
            y = y_pagina + bersaglio.rect.y0 * scala - 2
            font = _font_tk(bersaglio.font_fallback, bersaglio.dimensione * scala)
            # Il font Tk ha una dimensione minima: la casella deve poterlo contenere.
            altezza_minima = abs(font[1]) * 1.35 + 4
            altezza = max(bersaglio.rect.height * scala + 4, altezza_minima)
            y -= (altezza - (bersaglio.rect.height * scala + 4)) / 2
            spazio = bersaglio.origine[0] - bersaglio.rect.x0 + bersaglio.larghezza_massima
            larghezza = max(bersaglio.rect.width, spazio) * scala + 6
            colore = _colore_hex(bersaglio.colore)
            valore = bersaglio.testo
        else:
            stile_nuovo = self._stile_nuovo()
            dimensione = stile_nuovo.dimensione * scala
            x = x_pagina + punto[0] * scala - 2
            y = y_pagina + punto[1] * scala - dimensione - 2
            altezza = dimensione * 1.3 + 4
            larghezza = max(80, min(max(260, dimensione * 14) * scala, x_pagina + larghezza_pagina - x - 8))
            font = _font_tk(stile_nuovo.font_standard, dimensione)
            colore = _colore_hex(stile_nuovo.colore)
            valore = ""

        campo = tk.Entry(
            self.canvas,
            font=font,
            foreground=colore,
            background="white",
            insertbackground=colore,
            relief="flat",
            borderwidth=0,
            highlightthickness=2,
            highlightcolor=COLORE_SELEZIONE,
            highlightbackground=COLORE_SELEZIONE,
        )
        campo.insert(0, valore)
        if riga is not None:
            # Il cursore va dove si è cliccato; si può selezionare una parte col mouse o con Maiusc.
            campo.icursor(riga.indice_vicino(x_clic) if x_clic is not None else "end")
            campo.xview_moveto(0)
        else:
            campo.select_range(0, "end")
            campo.icursor("end")
        identificativo = self.canvas.create_window(
            x,
            y,
            window=campo,
            anchor="nw",
            width=round(larghezza),
            height=round(altezza),
            tags=("pagina", f"pagina{indice}", "editor"),
        )
        self.editor = {
            "campo": campo,
            "id": identificativo,
            "pagina": indice,
            "bersaglio": bersaglio,
            "riga": riga,
            "punto": punto,
            "valore_iniziale": valore,
        }
        campo.bind("<Return>", lambda _evento: self._conferma_editor())
        campo.bind("<KP_Enter>", lambda _evento: self._conferma_editor())
        campo.bind("<Escape>", lambda _evento: self._chiudi_editor())
        campo.bind("<FocusOut>", self._editor_perde_focus)
        campo.bind("<MouseWheel>", self._scroll_mouse)
        campo.bind("<Button-4>", lambda evento: self._scroll_mouse(evento, delta=120))
        campo.bind("<Button-5>", lambda evento: self._scroll_mouse(evento, delta=-120))
        campo.focus_set()
        self.canvas.delete("evidenzia")
        self._mostra_info_font(bersaglio)
        if riga is not None:
            self.stato.set("Modifica la riga: il testo dopo le aggiunte scorre a destra. "
                           "Seleziona una parte per cancellarla o riscriverla. Invio conferma, Esc annulla.")
        else:
            self.stato.set("Scrivi il testo direttamente sulla pagina: Invio conferma, Esc annulla.")

    def _editor_perde_focus(self, _evento) -> None:
        if self.editor is None or self._editor_occupato:
            return
        try:
            focus = self.finestra.focus_get()
        except (KeyError, tk.TclError):
            focus = None
        if focus is None:
            # La finestra ha perso il focus (es. cambio applicazione): la casella resta aperta.
            return
        if str(focus).startswith(str(self.riga_stile)):
            # Si sta cambiando lo stile del testo da aggiungere: la casella resta aperta.
            return
        self._conferma_editor()

    def _chiudi_editor(self) -> None:
        if self.editor is None:
            return
        editor, self.editor = self.editor, None
        self.canvas.delete(editor["id"])
        editor["campo"].destroy()
        self._mostra_info_font(None)

    def _conferma_editor(self) -> None:
        """Applica il testo scritto nella casella sulla pagina; in caso di errore la lascia aperta."""
        if self.editor is None or self._editor_occupato:
            return
        self._editor_occupato = True
        try:
            editor = self.editor
            valore = editor["campo"].get()
            bersaglio = editor["bersaglio"]
            riga = editor["riga"]
            if valore == editor["valore_iniziale"] or (bersaglio is None and riga is None and not valore.strip()):
                self._chiudi_editor()
                return
            usato_standard = False
            try:
                if riga is not None:
                    nuovo_documento, usato_standard = modifica_riga(self.documento, editor["pagina"], riga, valore)
                elif bersaglio is not None:
                    nuovo_documento = modifica_testo(self.documento, editor["pagina"], bersaglio, valore)
                else:
                    nuovo_documento, usato_standard = aggiungi_testo(
                        self.documento, editor["pagina"], editor["punto"], valore, self._stile_nuovo()
                    )
            except Exception as errore:
                messagebox.showerror("Modifica non applicata", str(errore), parent=self.finestra)
                editor["campo"].focus_set()
                return

            self._chiudi_editor()
            self._sostituisci_documento(nuovo_documento, editor["pagina"])
            if usato_standard:
                self.stato.set(
                    "Fatto. Il font del PDF non contiene tutte le lettere nuove: "
                    "per quelle parole è stato usato il font standard più simile."
                )
            else:
                self.stato.set("Modifica applicata. Usa «Salva copia…» o Ctrl+S per salvare il PDF modificato.")
        finally:
            self._editor_occupato = False

    # ------------------------------------------------------------------ annulla, ripeti, copia e incolla

    LIMITE_CRONOLOGIA = 50

    def _sostituisci_documento(self, nuovo_documento: pymupdf.Document, pagina: int | None) -> None:
        """Applica una modifica e ne conserva la versione precedente per Ctrl+Z."""
        self.cronologia.append(self.documento.tobytes())
        if len(self.cronologia) > self.LIMITE_CRONOLOGIA:
            del self.cronologia[0]
            self._cronologia_salvata -= 1
        self.rifai.clear()
        self.documento.close()
        self.documento = nuovo_documento
        self.modificato = True
        self._aggiorna_annulla()
        if pagina is None:
            self._ridisponi_mantenendo_vista()
        else:
            self._invalida_pagina(pagina)

    def _ridisponi_mantenendo_vista(self) -> None:
        """Ridispone le pagine (numero o ordine cambiato) senza perdere la posizione di lettura."""
        frazione = self.canvas.yview()[0]
        self._disponi_pagine()
        self.canvas.update_idletasks()
        self.canvas.yview_moveto(frazione)

    def _invalida_tutte(self) -> None:
        for indice in list(self.immagini):
            self.canvas.delete(f"immagine{indice}")
        self.immagini.clear()
        self.parole.clear()
        self.righe.clear()
        self.firme.clear()
        self._deseleziona_firma()
        self.ultimo_testo = None
        self.pannello_pagine.ricostruisci()
        self._pianifica_render()

    def _aggiorna_annulla(self) -> None:
        if hasattr(self, "pulsante_annulla"):
            self.pulsante_annulla.state(["!disabled"] if self.cronologia else ["disabled"])
            self.pulsante_ripeti.state(["!disabled"] if self.rifai else ["disabled"])

    def _ripristina(self, da: list[bytes], verso: list[bytes]) -> bool:
        if self.documento is None or not da:
            return False
        verso.append(self.documento.tobytes())
        dati = da.pop()
        self.documento.close()
        self.documento = pymupdf.open(stream=dati, filetype="pdf")
        self.modificato = len(self.cronologia) != self._cronologia_salvata
        self._aggiorna_annulla()
        self._ridisponi_mantenendo_vista()
        return True

    @staticmethod
    def _focus_su_testo(widget) -> bool:
        """Vero se il cursore è in una casella di testo (lì Ctrl+C/V/Z restano quelli normali)."""
        return isinstance(widget, (tk.Entry, ttk.Entry, tk.Text))

    def _annulla(self, _evento=None) -> str | None:
        if self.editor is not None:
            # Con la casella aperta, Ctrl+Z ripristina il testo di partenza della casella.
            campo = self.editor["campo"]
            campo.delete(0, "end")
            campo.insert(0, self.editor["valore_iniziale"])
            return "break"
        if self._focus_su_testo(self.finestra.focus_get()):
            return None
        if self._ripristina(self.cronologia, self.rifai):
            self.stato.set("Modifica annullata. Ctrl+Y per ripeterla.")
        else:
            self.stato.set("Niente da annullare.")
        return "break"

    def _ripeti(self, _evento=None) -> str | None:
        if self.editor is not None or self._focus_su_testo(self.finestra.focus_get()):
            return None
        if self._ripristina(self.rifai, self.cronologia):
            self.stato.set("Modifica ripetuta.")
        else:
            self.stato.set("Niente da ripetere.")
        return "break"

    def _copia(self, _evento=None) -> str | None:
        """Ctrl+C: copia negli appunti la parola sotto il mouse e ne prende lo stile per incollarla."""
        if self.editor is not None or self._focus_su_testo(self.finestra.focus_get()):
            return None  # copia normale dentro la casella di testo
        if self.selezione is not None:
            testo_copiato = testo_selezionato(self.selezione["righe"])
            self.finestra.clipboard_clear()
            self.finestra.clipboard_append(testo_copiato)
            self.stato.set("Testo selezionato copiato negli appunti.")
            return "break"
        testo = None
        if self.ultima_posizione is not None:
            testo = self._testo_sotto(*self.ultima_posizione)
        if testo is None:
            self.stato.set("Porta il mouse su una parola del PDF e premi Ctrl+C per copiarla.")
            return "break"
        self.finestra.clipboard_clear()
        self.finestra.clipboard_append(testo.testo)
        self._applica_stile(testo)
        self.stato.set(f"Copiato «{testo.testo}» con il suo stile: porta il mouse dove vuoi e premi Ctrl+V per incollarlo.")
        return "break"

    def _incolla(self, _evento=None) -> str | None:
        """Ctrl+V: incolla il testo degli appunti nel punto del mouse, con lo stile «Testo da aggiungere»."""
        if self.editor is not None or self._focus_su_testo(self.finestra.focus_get()):
            return None  # incolla normale dentro la casella di testo
        if self.documento is None:
            return "break"
        try:
            testo = self.finestra.clipboard_get()
        except tk.TclError:
            testo = ""
        testo = testo.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        if not testo.strip():
            self.stato.set("Gli appunti non contengono testo da incollare.")
            return "break"
        if self.ultima_posizione is None:
            self.stato.set("Porta il mouse sul punto della pagina in cui incollare, poi premi Ctrl+V.")
            return "break"
        indice, x, y = self.ultima_posizione
        try:
            nuovo_documento, usato_standard = aggiungi_testo(self.documento, indice, (x, y), testo, self._stile_nuovo())
        except Exception as errore:
            messagebox.showerror("Incolla non riuscito", str(errore), parent=self.finestra)
            return "break"
        self._sostituisci_documento(nuovo_documento, indice)
        avviso = " (font standard: il font del PDF non ha tutti i caratteri)" if usato_standard else ""
        self.stato.set(f"Testo incollato{avviso}. Ctrl+Z per annullare.")
        return "break"

    # ------------------------------------------------------------------ salvataggio e chiusura

    def _scorciatoia_salva(self, _evento=None) -> str:
        """Ctrl+S: la prima volta chiede dove salvare, poi aggiorna la stessa copia."""
        self._conferma_editor()
        if self.editor is not None:
            return "break"
        if self.documento is None:
            messagebox.showinfo("Nessun PDF", "Apri prima un PDF.")
            return "break"
        if self.percorso_salvataggio is None:
            self._salva_copia()
        else:
            self._scrivi_pdf(self.percorso_salvataggio, conferma=False)
        return "break"

    def _scrivi_pdf(self, destinazione: Path, conferma: bool = True) -> bool:
        if self.firmato:
            if not self.modificato and self.percorso_salvataggio == destinazione:
                self.stato.set("Il documento firmato è già salvato: non c'è niente da aggiornare.")
                return True
            if not messagebox.askyesno(
                "Documento firmato",
                "Questo PDF contiene una firma digitale.\n\nSalvandolo di nuovo (soprattutto se l'hai modificato) "
                "la firma non sarà più valida. Vuoi continuare?",
                icon="warning", parent=self.finestra,
            ):
                return False
        try:
            self.documento.save(str(destinazione), garbage=4, deflate=True)
        except Exception as errore:
            messagebox.showerror("Salvataggio non riuscito", str(errore))
            return False
        self.modificato = False
        self.documento_nuovo = False
        self._cronologia_salvata = len(self.cronologia)
        self.percorso_salvataggio = destinazione
        self.stato.set(f"Copia salvata: {destinazione}   (Ctrl+S per aggiornarla)")
        if conferma:
            messagebox.showinfo("PDF salvato", f"Copia salvata in:\n{destinazione}")
        return True

    def _salva_copia(self) -> None:
        self._conferma_editor()
        if self.editor is not None:
            return
        if self.documento is None or self.percorso_originale is None:
            messagebox.showinfo("Nessun PDF", "Apri prima un PDF.")
            return
        if self.documento_nuovo:
            nome = self.percorso_originale.name
        else:
            nome = f"{self.percorso_originale.stem}_modificato.pdf"
        percorso = filedialog.asksaveasfilename(
            title="Salva una copia del PDF",
            initialdir=str(self.percorso_originale.parent),
            initialfile=nome,
            defaultextension=".pdf",
            filetypes=[("File PDF", "*.pdf")],
        )
        if not percorso:
            return
        destinazione = Path(percorso).resolve()
        if not self.documento_nuovo and destinazione == self.percorso_originale.resolve():
            messagebox.showerror("Percorso non valido", "Scegli un nome diverso dall'originale.")
            return
        if destinazione.exists() and not messagebox.askyesno(
            "Sovrascrivi il file?", f"Il file esiste già:\n{destinazione}\n\nVuoi sostituirlo?"
        ):
            return
        self._scrivi_pdf(destinazione)

    def sposta_pagina(self, da: int, a: int) -> None:
        if self.documento is None or da == a:
            return
        self._conferma_editor()
        if self.editor is not None:
            return
        self._annulla_selezione()
        try:
            nuovo = sposta_pagina(self.documento, da, a)
        except Exception as errore:
            messagebox.showerror("Spostamento non riuscito", str(errore), parent=self.finestra)
            return
        self._sostituisci_documento(nuovo, None)
        self.pannello_pagine.seleziona(a, scorri=False)
        self.vai_a_pagina(a)
        self.stato.set(f"Pagina {da + 1} spostata in posizione {a + 1}. Ctrl+Z per annullare.")

    def elimina_pagina(self, indice: int) -> None:
        if self.documento is None:
            return
        self._conferma_editor()
        if self.editor is not None:
            return
        try:
            nuovo = elimina_pagina(self.documento, indice)
        except Exception as errore:
            messagebox.showerror("Eliminazione non riuscita", str(errore), parent=self.finestra)
            return
        self._annulla_selezione()
        self._sostituisci_documento(nuovo, None)
        self.pannello_pagine.seleziona(min(indice, self.documento.page_count - 1), scorri=False)
        self.stato.set(f"Pagina {indice + 1} eliminata. Ctrl+Z per annullare.")

    def vai_a_pagina(self, indice: int) -> None:
        if not self.disposizione or not (0 <= indice < len(self.disposizione)):
            return
        y = self.disposizione[indice][1] - MARGINE_SUPERIORE / 2
        self.canvas.yview_moveto(max(0.0, y / max(1, self.altezza_contenuto)))

    # ------------------------------------------------------------------ firma

    LARGHEZZA_FIRMA_PT = 150

    def _apri_firma(self) -> None:
        if self.documento is None:
            messagebox.showinfo("Nessun PDF", "Apri prima il PDF da firmare.")
            return
        self._conferma_editor()
        if self.editor is not None:
            return
        FinestraFirma(self)

    def inizia_firma(self, immagine, firmatario=None, motivo: str = "", luogo: str = "") -> None:
        """Dopo la finestra Firma: la firma segue il mouse finché non la si posiziona."""
        self._annulla_selezione()
        self.firma_in_corso = {
            "immagine": immagine,
            "png": firma.png(immagine),
            "rapporto": immagine.height / max(1, immagine.width),
            "firmatario": firmatario,
            "motivo": motivo,
            "luogo": luogo,
            "foto": None,
            "foto_scala": None,
        }
        self.canvas.configure(cursor="crosshair")
        self.stato.set("Clicca sulla pagina dove mettere la firma, oppure trascina per sceglierne la dimensione. "
                       "Esc per annullare.")

    def _annulla_firma(self) -> None:
        if self.firma_in_corso is not None:
            self.firma_in_corso = None
            self.canvas.delete("anteprima_firma")
            self.canvas.configure(cursor="")
            self.stato.set("Firma annullata.")

    def _rettangolo_firma(self, evento, inizio=None) -> tuple[int, pymupdf.Rect] | None:
        """Rettangolo (in punti PDF) della firma: centrato sul mouse, o quello trascinato."""
        dati = self.firma_in_corso
        if inizio is None:
            posizione = self._posizione_pagina(evento)
            if posizione is None:
                return None
            indice, x, y = posizione
            larghezza = self.LARGHEZZA_FIRMA_PT
            altezza = larghezza * dati["rapporto"]
            return indice, pymupdf.Rect(x - larghezza / 2, y - altezza / 2, x + larghezza / 2, y + altezza / 2)
        class _Punto:
            def __init__(self, x, y):
                self.x, self.y = x, y
        a = self._posizione_pagina(_Punto(inizio["x"], inizio["y"]))
        if a is None:
            return None
        indice = a[0]
        x_pagina, y_pagina, _, _ = self.disposizione[indice]
        bx = (self.canvas.canvasx(evento.x) - x_pagina) / self.scala_pagina
        larghezza = max(30.0, abs(bx - a[1]))
        altezza = larghezza * dati["rapporto"]
        x0 = a[1] if bx >= a[1] else a[1] - larghezza
        by = (self.canvas.canvasy(evento.y) - y_pagina) / self.scala_pagina
        y0 = a[2] if by >= a[2] else a[2] - altezza
        return indice, pymupdf.Rect(x0, y0, x0 + larghezza, y0 + altezza)

    def _anteprima_firma(self, evento, inizio=None) -> None:
        self.canvas.delete("anteprima_firma")
        risultato = self._rettangolo_firma(evento, inizio)
        if risultato is None:
            return
        indice, rect = risultato
        x0, y0, x1, y1 = self._rettangolo_canvas(indice, rect)
        larghezza = max(1, round(x1 - x0))
        dati = self.firma_in_corso
        if dati["foto"] is None or dati["foto_scala"] != larghezza:
            anteprima = dati["immagine"].resize((larghezza, max(1, round(larghezza * dati["rapporto"]))),
                                                Image.LANCZOS)
            dati["foto"] = ImageTk.PhotoImage(anteprima)
            dati["foto_scala"] = larghezza
        self.canvas.create_image(x0, y0, image=dati["foto"], anchor="nw", tags="anteprima_firma")
        self.canvas.create_rectangle(x0, y0, x1, y1, outline=COLORE_SELEZIONE, dash=(4, 2), tags="anteprima_firma")

    def _posiziona_firma(self, evento, inizio=None) -> None:
        risultato = self._rettangolo_firma(evento, inizio)
        if risultato is None:
            self.stato.set("Clicca dentro una pagina per mettere la firma (Esc per annullare).")
            return
        indice, rect = risultato
        dati = self.firma_in_corso
        self.firma_in_corso = None
        self.canvas.delete("anteprima_firma")
        self.canvas.configure(cursor="")
        try:
            copia, nuova = inserisci_firma(self.documento, indice, rect, dati["png"])
        except Exception as errore:
            messagebox.showerror("Firma non inserita", str(errore), parent=self.finestra)
            return
        self._sostituisci_documento(copia, indice)
        if dati["firmatario"] is None:
            self._seleziona_firma(indice, nuova)
            self.stato.set("Firma inserita: trascinala per spostarla, usa la maniglia in basso a destra per "
                           "ridimensionarla, Canc per eliminarla. Ctrl+S per salvare.")
            return
        self._salva_firmato(dati)

    # ------------------------------------------------------------------ firme già posizionate

    LATO_MANIGLIA_PX = 10

    def _firme_pagina(self, indice: int) -> list[FirmaPdf]:
        if indice not in self.firme:
            try:
                self.firme[indice] = firme_pagina(self.documento, indice)
            except Exception:
                self.firme[indice] = []
        return self.firme[indice]

    def _firma_sotto(self, indice: int, x: float, y: float) -> FirmaPdf | None:
        punto = pymupdf.Point(x, y)
        for firma_pdf in reversed(self._firme_pagina(indice)):  # l'ultima inserita è sopra
            if firma_pdf.rect.contains(punto):
                return firma_pdf
        return None

    def _e_firma_selezionata(self, indice: int, firma_pdf: FirmaPdf) -> bool:
        dati = self.firma_selezionata
        return dati is not None and dati["pagina"] == indice and dati["firma"] == firma_pdf

    def _seleziona_firma(self, indice: int, firma_pdf: FirmaPdf) -> None:
        if self._e_firma_selezionata(indice, firma_pdf):
            return
        self.firma_selezionata = {"pagina": indice, "firma": firma_pdf, "immagine": None,
                                  "foto": None, "foto_scala": None}
        self._disegna_firma_selezionata()
        self.canvas.focus_set()
        self.stato.set("Firma selezionata: trascinala per spostarla, maniglia in basso a destra per "
                       "ridimensionarla, Canc per eliminarla, Esc per deselezionarla.")

    def _deseleziona_firma(self) -> None:
        if self.firma_selezionata is not None:
            self.firma_selezionata = None
            self.canvas.delete("firma_selezionata")
            self.canvas.delete("anteprima_sposta_firma")

    def _disegna_firma_selezionata(self) -> None:
        self.canvas.delete("firma_selezionata")
        dati = self.firma_selezionata
        if dati is None or dati["pagina"] >= len(self.disposizione):
            return
        x0, y0, x1, y1 = self._rettangolo_canvas(dati["pagina"], dati["firma"].rect)
        self.canvas.create_rectangle(x0, y0, x1, y1, outline=COLORE_SELEZIONE, width=2, dash=(5, 3),
                                     tags="firma_selezionata")
        lato = self.LATO_MANIGLIA_PX * self.scala_ui / 2
        self.canvas.create_rectangle(x1 - lato, y1 - lato, x1 + lato, y1 + lato, fill="white",
                                     outline=COLORE_SELEZIONE, width=2, tags="firma_selezionata")

    def _su_maniglia_firma(self, evento) -> bool:
        dati = self.firma_selezionata
        if dati is None or dati["pagina"] >= len(self.disposizione):
            return False
        _, _, x1, y1 = self._rettangolo_canvas(dati["pagina"], dati["firma"].rect)
        lato = self.LATO_MANIGLIA_PX * self.scala_ui / 2 + 3
        return (abs(self.canvas.canvasx(evento.x) - x1) <= lato
                and abs(self.canvas.canvasy(evento.y) - y1) <= lato)

    def _rettangolo_sposta_firma(self, evento, inizio) -> pymupdf.Rect:
        dati = self.firma_selezionata
        rect = dati["firma"].rect
        dx = (evento.x - inizio["x"]) / self.scala_pagina
        dy = (evento.y - inizio["y"]) / self.scala_pagina
        pagina = self.documento[dati["pagina"]].rect
        if inizio["sposta_firma"] == "ridimensiona":
            rapporto = rect.height / max(rect.width, 0.1)
            larghezza = max(20.0, rect.width + max(dx, dy / max(rapporto, 0.01)))
            larghezza = min(larghezza, pagina.width - rect.x0, (pagina.height - rect.y0) / max(rapporto, 0.01))
            return pymupdf.Rect(rect.x0, rect.y0, rect.x0 + larghezza, rect.y0 + larghezza * rapporto)
        # Spostamento: la firma resta dentro la pagina.
        dx = min(max(dx, -rect.x0), pagina.width - rect.x1)
        dy = min(max(dy, -rect.y0), pagina.height - rect.y1)
        return pymupdf.Rect(rect.x0 + dx, rect.y0 + dy, rect.x1 + dx, rect.y1 + dy)

    def _anteprima_sposta_firma(self, evento, inizio) -> None:
        dati = self.firma_selezionata
        if dati is None:
            return
        self.canvas.delete("anteprima_sposta_firma")
        rect = self._rettangolo_sposta_firma(evento, inizio)
        x0, y0, x1, y1 = self._rettangolo_canvas(dati["pagina"], rect)
        larghezza = max(1, round(x1 - x0))
        altezza = max(1, round(y1 - y0))
        if dati["immagine"] is None:
            try:
                pixmap = pymupdf.Pixmap(self.documento, dati["firma"].xref)
                if not pixmap.alpha:
                    tipo, valore = self.documento.xref_get_key(dati["firma"].xref, "SMask")
                    if tipo == "xref":
                        pixmap = pymupdf.Pixmap(pixmap, pymupdf.Pixmap(self.documento, int(valore.split()[0])))
                dati["immagine"] = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGBA")
            except Exception:
                dati["immagine"] = False
        if dati["immagine"]:
            if dati["foto_scala"] != (larghezza, altezza):
                dati["foto"] = ImageTk.PhotoImage(dati["immagine"].resize((larghezza, altezza), Image.LANCZOS))
                dati["foto_scala"] = (larghezza, altezza)
            self.canvas.create_image(x0, y0, image=dati["foto"], anchor="nw", tags="anteprima_sposta_firma")
        self.canvas.create_rectangle(x0, y0, x1, y1, outline=COLORE_SELEZIONE, width=2, dash=(5, 3),
                                     tags="anteprima_sposta_firma")

    def _applica_sposta_firma(self, evento, inizio) -> None:
        dati = self.firma_selezionata
        self.canvas.delete("anteprima_sposta_firma")
        if dati is None:
            return
        rect = self._rettangolo_sposta_firma(evento, inizio)
        vecchio = dati["firma"].rect
        if abs(rect.x0 - vecchio.x0) + abs(rect.y0 - vecchio.y0) + abs(rect.x1 - vecchio.x1) \
                + abs(rect.y1 - vecchio.y1) < 0.5:
            return
        indice = dati["pagina"]
        try:
            nuovo_documento, nuova = sposta_firma(self.documento, indice, dati["firma"], rect)
        except Exception as errore:
            messagebox.showerror("Firma non spostata", str(errore), parent=self.finestra)
            return
        self._sostituisci_documento(nuovo_documento, indice)
        self._seleziona_firma(indice, nuova)
        azione = "ridimensionata" if inizio["sposta_firma"] == "ridimensiona" else "spostata"
        self.stato.set(f"Firma {azione}. Ctrl+Z per annullare; Canc per eliminarla.")

    def _salva_firmato(self, dati: dict) -> None:
        """Firma digitalmente il PDF (ultimo passo) e lo salva subito su file."""
        base = self.percorso_originale
        nome = f"{base.stem}_firmato.pdf" if not self.documento_nuovo else f"{base.stem}_firmato.pdf"
        percorso = filedialog.asksaveasfilename(
            title="Salva il PDF firmato digitalmente",
            initialdir=str(base.parent),
            initialfile=nome,
            defaultextension=".pdf",
            filetypes=[("File PDF", "*.pdf")],
            parent=self.finestra,
        )
        if not percorso:
            self.stato.set("Firma digitale non applicata (salvataggio annullato). La firma grafica resta sulla pagina.")
            return
        destinazione = Path(percorso).resolve()
        if not self.documento_nuovo and destinazione == base.resolve():
            messagebox.showerror("Percorso non valido", "Scegli un nome diverso dall'originale.", parent=self.finestra)
            return
        try:
            self.finestra.configure(cursor="watch")
            self.finestra.update_idletasks()
            dati_pdf = self.documento.tobytes(garbage=3, deflate=True)
            firmati = firma.firma_con_certificato(dati_pdf, dati["firmatario"], dati["motivo"], dati["luogo"])
            destinazione.write_bytes(firmati)
        except Exception as errore:
            messagebox.showerror("Firma digitale non riuscita", str(errore), parent=self.finestra)
            return
        finally:
            self.finestra.configure(cursor="")
        # Il documento aperto diventa quello firmato (stesso contenuto, con la firma digitale).
        self.documento.close()
        self.documento = pymupdf.open(stream=firmati, filetype="pdf")
        self._invalida_tutte()
        self.firmato = True
        self.modificato = False
        self.documento_nuovo = False
        self._cronologia_salvata = len(self.cronologia)
        self.percorso_salvataggio = destinazione
        titolare = firma.nome_titolare(dati["firmatario"])
        self.stato.set(f"PDF firmato digitalmente ({titolare}) e salvato in {destinazione.name}.")
        messagebox.showinfo(
            "PDF firmato",
            f"Il PDF è stato firmato digitalmente e salvato in:\n{destinazione}\n\nFirmatario: {titolare}\n\n"
            "Non modificare più questo file: qualsiasi modifica renderebbe la firma non valida.",
            parent=self.finestra,
        )

    def _unisci_pdf(self) -> None:
        """Apre la finestra per unire più PDF; il risultato si apre nell'editor."""
        self._conferma_editor()
        if self.editor is not None:
            return
        FinestraUnisci(self)

    def _apri_unione(self, documento: pymupdf.Document, cartella: Path, pagine: int, file: int) -> None:
        self._carica_documento(documento, cartella / "PDF_unito.pdf")
        self.documento_nuovo = True
        self.modificato = True
        self.finestra.title("Editor visuale PDF – PDF unito (non salvato)")
        self.stato.set(f"Uniti {file} PDF ({pagine} pagine). Puoi modificarlo; Ctrl+S per salvarlo.")

    def _stampa(self, _evento=None) -> str:
        """Stampa il documento così com'è in memoria, modifiche comprese."""
        self._conferma_editor()
        if self.editor is not None:
            return "break"
        if self.documento is None or self.percorso_originale is None:
            messagebox.showinfo("Nessun PDF", "Apri prima un PDF.")
            return "break"
        scelta = messagebox.askyesnocancel(
            "Stampa",
            "Vuoi stampare subito sulla stampante predefinita?\n\n"
            "Sì: stampa sulla stampante predefinita.\n"
            "No: apri il PDF nel visualizzatore per scegliere stampante e opzioni.",
            parent=self.finestra,
        )
        if scelta is None:
            return "break"
        cartella = Path(tempfile.gettempdir()) / "EditorPDF"
        cartella.mkdir(exist_ok=True)
        percorso = cartella / f"{self.percorso_originale.stem}_stampa.pdf"
        try:
            self.documento.save(str(percorso), garbage=3, deflate=True)
        except Exception as errore:
            messagebox.showerror("Stampa non riuscita", f"Impossibile preparare il file da stampare:\n{errore}")
            return "break"
        try:
            if scelta:
                self._invia_in_stampa(percorso)
                self.stato.set("Documento inviato alla stampante predefinita.")
            else:
                self._apri_con_sistema(percorso)
                self.stato.set("PDF aperto nel visualizzatore: stampa da lì con Ctrl+P.")
        except (OSError, subprocess.SubprocessError):
            # Il programma PDF predefinito (es. Edge) non supporta la stampa diretta: lo si apre.
            try:
                self._apri_con_sistema(percorso)
                self.stato.set("Stampa diretta non disponibile: PDF aperto nel visualizzatore, stampa da lì con Ctrl+P.")
            except OSError as errore:
                messagebox.showerror("Stampa non riuscita", str(errore))
        return "break"

    @staticmethod
    def _invia_in_stampa(percorso: Path) -> None:
        if sys.platform.startswith("win"):
            os.startfile(str(percorso), "print")  # type: ignore[attr-defined]
        elif shutil.which("lp"):
            subprocess.run(["lp", str(percorso)], check=True)
        else:
            raise OSError("Comando di stampa non disponibile.")

    @staticmethod
    def _apri_con_sistema(percorso: Path) -> None:
        if sys.platform.startswith("win"):
            os.startfile(str(percorso))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(percorso)])
        else:
            subprocess.Popen(["xdg-open", str(percorso)])

    def _chiudi(self) -> None:
        if not self._chiedi_di_scartare():
            return
        self._chiudi_editor()
        if self.documento is not None:
            self.documento.close()
        self.finestra.destroy()


def _percorso_risorsa(nome: str) -> Path:
    """Percorso di un file in assets/, sia da sorgente sia dentro l'eseguibile PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / nome


def _imposta_icona(finestra: tk.Tk) -> None:
    try:
        if sys.platform.startswith("win") and _percorso_risorsa("icona.ico").exists():
            finestra.iconbitmap(default=str(_percorso_risorsa("icona.ico")))
        elif _percorso_risorsa("icona.png").exists():
            icona = tk.PhotoImage(file=str(_percorso_risorsa("icona.png")))
            finestra.iconphoto(True, icona)
            finestra._icona = icona  # evita che l'immagine venga liberata
    except tk.TclError:
        pass


def main() -> None:
    if "--autotest-firma" in sys.argv:
        # Controllo usato dalla build: firma un PDF di prova senza aprire finestre.
        try:
            esito = firma.autotest()
        except Exception as errore:  # pragma: no cover - diagnostica della build
            print("Autotest firma non riuscito:", repr(errore))
            raise SystemExit(1)
        print("Autotest firma:", "OK" if esito else "FALLITO")
        raise SystemExit(0 if esito else 1)
    if sys.platform.startswith("win"):
        try:
            # Su Windows l'icona nella barra delle applicazioni è quella dell'app, non di Python.
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ModificaPDF.EditorPDF")
        except Exception:
            pass
        try:
            # Interfaccia nitida sugli schermi ad alta risoluzione (niente testo sfocato).
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    finestra = tk.Tk()
    _imposta_icona(finestra)
    EditorPdf(finestra)
    finestra.mainloop()


if __name__ == "__main__":
    main()
