"""Editor visuale per modificare righe di testo nei PDF."""

from __future__ import annotations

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
    import pymupdf
    from PIL import Image, ImageTk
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

from pdf_replacer import (
    FAMIGLIE_STANDARD,
    StileTesto,
    TestoPdf,
    aggiungi_testo,
    modifica_testo,
    parole_testo,
    stile_da_testo,
)

MARGINE_SUPERIORE = 20
MARGINE_LATERALE = 24
SPAZIO_TRA_PAGINE = 24
COLORE_SELEZIONE = "#1687ff"
COLORE_SFONDO = "#f3f4f6"
COLORE_BARRA = "#fbfbfc"
COLORE_BORDO = "#d5d9e0"
COLORE_INFO = "#eef3fa"
COLORE_AREA = "#8a9099"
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


class EditorPdf:
    def __init__(self, finestra: tk.Tk) -> None:
        self.finestra = finestra
        self.finestra.title("Editor visuale PDF")
        self.finestra.geometry("1120x820")
        self.finestra.minsize(760, 560)
        self.finestra.protocol("WM_DELETE_WINDOW", self._chiudi)

        self.documento: pymupdf.Document | None = None
        self.percorso_originale: Path | None = None
        self.modificato = False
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
        """Tema chiaro e uniforme per barra, pulsanti e riquadri."""
        stile = ttk.Style(self.finestra)
        if "clam" in stile.theme_names():
            stile.theme_use("clam")
        famiglia = "Segoe UI" if "Segoe UI" in tkfont.families(self.finestra) else "TkDefaultFont"
        self.font_ui = (famiglia, 10)
        self.font_ui_grassetto = (famiglia, 10, "bold")
        self.finestra.configure(background=COLORE_SFONDO)
        self.finestra.option_add("*Menu.font", self.font_ui)

        stile.configure(".", font=self.font_ui, background=COLORE_SFONDO)
        stile.configure("Barra.TFrame", background=COLORE_BARRA)
        stile.configure("Barra.TLabel", background=COLORE_BARRA, foreground=COLORE_TESTO)
        stile.configure("Gruppo.TLabel", background=COLORE_BARRA, foreground=COLORE_TESTO_SECONDARIO, font=(famiglia, 8))
        stile.configure("Barra.TSeparator", background=COLORE_BORDO)

        comune = {"padding": (10, 5), "width": 0, "borderwidth": 1, "focuscolor": COLORE_BARRA, "relief": "flat"}
        stile.configure("Strumento.TButton", background=COLORE_BARRA, bordercolor=COLORE_BARRA,
                        lightcolor=COLORE_BARRA, darkcolor=COLORE_BARRA, foreground=COLORE_TESTO, **comune)
        stile.map("Strumento.TButton",
                  background=[("pressed", "#d6dbe3"), ("active", "#e8ecf2")],
                  bordercolor=[("active", COLORE_BORDO)])
        stile.configure("Attivo.TButton", background="#e3efff", bordercolor=COLORE_SELEZIONE,
                        lightcolor="#e3efff", darkcolor="#e3efff", foreground="#0b5cc2", **comune)
        stile.map("Attivo.TButton", background=[("pressed", "#cfe3ff"), ("active", "#d8e9ff")])
        stile.configure("Primario.TButton", background=COLORE_SELEZIONE, bordercolor=COLORE_SELEZIONE,
                        lightcolor=COLORE_SELEZIONE, darkcolor=COLORE_SELEZIONE, foreground="white",
                        font=self.font_ui_grassetto, **comune)
        stile.map("Primario.TButton", background=[("pressed", "#0b5cc2"), ("active", "#3a9bff")])
        stile.configure("Zoom.TButton", padding=(6, 5), width=2, background=COLORE_BARRA, bordercolor=COLORE_BORDO,
                        lightcolor=COLORE_BARRA, darkcolor=COLORE_BARRA, focuscolor=COLORE_BARRA)
        stile.map("Zoom.TButton", background=[("pressed", "#d6dbe3"), ("active", "#e8ecf2")])

        stile.configure("Info.TFrame", background=COLORE_INFO)
        stile.configure("Info.TLabel", background=COLORE_INFO, foreground=COLORE_TESTO_SECONDARIO)
        stile.configure("InfoTitolo.TLabel", background=COLORE_INFO, foreground=COLORE_TESTO, font=self.font_ui_grassetto)
        stile.configure("Info.TCheckbutton", background=COLORE_INFO, foreground=COLORE_TESTO, focuscolor=COLORE_INFO)
        stile.map("Info.TCheckbutton", background=[("active", COLORE_INFO)])
        stile.configure("InfoValore.TLabel", background=COLORE_INFO, foreground=COLORE_TESTO, font=self.font_ui_grassetto)
        stile.configure("Stato.TFrame", background=COLORE_BARRA)
        stile.configure("Stato.TLabel", background=COLORE_BARRA, foreground=COLORE_TESTO_SECONDARIO)

    def _crea_menu(self) -> None:
        menu = tk.Menu(self.finestra)
        menu_file = tk.Menu(menu, tearoff=False)
        menu_file.add_command(label="Apri PDF…", accelerator="Ctrl+O", command=self._apri_pdf)
        menu_file.add_separator()
        menu_file.add_command(label="Salva", accelerator="Ctrl+S", command=self._scorciatoia_salva)
        menu_file.add_command(label="Salva copia con nome…", accelerator="Ctrl+Maiusc+S", command=self._salva_copia)
        menu_file.add_separator()
        menu_file.add_command(label="Stampa…", accelerator="Ctrl+P", command=self._stampa)
        menu_file.add_separator()
        menu_file.add_command(label="Esci", command=self._chiudi)
        menu.add_cascade(label="File", menu=menu_file)

        menu_modifica = tk.Menu(menu, tearoff=False)
        menu_modifica.add_radiobutton(label="Modifica testo", accelerator="Ctrl+E", variable=self.modalita_var,
                                      value="modifica", command=lambda: self._imposta_modalita("modifica"))
        menu_modifica.add_radiobutton(label="Aggiungi testo", accelerator="Ctrl+T", variable=self.modalita_var,
                                      value="aggiungi", command=lambda: self._imposta_modalita("aggiungi"))
        menu.add_cascade(label="Modifica", menu=menu_modifica)

        menu_vista = tk.Menu(menu, tearoff=False)
        menu_vista.add_command(label="Ingrandisci", accelerator="Ctrl++  /  Ctrl+rotella", command=lambda: self._cambia_zoom(1.18))
        menu_vista.add_command(label="Riduci", accelerator="Ctrl+−", command=lambda: self._cambia_zoom(0.85))
        menu_vista.add_command(label="Adatta alla larghezza", accelerator="Ctrl+0", command=self._zoom_adatta)
        menu.add_cascade(label="Visualizza", menu=menu_vista)
        self.finestra.configure(menu=menu)

    def _crea_interfaccia(self) -> None:
        self._imposta_stile()
        self.modalita_var = tk.StringVar(value=self.modalita)
        self._crea_menu()

        barra = ttk.Frame(self.finestra, style="Barra.TFrame", padding=(12, 8))
        barra.pack(fill="x")

        def separatore() -> None:
            ttk.Separator(barra, orient="vertical", style="Barra.TSeparator").pack(side="left", fill="y", padx=12, pady=2)

        ttk.Button(barra, text="Apri…", style="Strumento.TButton", command=self._apri_pdf).pack(side="left")
        self.pulsante_salva = ttk.Button(barra, text="Salva", style="Strumento.TButton", command=self._scorciatoia_salva)
        self.pulsante_salva.pack(side="left", padx=(4, 0))
        ttk.Button(barra, text="Stampa", style="Strumento.TButton", command=self._stampa).pack(side="left", padx=(4, 0))
        separatore()

        self.pulsante_modifica = ttk.Button(
            barra, text="\u270e  Modifica testo", style="Attivo.TButton",
            command=lambda: self._imposta_modalita("modifica"),
        )
        self.pulsante_modifica.pack(side="left")
        self.pulsante_aggiungi = ttk.Button(
            barra, text="\uff0b  Aggiungi testo", style="Strumento.TButton",
            command=lambda: self._imposta_modalita("aggiungi"),
        )
        self.pulsante_aggiungi.pack(side="left", padx=(4, 0))
        separatore()

        ttk.Button(barra, text="\u2212", style="Zoom.TButton", command=lambda: self._cambia_zoom(0.85)).pack(side="left")
        self.etichetta_zoom = ttk.Label(barra, text="100%", width=6, anchor="center", style="Barra.TLabel")
        self.etichetta_zoom.pack(side="left")
        ttk.Button(barra, text="+", style="Zoom.TButton", command=lambda: self._cambia_zoom(1.18)).pack(side="left")
        separatore()

        self.etichetta_pagina = ttk.Label(barra, text="Nessun PDF aperto", style="Barra.TLabel")
        self.etichetta_pagina.pack(side="left")

        ttk.Button(barra, text="Salva copia…", style="Primario.TButton", command=self._salva_copia).pack(side="right")
        tk.Frame(self.finestra, height=1, background=COLORE_BORDO).pack(fill="x")

        # Riquadro con le informazioni sul carattere del testo selezionato.
        riquadro_font = ttk.Frame(self.finestra, style="Info.TFrame", padding=(14, 6))
        riquadro_font.pack(fill="x")
        riga_info = ttk.Frame(riquadro_font, style="Info.TFrame")
        # Le etichette stanno in una colonna a sé, larga quanto la più lunga: così non vengono
        # mai tagliate o coperte, qualunque sia il carattere del sistema.
        riquadro_font.columnconfigure(1, weight=1)
        ttk.Label(riquadro_font, text="Testo nel PDF", style="InfoTitolo.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 14))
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
        self._crea_riga_stile(riquadro_font)
        tk.Frame(self.finestra, height=1, background=COLORE_BORDO).pack(fill="x")

    def _crea_riga_stile(self, contenitore: ttk.Frame) -> None:
        """Controlli per scegliere font, dimensione, stile e colore del testo da aggiungere."""
        self.riga_stile = ttk.Frame(contenitore, style="Info.TFrame")
        self.riga_stile.grid(row=1, column=1, sticky="ew", pady=(6, 0))
        ttk.Label(contenitore, text="Testo da aggiungere", style="InfoTitolo.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 14), pady=(6, 0))

        self.var_font = tk.StringVar(value="Helvetica")
        self.combo_font = ttk.Combobox(self.riga_stile, textvariable=self.var_font, state="readonly", width=24,
                                       values=list(FAMIGLIE_STANDARD))
        self.combo_font.pack(side="left")

        self.var_dimensione = tk.StringVar(value="12")
        ttk.Spinbox(self.riga_stile, from_=4, to=144, increment=0.5, width=5,
                    textvariable=self.var_dimensione).pack(side="left", padx=(8, 2))
        ttk.Label(self.riga_stile, text="pt", style="Info.TLabel").pack(side="left", padx=(0, 10))

        self.var_grassetto = tk.BooleanVar(value=False)
        self.var_corsivo = tk.BooleanVar(value=False)
        self.check_grassetto = ttk.Checkbutton(self.riga_stile, text="Grassetto", variable=self.var_grassetto,
                                               style="Info.TCheckbutton")
        self.check_grassetto.pack(side="left", padx=(0, 6))
        self.check_corsivo = ttk.Checkbutton(self.riga_stile, text="Corsivo", variable=self.var_corsivo,
                                             style="Info.TCheckbutton")
        self.check_corsivo.pack(side="left", padx=(0, 10))

        self.colore_nuovo = "#000000"
        ttk.Label(self.riga_stile, text="Colore", style="Info.TLabel").pack(side="left", padx=(0, 5))
        self.pulsante_colore = tk.Frame(self.riga_stile, width=22, height=18, background=self.colore_nuovo,
                                        highlightthickness=1, highlightbackground=COLORE_BORDO, cursor="hand2")
        self.pulsante_colore.pack(side="left", padx=(0, 14))
        self.pulsante_colore.bind("<Button-1>", lambda _evento: self._scegli_colore())

        ttk.Button(self.riga_stile, text="Copia stile dal testo", style="Strumento.TButton",
                   command=self._copia_stile_ultimo).pack(side="left")
        ttk.Label(self.riga_stile, text="(o tasto destro su un testo)", style="Info.TLabel").pack(side="left", padx=(6, 0))

        for variabile in (self.var_font, self.var_dimensione, self.var_grassetto, self.var_corsivo):
            variabile.trace_add("write", lambda *_argomenti: self._stile_cambiato())

        area = ttk.Frame(self.finestra)
        area.pack(fill="both", expand=True)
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
        self.canvas.bind("<Button-1>", self._clic_canvas)
        self.canvas.bind("<Motion>", self._movimento_mouse)
        self.canvas.bind("<MouseWheel>", self._scroll_mouse)
        self.canvas.bind("<Configure>", self._canvas_ridimensionato)
        self.canvas.bind("<Leave>", self._mouse_uscito)
        self.canvas.bind("<Button-3>", self._copia_stile_clic)
        self.finestra.bind("<Prior>", lambda _evento: self.canvas.yview_scroll(-1, "pages"))
        self.finestra.bind("<Next>", lambda _evento: self.canvas.yview_scroll(1, "pages"))
        for sequenza in ("<Control-s>", "<Control-S>"):
            self.finestra.bind(sequenza, self._scorciatoia_salva)
        for sequenza in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            self.finestra.bind(sequenza, lambda _evento: self._cambia_zoom(1.18))
        for sequenza in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.finestra.bind(sequenza, lambda _evento: self._cambia_zoom(0.85))
        # Linux/X11 invia la rotella come Button-4/5.
        self.canvas.bind("<Button-4>", lambda evento: self._scroll_mouse(evento, delta=120))
        self.canvas.bind("<Button-5>", lambda evento: self._scroll_mouse(evento, delta=-120))

        for sequenza in ("<Control-o>", "<Control-O>"):
            self.finestra.bind(sequenza, lambda _evento: self._apri_pdf())
        self.finestra.bind("<Control-Shift-S>", lambda _evento: self._salva_copia())
        for sequenza in ("<Control-p>", "<Control-P>"):
            self.finestra.bind(sequenza, self._stampa)
        self.finestra.bind("<Control-0>", lambda _evento: self._zoom_adatta())
        for sequenza in ("<Control-e>", "<Control-E>"):
            self.finestra.bind(sequenza, lambda _evento: self._imposta_modalita("modifica"))
        for sequenza in ("<Control-t>", "<Control-T>"):
            self.finestra.bind(sequenza, lambda _evento: self._imposta_modalita("aggiungi"))

        self.stato = tk.StringVar(value="Apri un PDF. Clicca su una parola per modificarla.")
        barra_stato = ttk.Frame(self.finestra, style="Stato.TFrame", padding=(12, 4))
        barra_stato.pack(fill="x", side="bottom", before=area)
        ttk.Label(barra_stato, textvariable=self.stato, style="Stato.TLabel", anchor="w").pack(side="left", fill="x", expand=True)
        ttk.Label(barra_stato, text="Ctrl+rotella: zoom   ·   Ctrl+S: salva   ·   Ctrl+P: stampa", style="Stato.TLabel").pack(side="right")
        self._mostra_info_font(None)

    def _mostra_istruzioni(self) -> None:
        self.canvas.create_text(
            24,
            26,
            anchor="nw",
            fill="white",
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
        self.stato.set(
            f"Aperto {self.percorso_originale.name}. Clicca su una parola per modificarla."
        )

    def _carica_documento(self, documento: pymupdf.Document, percorso: Path) -> None:
        self._chiudi_editor()
        if self.documento is not None:
            self.documento.close()
        self.documento = documento
        self.percorso_originale = percorso
        self.percorso_salvataggio = None
        self.modificato = False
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
            self.canvas.create_rectangle(
                MARGINE_LATERALE,
                y,
                MARGINE_LATERALE + larghezza_px,
                y + altezza_px,
                fill="white",
                outline="#4a4a4a",
                tags=("pagina", f"pagina{indice}"),
            )
            y += altezza_px + SPAZIO_TRA_PAGINE
        self.larghezza_contenuto = round(larghezza_massima * self.scala_pagina) + 2 * MARGINE_LATERALE
        self.etichetta_zoom.configure(text=f"{round(self.zoom * 100)}%")
        self.altezza_contenuto = y - SPAZIO_TRA_PAGINE + MARGINE_SUPERIORE
        self._centra_pagine()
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

        if self.editor is None or self.editor["bersaglio"] is not None:
            return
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
        posizione = self._posizione_pagina(evento)
        self.canvas.delete("evidenzia")
        if posizione is None:
            self.canvas.configure(cursor="")
            self._mostra_info_font(None)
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
        if testo is None:
            self.canvas.configure(cursor="")
            return
        self.canvas.configure(cursor="hand2")
        self.canvas.create_rectangle(
            *self._rettangolo_canvas(posizione[0], testo.rect),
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
        if testo is not None:
            self._apri_editor(indice, bersaglio=testo)

    def _imposta_modalita(self, modalita: str, messaggio: bool = True) -> None:
        self._conferma_editor()
        self.modalita = modalita
        self.modalita_var.set(modalita)
        self.pulsante_modifica.configure(style="Attivo.TButton" if modalita == "modifica" else "Strumento.TButton")
        self.pulsante_aggiungi.configure(style="Attivo.TButton" if modalita == "aggiungi" else "Strumento.TButton")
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
    ) -> None:
        """Mostra una casella di testo sovrapposta alla parola (o al punto) scelto."""
        self._chiudi_editor()
        x_pagina, y_pagina, larghezza_pagina, _ = self.disposizione[indice]
        scala = self.scala_pagina
        if bersaglio is not None:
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
            if valore == editor["valore_iniziale"] or (bersaglio is None and not valore.strip()):
                self._chiudi_editor()
                return
            try:
                if bersaglio is not None:
                    nuovo_documento = modifica_testo(self.documento, editor["pagina"], bersaglio, valore)
                else:
                    nuovo_documento, usato_standard = aggiungi_testo(
                        self.documento, editor["pagina"], editor["punto"], valore, self._stile_nuovo()
                    )
            except Exception as errore:
                messagebox.showerror("Modifica non applicata", str(errore), parent=self.finestra)
                editor["campo"].focus_set()
                return

            self.documento.close()
            self.documento = nuovo_documento
            self.modificato = True
            self._chiudi_editor()
            self._invalida_pagina(editor["pagina"])
            if bersaglio is None and usato_standard:
                self.stato.set(
                    "Testo aggiunto. Il font del PDF non contiene tutti questi caratteri: "
                    "è stato usato il font standard equivalente."
                )
            else:
                self.stato.set("Modifica applicata. Usa «Salva copia…» o Ctrl+S per salvare il PDF modificato.")
        finally:
            self._editor_occupato = False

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
        try:
            self.documento.save(str(destinazione), garbage=4, deflate=True)
        except Exception as errore:
            messagebox.showerror("Salvataggio non riuscito", str(errore))
            return False
        self.modificato = False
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
        if destinazione == self.percorso_originale.resolve():
            messagebox.showerror("Percorso non valido", "Scegli un nome diverso dall'originale.")
            return
        if destinazione.exists() and not messagebox.askyesno(
            "Sovrascrivi il file?", f"Il file esiste già:\n{destinazione}\n\nVuoi sostituirlo?"
        ):
            return
        self._scrivi_pdf(destinazione)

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
    if sys.platform.startswith("win"):
        try:
            # Su Windows l'icona nella barra delle applicazioni è quella dell'app, non di Python.
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ModificaPDF.EditorPDF")
        except Exception:
            pass
    finestra = tk.Tk()
    _imposta_icona(finestra)
    EditorPdf(finestra)
    finestra.mainloop()


if __name__ == "__main__":
    main()
