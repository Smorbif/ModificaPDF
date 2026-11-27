# Editor visuale PDF

Applicazione Windows per aprire e visualizzare un PDF, navigare tra le pagine e modificare una parola facendo clic su di essa. La scheda **Aggiungi testo** permette di inserire testo in un punto della pagina. Le modifiche vengono mantenute in memoria finché non salvi una copia.

## Avvio

1. Installa Python 3.10 o successivo.
2. Avvia `Avvia.bat`: installa PyMuPDF e Pillow se mancano, poi apre l'app.

In alternativa, apri PowerShell in questa cartella ed esegui:

```powershell
py -m pip install -r requirements.txt
py app.py
```

## Limiti

- Per modificare il testo, clicca una parola e riscrivila nella finestra che si apre. La nuova parola deve restare su una riga e rientrare nello spazio prima del testo successivo.
- La modifica riusa la baseline, il font incorporato, il peso, il colore e la dimensione del testo selezionato, quando disponibili nel PDF. Se il font non è incorporato o non contiene i nuovi caratteri, usa un font standard con stile equivalente.
- Il testo originale viene coperto con uno sfondo bianco; controlla il PDF salvato, soprattutto se la pagina ha uno sfondo colorato o complesso.
- Le scansioni senza testo selezionabile non sono modificabili; l'app non esegue OCR.
- I PDF protetti da password non sono supportati. La modifica di un PDF firmato può invalidare la firma.
- L'originale non viene sovrascritto: usa **Salva copia…** e scegli un nuovo file.

## Dipendenza

L'app usa PyMuPDF per visualizzare e modificare il PDF e Pillow per mostrare le pagine. PyMuPDF è distribuito con licenza AGPL oppure commerciale; verifica la licenza prima di ridistribuire l'applicazione. Consulta la [documentazione ufficiale PyMuPDF](https://pymupdf.readthedocs.io/en/latest/) e la relativa [pagina sulla licenza](https://pymupdf.readthedocs.io/en/latest/about.html).
