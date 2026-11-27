"""Editor visuale per modificare righe di testo nei PDF."""

from __future__ import annotations

import io
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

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

from pdf_replacer import TestoPdf, aggiungi_testo, modifica_testo, parole_testo


class EditorPdf:
    def __init__(self, finestra: tk.Tk) -> None:
        self.finestra = finestra
        self.finestra.title("Editor visuale PDF")
        self.finestra.geometry("1120x820")
        self.finestra.minsize(760, 560)
        self.finestra.protocol("WM_DELETE_WINDOW", self._chiudi)

        self.documento: pymupdf.Document | None = None
        self.percorso_originale: Path | None = None
        self.pagina_corrente = 0
        self.modificato = False
        self.modalita = "modifica"
        self.zoom = 1.0
        self.scala_pagina = 1.0
        self.origine_immagine = (24, 20)
        self.testi_correnti: list[TestoPdf] = []
        self.foto_pagina = None

        self._crea_interfaccia()
        self.finestra.after(100, self._mostra_istruzioni)

    def _crea_interfaccia(self) -> None:
        barra = ttk.Frame(self.finestra, padding=(10, 8))
        barra.pack(fill="x")

        ttk.Button(barra, text="Apri PDF…", command=self._apri_pdf).pack(side="left")
        ttk.Separator(barra, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(barra, text="‹ Pagina", command=lambda: self._cambia_pagina(-1)).pack(side="left")
        self.etichetta_pagina = ttk.Label(barra, text="Nessun PDF aperto", width=18, anchor="center")
        self.etichetta_pagina.pack(side="left", padx=5)
        ttk.Button(barra, text="Pagina ›", command=lambda: self._cambia_pagina(1)).pack(side="left")

        ttk.Separator(barra, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(barra, text="−", width=3, command=lambda: self._cambia_zoom(0.85)).pack(side="left")
        ttk.Button(barra, text="+", width=3, command=lambda: self._cambia_zoom(1.18)).pack(side="left", padx=(3, 10))

        self.pulsante_modifica = ttk.Button(
            barra, text="Modifica testo", command=lambda: self._imposta_modalita("modifica")
        )
        self.pulsante_modifica.pack(side="left")
        self.pulsante_aggiungi = ttk.Button(
            barra, text="Aggiungi testo", command=lambda: self._imposta_modalita("aggiungi")
        )
        self.pulsante_aggiungi.pack(side="left", padx=(5, 0))
        ttk.Button(barra, text="Salva copia…", command=self._salva_copia).pack(side="right")

        area = ttk.Frame(self.finestra)
        area.pack(fill="both", expand=True, padx=10)
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(area, background="#777777", highlightthickness=0)
        barra_verticale = ttk.Scrollbar(area, orient="vertical", command=self.canvas.yview)
        barra_orizzontale = ttk.Scrollbar(area, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=barra_verticale.set, xscrollcommand=barra_orizzontale.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        barra_verticale.grid(row=0, column=1, sticky="ns")
        barra_orizzontale.grid(row=1, column=0, sticky="ew")
        self.canvas.bind("<Button-1>", self._clic_canvas)
        self.canvas.bind("<Motion>", self._movimento_mouse)
        self.canvas.bind("<MouseWheel>", self._scroll_mouse)
        self.canvas.bind("<Leave>", lambda _evento: self.canvas.delete("evidenzia"))

        self.stato = tk.StringVar(value="Apri un PDF. Clicca su una parola per modificarla.")
        ttk.Label(self.finestra, textvariable=self.stato, padding=(10, 6), anchor="w").pack(fill="x")

    def _mostra_istruzioni(self) -> None:
        self.canvas.create_text(
            24,
            26,
            anchor="nw",
            fill="white",
            text="Apri un PDF per visualizzarlo.\n\n"
            "In modalità Modifica testo, clicca sulla parola da cambiare.\n"
            "Usa Aggiungi testo per inserire testo in un punto della pagina.\n"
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

        if self.documento is not None:
            self.documento.close()
        self.documento = nuovo_documento
        self.percorso_originale = Path(percorso)
        self.pagina_corrente = 0
        self.modificato = False
        self.zoom = 1.0
        self._disegna_pagina()
        self.stato.set(
            f"Aperto {self.percorso_originale.name}. Clicca su una parola per modificarla."
        )

    def _cambia_pagina(self, spostamento: int) -> None:
        if self.documento is None:
            return
        nuova_pagina = self.pagina_corrente + spostamento
        if 0 <= nuova_pagina < len(self.documento):
            self.pagina_corrente = nuova_pagina
            self._disegna_pagina()
            self.canvas.yview_moveto(0)
            self.canvas.xview_moveto(0)

    def _cambia_zoom(self, fattore: float) -> None:
        if self.documento is None:
            return
        self.zoom = min(2.2, max(0.55, self.zoom * fattore))
        self._disegna_pagina()

    def _disegna_pagina(self) -> None:
        if self.documento is None:
            return
        self.canvas.delete("all")
        pagina = self.documento[self.pagina_corrente]
        larghezza_canvas = max(self.canvas.winfo_width(), 820)
        self.scala_pagina = min(1.5, (larghezza_canvas - 70) / pagina.rect.width) * self.zoom
        self.scala_pagina = max(0.35, self.scala_pagina)

        pixmap = pagina.get_pixmap(
            matrix=pymupdf.Matrix(self.scala_pagina, self.scala_pagina),
            alpha=False,
        )
        immagine = Image.open(io.BytesIO(pixmap.tobytes("png")))
        self.foto_pagina = ImageTk.PhotoImage(immagine)
        self.origine_immagine = (24, 20)
        self.canvas.create_image(*self.origine_immagine, image=self.foto_pagina, anchor="nw")
        self.canvas.configure(
            scrollregion=(0, 0, pixmap.width + 48, pixmap.height + 40),
        )
        self.testi_correnti = parole_testo(self.documento, self.pagina_corrente)
        self.etichetta_pagina.configure(
            text=f"{self.pagina_corrente + 1} / {len(self.documento)}"
        )

    def _imposta_modalita(self, modalita: str) -> None:
        self.modalita = modalita
        if modalita == "modifica":
            self.stato.set("Clicca sulla parola da modificare.")
        else:
            self.stato.set("Clicca nel punto della pagina in cui vuoi aggiungere testo.")

    def _coordinate_pagina(self, evento) -> tuple[float, float] | None:
        if self.documento is None:
            return None
        canvas_x = self.canvas.canvasx(evento.x) - self.origine_immagine[0]
        canvas_y = self.canvas.canvasy(evento.y) - self.origine_immagine[1]
        pagina = self.documento[self.pagina_corrente]
        x = canvas_x / self.scala_pagina
        y = canvas_y / self.scala_pagina
        if not (0 <= x <= pagina.rect.width and 0 <= y <= pagina.rect.height):
            return None
        return x, y

    def _testo_sotto(self, x: float, y: float) -> TestoPdf | None:
        for testo in self.testi_correnti:
            if testo.rect.contains(pymupdf.Point(x, y)):
                return testo
        return None

    def _scroll_mouse(self, evento) -> None:
        self.canvas.yview_scroll(int(-evento.delta / 120), "units")

    def _movimento_mouse(self, evento) -> None:
        coordinate = self._coordinate_pagina(evento)
        self.canvas.delete("evidenzia")
        if coordinate is None or self.modalita != "modifica":
            self.canvas.configure(cursor="")
            return
        testo = self._testo_sotto(*coordinate)
        if testo is None:
            self.canvas.configure(cursor="")
            return
        self.canvas.configure(cursor="hand2")
        x0 = self.origine_immagine[0] + testo.rect.x0 * self.scala_pagina
        y0 = self.origine_immagine[1] + testo.rect.y0 * self.scala_pagina
        x1 = self.origine_immagine[0] + testo.rect.x1 * self.scala_pagina
        y1 = self.origine_immagine[1] + testo.rect.y1 * self.scala_pagina
        self.canvas.create_rectangle(
            x0, y0, x1, y1, outline="#1687ff", width=2, tags="evidenzia"
        )

    def _clic_canvas(self, evento) -> None:
        coordinate = self._coordinate_pagina(evento)
        if coordinate is None:
            return
        if self.modalita == "aggiungi":
            self._dialogo_testo("Aggiungi testo", "", coordinate)
            return
        testo = self._testo_sotto(*coordinate)
        if testo is not None:
            self._dialogo_testo("Modifica testo", testo.testo, testo)

    def _dialogo_testo(self, titolo: str, testo_iniziale: str, bersaglio) -> None:
        dialogo = tk.Toplevel(self.finestra)
        dialogo.title(titolo)
        dialogo.transient(self.finestra)
        dialogo.grab_set()
        dialogo.geometry("560x220")
        dialogo.columnconfigure(0, weight=1)

        descrizione = (
            "Modifica il testo selezionato. La posizione, il font e la dimensione originali vengono mantenuti quando il PDF lo consente."
            if isinstance(bersaglio, TestoPdf)
            else "Scrivi il testo da inserire nel punto scelto."
        )
        ttk.Label(dialogo, text=descrizione, padding=(12, 12)).grid(row=0, column=0, sticky="w")
        campo = tk.Text(dialogo, height=4, wrap="word", font=("Segoe UI", 11))
        campo.grid(row=1, column=0, sticky="nsew", padx=12)
        campo.insert("1.0", testo_iniziale)
        campo.focus_set()
        if testo_iniziale:
            campo.tag_add("sel", "1.0", "end-1c")

        pulsanti = ttk.Frame(dialogo, padding=12)
        pulsanti.grid(row=2, column=0, sticky="e")

        def applica() -> None:
            testo = campo.get("1.0", "end-1c")
            try:
                if isinstance(bersaglio, TestoPdf):
                    nuovo_documento = modifica_testo(
                        self.documento,
                        self.pagina_corrente,
                        bersaglio,
                        testo,
                    )
                else:
                    nuovo_documento = aggiungi_testo(
                        self.documento,
                        self.pagina_corrente,
                        bersaglio,
                        testo,
                    )
            except Exception as errore:
                messagebox.showerror("Modifica non applicata", str(errore), parent=dialogo)
                return

            self.documento.close()
            self.documento = nuovo_documento
            self.modificato = True
            dialogo.destroy()
            self._disegna_pagina()
            self.stato.set("Modifica applicata. Usa «Salva copia…» per creare il PDF modificato.")

        ttk.Button(pulsanti, text="Annulla", command=dialogo.destroy).pack(side="right")
        ttk.Button(pulsanti, text="Applica", command=applica).pack(side="right", padx=(0, 8))
        dialogo.bind("<Control-Return>", lambda _evento: applica())

    def _salva_copia(self) -> None:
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
        try:
            self.documento.save(str(destinazione), garbage=4, deflate=True)
        except Exception as errore:
            messagebox.showerror("Salvataggio non riuscito", str(errore))
            return
        self.modificato = False
        self.stato.set(f"Copia salvata: {destinazione}")
        messagebox.showinfo("PDF salvato", f"Copia salvata in:\n{destinazione}")

    def _chiudi(self) -> None:
        if not self._chiedi_di_scartare():
            return
        if self.documento is not None:
            self.documento.close()
        self.finestra.destroy()


def main() -> None:
    finestra = tk.Tk()
    EditorPdf(finestra)
    finestra.mainloop()


if __name__ == "__main__":
    main()
