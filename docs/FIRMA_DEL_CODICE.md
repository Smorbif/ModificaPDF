# Firma gratuita di EditorPDF.exe con SignPath

SignPath Foundation offre gratuitamente un certificato di firma del codice ai progetti
open source. Con la firma, Windows non mostra più «editore sconosciuto»: come editore
compare **SignPath Foundation**. (SmartScreen può comunque mostrare un avviso per le
prime versioni, finché l'exe non ha accumulato reputazione.)

Il repository è già pronto: licenza AGPL-3.0 (`LICENSE`), sezione «Code signing policy»
nel README, informazioni di versione nell'exe e workflow che invia l'exe a SignPath appena
i dati sono configurati. Finché non lo sono, l'exe viene pubblicato non firmato come prima.

## Passi da fare (una volta sola)

1. **Autenticazione a due fattori** su GitHub (Settings → Password and authentication) per
   tutti quelli che hanno accesso al repository. È un requisito di SignPath.
2. **Candidatura** su <https://signpath.org/apply> per il progetto
   `https://github.com/Smorbif/ModificaPDF`. SignPath valuta le richieste a sua discrezione.
3. Quando la richiesta è accettata, in SignPath.io:
   - crea (o usa) il progetto **ModificaPDF** collegato a GitHub come *trusted build system*;
   - come *artifact configuration* incolla il contenuto di `.signpath/artifact-configuration.xml`;
   - annota lo *slug* della *signing policy* (es. `release-signing`);
   - crea un **API token** per un utente CI con il permesso di inviare richieste di firma.
4. In GitHub, nel repository → **Settings → Secrets and variables → Actions**:
   - *Secrets* → `SIGNPATH_API_TOKEN` = il token del punto 3;
   - *Variables* → `SIGNPATH_ORGANIZATION_ID` = l'ID della tua organizzazione SignPath,
     `SIGNPATH_PROJECT_SLUG` = `ModificaPDF` (o lo slug che hai scelto),
     `SIGNPATH_SIGNING_POLICY_SLUG` = lo slug della signing policy.

## A ogni nuova versione

Dopo ogni modifica unita in `main`, il workflow «Crea EditorPDF.exe» invia l'exe a SignPath
e aspetta (fino a 2 ore) che **tu approvi la richiesta di firma** nel sito SignPath.io:
SignPath richiede un'approvazione manuale per ogni rilascio. Una volta approvata, viene
pubblicato l'exe firmato al solito link. Se non approvi in tempo, viene pubblicato l'exe
non firmato e puoi rilanciare il workflow da GitHub (Actions → Crea EditorPDF.exe → Run workflow).
