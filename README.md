# Editor visuale PDF

Applicazione Windows per aprire e visualizzare un PDF con le pagine in scorrimento continuo, una dopo l'altra, e modificare una parola facendo clic su di essa: la parola diventa una casella di testo direttamente sulla pagina, Invio conferma ed Esc annulla. La modalità **Aggiungi testo** permette di scrivere testo nuovo nel punto cliccato, allo stesso modo. Le modifiche vengono mantenute in memoria finché non salvi una copia.

## Avvio

1. Installa Python 3.10 o successivo.
2. Avvia `Avvia.bat`: installa PyMuPDF e Pillow se mancano, poi apre l'app.

In alternativa, apri PowerShell in questa cartella ed esegui:

```powershell
py -m pip install -r requirements.txt
py app.py
```

## Comandi rapidi

| Tasti | Azione |
| --- | --- |
| Ctrl + rotella del mouse | Zoom sul punto sotto il mouse |
| Ctrl + `+` / Ctrl + `-` / Ctrl + 0 | Ingrandisci / riduci / adatta alla larghezza |
| Ctrl + O | Apri PDF |
| Ctrl + S | Salva (la prima volta chiede dove salvare la copia, poi la aggiorna) |
| Ctrl + Maiusc + S | Salva copia con nome |
| Ctrl + E / Ctrl + T | Modalità Modifica testo / Aggiungi testo |

Il riquadro sotto la barra mostra font, dimensione, stile (grassetto/corsivo) e colore del testo sotto il mouse o selezionato.

## Limiti

- Per modificare il testo, clicca una parola e riscrivila nella casella che compare sulla pagina. La casella mostra quanto spazio c'è prima della parola successiva: la nuova parola deve restare su una riga e rientrare in quello spazio.
- Le pagine vengono renderizzate man mano che scorri; con i tasti PagSu e PagGiù ti sposti di una schermata.
- La modifica riusa la baseline, il font incorporato, il peso, il colore e la dimensione del testo selezionato, quando disponibili nel PDF. Se il font non è incorporato o non contiene i nuovi caratteri, usa un font standard con stile equivalente.
- Il testo originale viene coperto con uno sfondo bianco; controlla il PDF salvato, soprattutto se la pagina ha uno sfondo colorato o complesso.
- Le scansioni senza testo selezionabile non sono modificabili; l'app non esegue OCR.
- I PDF protetti da password non sono supportati. La modifica di un PDF firmato può invalidare la firma.
- L'originale non viene sovrascritto: usa **Salva copia…** e scegli un nuovo file.

## Dipendenza

L'app usa PyMuPDF per visualizzare e modificare il PDF e Pillow per mostrare le pagine. PyMuPDF è distribuito con licenza AGPL oppure commerciale; verifica la licenza prima di ridistribuire l'applicazione. Consulta la [documentazione ufficiale PyMuPDF](https://pymupdf.readthedocs.io/en/latest/) e la relativa [pagina sulla licenza](https://pymupdf.readthedocs.io/en/latest/about.html).
