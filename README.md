# Editor visuale PDF

Applicazione Windows per aprire e visualizzare un PDF con le pagine in scorrimento continuo, una dopo l'altra, e modificare una parola facendo clic su di essa: la parola diventa una casella di testo direttamente sulla pagina, Invio conferma ed Esc annulla. La modalità **Aggiungi testo** permette di scrivere testo nuovo nel punto cliccato, allo stesso modo. Le modifiche vengono mantenute in memoria finché non salvi una copia.

## Programma unico (EditorPDF.exe)

Il modo più semplice: scarica **[EditorPDF.exe](https://github.com/Smorbif/ModificaPDF/releases/latest/download/EditorPDF.exe)** e avvialo con un doppio clic. È un unico file con la sua icona: non serve installare Python e puoi metterlo dove vuoi (Desktop, chiavetta…). Viene ricreato automaticamente su GitHub a ogni aggiornamento del progetto.

Il primo avvio richiede qualche secondo in più.

### Avviso «Windows ha protetto il PC»

Windows SmartScreen mostra questo avviso per i programmi scaricati da Internet che **non sono firmati con un certificato di firma del codice** e che non hanno ancora una «reputazione» (cioè non sono stati scaricati da molte persone). Non significa che il file sia pericoloso.

- **Una volta per tutte, sul tuo PC**: tasto destro su `EditorPDF.exe` → **Proprietà** → in basso spunta **Sblocca** → **OK**. Da quel momento quel file si apre senza avvisi. (In alternativa: **Ulteriori informazioni → Esegui comunque**.) Va rifatto quando scarichi una nuova versione.
- **Per eliminarlo per tutti** serve firmare l'exe con un certificato di firma del codice. Il progetto è predisposto per la firma **gratuita** di SignPath Foundation per i progetti open source: vedi `docs/FIRMA_DEL_CODICE.md`. In alternativa si può usare un certificato commerciale (OV/EV) o il servizio di firma di Microsoft in Azure, a pagamento.

Per crearlo da solo sul tuo PC avvia `Crea_exe.bat`: al termine trovi `dist\EditorPDF.exe`.

## Avvio da sorgente (con Python)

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
| Ctrl + Z / Ctrl + Y | Annulla / ripeti l'ultima modifica |
| Ctrl + C | Copia il testo selezionato (o la parola sotto il mouse, con il suo stile) |
| Ctrl + V | Incolla il testo degli appunti nel punto del mouse |
| Trascina col mouse, poi Canc | Seleziona una porzione di testo (anche su più righe) e la elimina |
| Ctrl + U | Unisci due o più PDF in uno |
| Ctrl + P | Stampa (sulla stampante predefinita, oppure aprendo il PDF nel visualizzatore) |
| Tasto destro su un testo | Copia font, dimensione, stile e colore per il testo da aggiungere |
| Ctrl + E / Ctrl + T | Modalità Modifica testo / Aggiungi testo |

Il riquadro sotto la barra ha due righe:

- **Testo nel PDF**: font, dimensione, stile (grassetto/corsivo) e colore del testo sotto il mouse o selezionato.
- **Testo da aggiungere**: font (Helvetica, Times, Courier o un font copiato dal PDF), dimensione, grassetto, corsivo e colore del testo che inserisci con **Aggiungi testo**. Con **Copia stile dal testo** o con il tasto destro su una parola del PDF lo stile viene copiato da quella parola. Se un font del PDF non contiene tutti i caratteri scritti, viene usato il font standard più simile.

## Unire PDF e riordinare le pagine

- **Unisci** (o Ctrl+U) apre una finestra in cui aggiungere due o più PDF e metterli in ordine con *Sposta su* / *Sposta giù*. Il PDF già aperto, con le sue modifiche, è incluso. Il risultato si apre nell'editor come «PDF_unito.pdf»: puoi modificarlo e poi salvarlo con Ctrl+S.
- Il pannello **Pagine** a sinistra mostra le miniature: clic per andare a una pagina, trascinala sopra o sotto le altre per spostarla (oppure usa ↑ / ↓), cestino per eliminarla. Funziona anche con i PDF uniti; ogni operazione si annulla con Ctrl+Z.

## Firmare il documento

Il pulsante **Firma** apre una finestra in cui creare la firma in tre modi:

- **Scrivi il nome**: inserisci nome e cognome e scegli uno dei 4 stili corsivi (Elegante, Classica, A mano, Veloce);
- **Disegna**: firma con il mouse (o la penna) nel riquadro;
- **Carica immagine**: foto o scansione della firma su fondo chiaro, lo sfondo diventa trasparente.

Scegli il colore (blu o nero), poi clicca sulla pagina nel punto in cui metterla, oppure trascina per sceglierne la dimensione. Con «Ricorda questa firma» la ritrovi già pronta la volta successiva.

**Firma digitale con certificato** (facoltativa): spunta l'opzione, scegli il tuo certificato `.p12`/`.pfx` e inserisci la password. Dopo aver posizionato la firma, il PDF viene firmato digitalmente (PAdES, SHA-256) e salvato subito in un nuovo file: Acrobat Reader mostra chi l'ha firmato e segnala se il documento viene modificato in seguito. Per questo, dopo la firma digitale, il file non va più modificato. Le firme qualificate con smart card o chiavetta USB (CNS, token) non sono supportate: per quelle usa il software del tuo fornitore sul PDF salvato.

## Limiti

- Per modificare il testo, clicca su una riga: tutta la riga diventa una casella. Se aggiungi lettere o parole, il resto della riga scorre a destra; grassetto, corsivo, colori e spaziatura originale delle parti non toccate restano com'erano. Il testo non va a capo da solo: se una riga diventa più lunga del margine destro della pagina, la modifica non viene applicata.
- Trascinando col mouse puoi selezionare una porzione di testo, anche su più righe, ed eliminarla con Canc: il resto di ogni riga si ricompatta.
- Le pagine vengono renderizzate man mano che scorri; con i tasti PagSu e PagGiù ti sposti di una schermata.
- La modifica riusa la baseline, il font incorporato, il peso, il colore e la dimensione del testo selezionato, quando disponibili nel PDF. Se il font non è incorporato o non contiene i nuovi caratteri, usa un font standard con stile equivalente.
- Il testo originale viene coperto con uno sfondo bianco; controlla il PDF salvato, soprattutto se la pagina ha uno sfondo colorato o complesso.
- Le scansioni senza testo selezionabile non sono modificabili; l'app non esegue OCR.
- I PDF protetti da password non sono supportati. La modifica di un PDF firmato può invalidare la firma.
- L'originale non viene sovrascritto: usa **Salva copia…** e scegli un nuovo file.

## Licenza

Questo programma è software libero, distribuito con licenza **GNU Affero General Public License v3.0** (vedi `LICENSE`), compatibile con la licenza di PyMuPDF. Le altre librerie (Pillow, sv-ttk, pyHanko) e i caratteri della firma hanno licenze permissive compatibili.

## Privacy e modifiche al sistema

- Il programma non invia dati in rete: lavora solo sui file che apri.
- È **portatile**: non si installa. Per disinstallarlo basta cancellare `EditorPDF.exe`.
- Scrive solo: la firma ricordata in `%APPDATA%\EditorPDF\firma.png` (se scegli «Ricorda questa firma»; puoi cancellarla da «Dimentica questa firma» o eliminando la cartella) e un file temporaneo per la stampa nella cartella temporanea di Windows.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/) (richiesta in corso: finché non è attiva l'exe è pubblicato non firmato; dettagli in `docs/FIRMA_DEL_CODICE.md`).

- Committers and reviewers: [maintainers of this repository](https://github.com/Smorbif/ModificaPDF/graphs/contributors)
- Approvers: repository owner ([Smorbif](https://github.com/Smorbif))

Privacy policy: this program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

## Dipendenza

L'app usa PyMuPDF per visualizzare e modificare il PDF, Pillow per mostrare le pagine e disegnare le icone, sv-ttk (tema Sun Valley, licenza MIT) per l'aspetto in stile Windows 11 e pyHanko (licenza MIT) per la firma digitale. I caratteri corsivi per la firma (Alex Brush, Great Vibes, Herr Von Muellerhoff, Mrs Saint Delafield) sono distribuiti con licenza SIL Open Font License, vedi `assets/fonts`. PyMuPDF è distribuito con licenza AGPL oppure commerciale; verifica la licenza prima di ridistribuire l'applicazione. Consulta la [documentazione ufficiale PyMuPDF](https://pymupdf.readthedocs.io/en/latest/) e la relativa [pagina sulla licenza](https://pymupdf.readthedocs.io/en/latest/about.html).
