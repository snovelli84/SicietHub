# SICIET Quality

**SICIET Quality** è un progetto separato da SICIET HUB, pubblicato all'indirizzo `https://hub.siciet.it/quality/` (cartella [`quality/`](.) di questa repository; in futuro può avere un dominio suo, es. `quality.siciet.it`). Si può aggiungere alla schermata Home del telefono come un'app, con il proprio logo.

Per ogni componente di una commessa si crea una scheda identificata da **JOB** e **TAG**, con foto, note, stato e documenti, salvati in una cartella condivisa di OneDrive/SharePoint. Sul componente si attacca un'etichetta con un QR code che riapre la scheda.

**Uso in cantiere**

1. **Nuovo componente** – In cima il **JOB** (resta memorizzato sul telefono e viene riproposto): la **Commessa SICIET** si compila da sola dalla **tabella dei JOB** ([`commesse.js`](commesse.js), es. `1105618` → `S1852V31`) e non si modifica. Se il JOB non è in tabella la commessa si scrive a mano, nel formato `S1852V31` (S, numero, V e variante), ed è bene comunicare l'abbinamento perché venga aggiunto alla tabella. Poi un unico modulo in cinque passi:
   1. **Foto della targhetta** → si riquadra il TAG col dito e il testo viene letto in automatico (OCR con [Tesseract.js](https://tesseract.projectnaptha.com), direttamente sul telefono). Se la lettura non riesce lo si scrive a mano (**Scrivo a mano**). La foto della targhetta viene comunque salvata (fase "Targhetta").
   2. **TAG**, da controllare sempre. Il JOB in cima viene ricordato.
   3. **Stato del componente**, obbligatorio: Da verificare, Conforme o Non conforme (tre pulsanti colorati, nessuno preselezionato). Con "Non conforme" la descrizione è obbligatoria.
   4. **Altri dati**, facoltativi: descrizione, fornitore, posizione, DDT.
   5. **Foto del componente**: si sceglie la fase, si scattano una o più foto (o si prendono dalla galleria), si tolgono con × quelle venute male e si scrive una nota facoltativa.
   Con **Salva e inserisci il prossimo** la scheda viene salvata e il modulo si svuota, tenendo commessa e JOB: si passa subito al componente successivo. In alto compare l'elenco dei componenti inseriti, con il link a ciascuna scheda. **Salva e apri la scheda** salva e apre la scheda appena creata.
2. **Foto generiche di un JOB** – Foto non legate a un componente (viste d'insieme, area di lavoro…): nella pagina iniziale, riquadro **📷 Foto generiche di un JOB** → JOB (la commessa si compila dalla tabella dei JOB) → foto → **✅ Salva foto generiche**. Vanno in `<commessa>/<JOB>/Generico/`, con la fascia di data e ora. Nella pagina del JOB ci sono le foto generiche già salvate e lo stesso riquadro, con il JOB già scelto. Un TAG non può chiamarsi "Generico".
3. **Altre foto in seguito** – Nella scheda del componente, riquadro **Aggiungi foto**: stessa procedura, poi **Salva foto**. Le note delle foto compaiono nello storico della scheda e sotto ogni foto quando la si ingrandisce.
4. **Correggere il TAG** – Nella scheda **✏️ Modifica dati** → campo **TAG** → **Salva dati** (con conferma). La cartella del componente su Teams (e quella dei dati) prende il nuovo nome con tutte le foto e i documenti; il vecchio TAG resta nella scheda ("TAG precedenti", anche nei riepiloghi Excel) e nello storico delle note; l'etichetta QR viene rifatta e va ristampata. Chi inquadra un'etichetta vecchia arriva comunque alla scheda con il TAG nuovo. Non si può usare un TAG già presente nello stesso JOB.
5. **Stato e note, documenti** – Nel riquadro **Cambia stato o aggiungi una nota** si sceglie il nuovo stato (Da verificare / Conforme / Non conforme): la **motivazione è obbligatoria** (da Non conforme a Conforme la domanda è "Come è stata risolta la non conformità?") e si possono aggiungere foto (fasi "Non conformità" e "Risoluzione"). Il pulsante **✅ Conferma: stato …** salva, e la pagina conferma cosa è stato registrato, quando e da chi (anche per foto e documenti). Il riquadro **Storico stato** mostra tutti i passaggi con data, autore, motivazione e foto; lo storico non si può cancellare né modificare dalla pagina ed è anche in Scheda.txt ("Da verificare → Non conforme"). Documenti: DDT, certificati, schede tecniche, verbali.
4. **🏷️ Etichetta QR** – Formato per stampanti a nastro **Brother con nastro TZe da 24 mm** (es. PT-P710BT; per l'esterno nastro laminato con adesivo extra forte): area di stampa alta 18 mm, lunghezza secondo il TAG (circa 45–110 mm), tutto nero su bianco. QR a sinistra, a destra TAG in grande, JOB, commessa. Dal telefono **📤 Condividi** → app Brother (*iPrint&Label* o *P-touch Design&Print 2*) → stampa adattando l'immagine all'altezza del nastro; in alternativa **Scarica PNG** o **Stampa** dal browser. Misure e risoluzione in `QUALITA_CONFIG.etichetta`.

In un secondo momento si torna alla scheda inquadrando il QR, oppure da **Tutti i JOB → JOB → TAG**, e si aggiungono altre foto, note e documenti. Su ogni foto la pagina scrive in basso una fascia con **data, ora e fuso orario** (es. "14/03/2026 09:15:30 CET (UTC+01:00) · scattata", CEST d'estate) e **commessa, JOB, TAG, fase (e nuovo stato) e operatore**. Per le foto dalla galleria la data è quella di scatto letta dal file (dati EXIF); se manca c'è l'ora di caricamento con "caricata". L'ora viene dall'orologio del telefono: come riscontro indipendente resta la data di caricamento registrata da SharePoint. Le foto vengono ridotte (lato massimo 2560 px) e salvate prima sul telefono: se manca la rete restano **in attesa di invio** e partono appena torna (senza chiudere il browser si riprova ogni minuto, o con **Riprova ora**).

**Cartella in ufficio** – Ogni scheda è una cartella, consultabile anche da Esplora file (OneDrive sincronizzato) o dal sito SharePoint, senza passare dal portale:

```
Schede componenti/                        (sito SharePoint "SICIET Qualità")
  S24-015/                                ← Commessa SICIET
    J900/                                 ← JOB
      Generico/                           ← foto generiche del JOB
      P-101-A/                            ← TAG
        Scheda.txt                        dati e storico delle note, leggibile
        Etichetta QR.png
        Foto/2026-10-30 14.32.05 Installazione - Mario Rossi.jpg
        Foto/2026-11-02 09.10.40 Risoluzione - Conforme - Mario Rossi.jpg   (foto di un cambio di stato: c'è il nuovo stato)
        Documenti/DDT 1234.pdf
```

**Riepiloghi Excel** – Il servizio li aggiorna da solo a ogni salvataggio di una scheda, di una foto o di un documento:

- `Schede componenti/Riepilogo componenti.xlsx`: tutte le schede;
- `<commessa>/Riepilogo commessa <commessa>.xlsx`: le schede della commessa;
- `<commessa>/<JOB>/Riepilogo JOB <JOB>.xlsx`: le schede del JOB.

Una riga per componente, nell'ordine di inserimento (le schede nuove in fondo; per ordinare o filtrare si usano i filtri già attivi sulla prima riga): commessa, JOB, TAG, descrizione, fornitore, posizione, DDT, stato, **variazioni di stato**, **non conformità** (No / Sì, aperta / Sì, risolta), **data dell'ultima non conformità** e **della risoluzione**, numero di foto, documenti e note, ultima nota, **storico stati** (es. "Da verificare 12/03/2026 → Non conforme 14/03/2026 → Conforme 20/03/2026"), date e autori di creazione e aggiornamento, link **Apri scheda** (pagina) e **Apri cartella** (SharePoint). I dati vengono da `indice.json`, che il servizio tiene aggiornato nella cartella dei dati (vedi sotto). Se un riepilogo è aperto in Excel sul PC può non aggiornarsi in quel momento: si aggiorna al salvataggio successivo. Nella pagina iniziale c'è il pulsante **Ricostruisci riepiloghi Excel**, per ricrearli da zero (per esempio dopo aver cancellato a mano delle schede su SharePoint). Sul piano gratuito di Cloudflare l'aggiornamento resta veloce fino a qualche centinaio di schede; oltre, il riepilogo generale potrebbe non aggiornarsi sempre (si può passare a Workers Paid, 5 $/mese).

**Accesso dal QR (password dei tecnici)** – Il QR delle etichette porta alla scheda con un segno "arrivo dal QR". Chi entra così deve inserire la **password di visualizzazione**: vede la scheda e può consultare tutte le schede, ma senza modificare nulla (in alto la barra "Modalità visualizzazione"). Con **✏️ Abilita modifica** e la **password di modifica** si sbloccano foto, note, documenti e dati (e la pagina chiede il nome dell'operatore, se manca). Le password valgono 12 ore su quel telefono. Si impostano su Cloudflare come segreti `PASSWORD_LETTURA` e `PASSWORD_MODIFICA` del worker; se non sono impostate, dal QR si entra senza richieste. Chi apre la pagina normalmente (`hub.siciet.it/quality/`) non vede nessuna richiesta: è un filtro per chi inquadra l'etichetta, non una protezione dei dati. Il segno c'è solo nelle etichette create dalla versione 15 in poi: per rifare tutte le `Etichetta QR.png` (e creare quelle mancanti) c'è il pulsante **🏷️ Rigenera etichette QR** nella pagina iniziale; le etichette già stampate vanno ristampate.

**Cartella dei dati** – I file usati dalla pagina (`scheda.json` di ogni scheda e `indice.json`) non stanno nelle cartelle dei componenti, ma in **SICIET Quality - dati (non modificare)**, nella raccolta Documenti del sito, accanto alla cartella del canale "Qualità": da Teams (scheda File del canale) non si vede, così nessuno li cancella per errore. Ha la stessa struttura `<commessa>/<JOB>/<TAG>/scheda.json`. Se un file venisse cancellato si recupera dal Cestino del sito SharePoint (93 giorni). Le schede create prima di questa modifica, con `scheda.json` nella cartella del TAG, vengono spostate da sole la prima volta che si aprono, oppure tutte insieme con **Ricostruisci riepiloghi Excel**. Il nome della cartella si cambia con la variabile `FOLDER_DATI` del servizio.

**Ritrovare una scheda** – Nella pagina iniziale la casella di ricerca trova le schede per TAG, JOB, commessa o descrizione, senza sapere in che commessa stanno; senza ricerca sono elencate le ultime schede aggiornate. Oppure Commessa → JOB → TAG, o il QR sull'adesivo. Nella scheda si aggiungono foto, note, documenti e si cambia lo stato; dal PC i documenti si possono anche trascinare nel riquadro Documenti. I file messi direttamente su SharePoint nelle cartelle Foto o Documenti del TAG compaiono anche nella pagina.

JOB e TAG diventano nomi di cartella in maiuscolo; i caratteri non ammessi da OneDrive (`\ / : * ? " < > | # %`) diventano `-` (es. `P-101/A` → `P-101-A`, il TAG scritto originale resta nella scheda). Nella scheda **📁 Apri cartella** apre la cartella in OneDrive/SharePoint.

**Accesso: nessuno, solo il nome dell'operatore** – Chi usa la pagina non accede a nulla. Al primo uso sul telefono si scrive **nome e cognome dell'operatore** (si cambia con **Cambia** in alto), che resta memorizzato e finisce nelle note, in Scheda.txt e nel nome delle foto.

**Come funziona il salvataggio** – La pagina manda foto e dati al **servizio** in [`api/`](api/) (un Cloudflare Worker, piano gratuito), che scrive nella cartella **Schede componenti** del team **SICIET Qualità** con le credenziali dell'app **SICIET Quality** registrata in Entra ID, che può accedere solo a quel sito. Le credenziali restano nelle impostazioni del servizio, mai nella pagina.

Senza accesso, **chiunque abbia il link** (o inquadri un QR in cantiere) può vedere le schede e aggiungere foto, note e documenti. Per limitare i danni il servizio ammette scritture solo dentro `<COMMESSA>/<JOB>/<TAG>/` e solo per i file della pagina: foto (solo immagini, max 25 MB) e documenti (niente eseguibili né pagine web, max 50 MB) non sovrascrivono mai file esistenti; `scheda.json` deve essere una scheda valida per quel percorso. Le versioni precedenti dei file restano nella cronologia versioni di SharePoint. Non si può cancellare nulla dalla pagina. Se servisse più protezione basta impostare la variabile `PIN` del servizio: la pagina chiederà il PIN una volta per telefono, senza modifiche al codice.

Finché `api` in `QUALITA_CONFIG` (all'inizio di [`quality.js`](quality.js)) è vuoto, la pagina funziona **in prova** e salva tutto solo nel browser del dispositivo.

**Attivazione** (una volta, da amministratore Microsoft 365)

1. **Entra ID** → *Registrazioni app* → **SICIET Quality**:
   - *Certificati e segreti* → **Nuovo segreto client** (descrizione "Servizio", scadenza 24 mesi) → copiare subito il **Valore** (si vede una volta sola). Annotare la scadenza: prima di allora va creato un segreto nuovo e aggiornato `CLIENT_SECRET`.
   - *Autorizzazioni API* → **Aggiungi** → Microsoft Graph → **Autorizzazioni applicazione** → `Sites.Selected` → **Concedi consenso amministratore**. Le autorizzazioni delegate e l'URI di reindirizzamento SPA non servono più e si possono togliere.
   - Dare all'app l'accesso in scrittura **solo** al sito SICIET Qualità, da [Graph Explorer](https://developer.microsoft.com/graph/graph-explorer) con l'account amministratore (consenso `Sites.FullControl.All` se richiesto):
     - `GET https://graph.microsoft.com/v1.0/sites/srlsiciet.sharepoint.com:/sites/SICIETQualit` → copiare `id`;
     - `POST https://graph.microsoft.com/v1.0/sites/<id>/permissions` con corpo
       `{"roles":["write"],"grantedToIdentities":[{"application":{"id":"7b0cf16f-9dc4-4763-83e7-0ce9bef8e4df","displayName":"SICIET Quality"}}]}`
   - (Più semplice ma meno restrittivo: autorizzazione applicazione `Sites.ReadWrite.All` al posto di `Sites.Selected`, senza il passo con Graph Explorer: l'app potrebbe però scrivere in tutti i siti.)
2. **Cloudflare Workers** (piano gratuito: 100.000 richieste al giorno, nessuna carta di credito):
   - registrarsi su [dash.cloudflare.com](https://dash.cloudflare.com/sign-up) con un'email aziendale;
   - *Workers e Pages* → **Crea** → **Inizia con Hello World** → nome `siciet-quality` → **Distribuisci**;
   - **Modifica codice** → cancellare tutto il codice di esempio, incollare il contenuto di [`api/worker.js`](api/worker.js) (su GitHub: pulsante *Raw*, poi seleziona tutto e copia) → **Distribuisci**;
   - *Impostazioni → Variabili e segreti* → **Aggiungi**, una per riga (tipo *Testo*, tranne `CLIENT_SECRET` di tipo *Segreto*):
     | Nome | Valore |
     |---|---|
     | `TENANT_ID` | `5c055224-300a-4b03-8742-552b7dd79f62` |
     | `CLIENT_ID` | `7b0cf16f-9dc4-4763-83e7-0ce9bef8e4df` |
     | `CLIENT_SECRET` | il valore del segreto client |
     | `SITE` | `srlsiciet.sharepoint.com:/sites/SICIETQualit` |
     | `FOLDER` | `Qualità/Schede componenti` |
     | `ORIGIN` | `https://hub.siciet.it` |
   - annotare l'indirizzo del worker (es. `https://siciet-quality.<nome-account>.workers.dev`).

   Quando si modifica `api/worker.js` va ricopiato su Cloudflare allo stesso modo (*Modifica codice* → incolla → *Distribuisci*). Foto e dati passano dal worker (non vengono conservati) e arrivano su SharePoint.
3. In `quality.js` impostare `api: "https://<indirizzo del worker>/api"` e aumentare `?v=` in `index.html`.


Verifica: `https://<indirizzo del servizio>/api/ping` aperto nel browser risponde `{"ok":true}`; se risponde "Servizio non configurato" manca una variabile d'ambiente. (Facoltativo: variabile `PIN` per chiedere un PIN aziendale.)

Nella stessa configurazione si cambiano i dati aggiuntivi (`campi`), gli stati (`stati`), le fasi delle foto (`fasi`, la prima è quella della foto della targhetta) e la riduzione delle foto (`foto`).

**Limiti**

- Chi inquadra il QR vede la scheda senza accedere. A un cliente o fornitore esterno si può condividere da SharePoint la singola cartella del TAG. Il pulsante **Apri in SharePoint** della scheda è per l'ufficio: SharePoint chiede l'account Microsoft.
- La lettura del TAG dà i risultati migliori riquadrando **solo il TAG**, con la foto dritta e ben illuminata: il riquadro viene ingrandito in base alla sua altezza, portato in bianco e nero (anche per scritte chiare su targhe scure) e letto più volte; tra le righe lette si preferisce il testo dopo "TAG" e la scritta più grande. Su targhette di prova lette con il riquadro, il TAG giusto è il primo proposto in circa 3 casi su 4. Sbaglia ancora con incisioni poco contrastate, riflessi e caratteri simili (B/8, I/1, O/0): il TAG va sempre controllato. In alternativa, su iPhone, toccando il campo TAG si può usare **Scansiona testo** (riconoscimento di Apple, di solito più preciso). La prima lettura scarica circa 10 MB (motore e dati della lingua), poi resta nella cache del browser.
- Le librerie (Tesseract.js, generatore di QR) sono caricate da `cdn.jsdelivr.net`: deve essere raggiungibile dalla rete aziendale e dai telefoni.
- Le foto in attesa di invio restano nel browser in cui sono state scattate: se si cancellano i dati del browser prima dell'invio vanno perse.

**Aggiornamenti** – A ogni modifica della pagina aumentare insieme `VERSIONE` in `quality.js`, il numero in `version.json` e `?v=` di quality.js in `index.html`. La pagina legge `version.json` (senza cache) all'apertura e ogni volta che torna in primo piano: se c'è una versione più nuova si ricarica da sola, anche come app installata sulla schermata Home; se c'è un lavoro in corso (componente a metà, foto scelte, nota scritta) mostra invece la striscia **"Aggiorna ora"**. Il numero della versione è in fondo alla pagina.

**Logo e icone** – In [`icons/`](icons/): marchio SICIET con la scritta QUALITY (font Orbitron, gradiente blu → verde come in SICIET HUB). `logo.png` è usato nell'intestazione, le altre sono le icone per la schermata Home e il browser.

## Copia sul server dei file (sincronizzazione Teams → server)

La cartella [`sync/`](sync/) contiene lo script che copia sul server dei file (Windows Server 2016) quello che l'app salva su Teams, **a senso unico** (Teams → server), ogni 15 minuti.

**Dove finiscono i file** – La commessa dell'app (che viene dalla tabella dei JOB) indica la cartella di commessa sul server: `S1852V31` → in `D:\Siciet\SICIET Commesse` la cartella che inizia con **1852**, al suo interno quella che inizia con **V31** (es. `V31-MONT ENI VENEZIA 1105618`), e lì la sottocartella **Qualità Componenti APP**. Dentro c'è una cartella per **JOB** (una commessa può averne più di uno) e, nel JOB, una cartella per **TAG** (`<JOB>\<TAG>\Foto`, `Documenti`, `Scheda.txt`, etichetta), la cartella `<JOB>\Generico` e il riepilogo Excel del JOB; il riepilogo della commessa è direttamente in `Qualità Componenti APP`. Una commessa senza Vxx (es. `S1852`) va nella cartella principale della commessa. Se una cartella non si trova da sola (nessuna o più di una), si aggiunge una riga in `mappa-commesse.csv` (`Commessa;Cartella`); finché non c'è, i file di quella commessa restano in attesa e il registro lo segnala. Non vengono copiati il riepilogo di tutte le commesse né la cartella dei dati (JSON). (Con `-SaltaCartellaJob $true` la cartella del JOB non verrebbe creata: solo se ogni commessa ha un solo JOB.)

**Modifiche e cancellazioni** – File nuovi e modificati vengono copiati o aggiornati (con la data di modifica di Teams); file e cartelle spostati o rinominati su Teams (es. il TAG di un componente corretto dall'app) vengono spostati anche sul server, e la cartella vecchia rimasta vuota viene tolta. I file **cancellati su Teams non vengono cancellati sul server**: vengono rinominati `CANCELLED_<nome>` (anche quelli di una cartella cancellata); se vengono ripristinati dal cestino di Teams riprendono il nome originale. Lo script legge da SharePoint solo le modifiche dall'ultimo giro (Microsoft Graph "delta"), quindi resta leggero anche con molti file.

**Installazione** (una volta)

1. **Entra ID → Registrazioni app → Nuova registrazione**: nome `SICIET Quality Sync`, solo questa directory, nessun URI di reindirizzamento. Poi:
   - *Autorizzazioni API* → Microsoft Graph → **Autorizzazioni applicazione** → `Sites.Selected` → **Concedi consenso amministratore**;
   - *Certificati e segreti* → **Nuovo segreto client** (24 mesi) → copiare il **Valore**;
   - da [Graph Explorer](https://developer.microsoft.com/graph/graph-explorer), come per l'app SICIET Quality, accesso in **sola lettura** al sito: `POST https://graph.microsoft.com/v1.0/sites/srlsiciet.sharepoint.com,e1580ad5-aeb3-432a-8011-d0baf026f9d3,c3e8db60-972e-4363-90bb-2a9b77a5bd53/permissions` con corpo `{"roles":["read"],"grantedToIdentities":[{"application":{"id":"<ID applicazione di SICIET Quality Sync>","displayName":"SICIET Quality Sync"}}]}` (risposta 201).
2. Sul server dei file copiare la cartella `sync` (es. sul desktop), aprire **PowerShell come amministratore** in quella cartella ed eseguire `powershell -ExecutionPolicy Bypass -File .\Installa.ps1`: chiede ID applicazione e segreto, salva il segreto cifrato in `C:\SicietQualitySync\segreto.dat` (leggibile solo da quel computer, file accessibile solo a SYSTEM e Amministratori) e crea l'attività pianificata **SICIET Quality - sincronizzazione Teams** (ogni 15 minuti, come SYSTEM, senza utenti collegati).
3. Registro in `C:\SicietQualitySync\log\sincronizzazione-AAAA-MM.log` (una riga per giro, più file annullati, commesse senza cartella ed errori). Le eccezioni si scrivono in `C:\SicietQualitySync\mappa-commesse.csv`.

Alla scadenza del segreto se ne crea uno nuovo in Entra e si riesegue `Installa.ps1`. Lo stato (ultimo punto letto e file già copiati) è in `C:\SicietQualitySync\stato.json`: cancellandolo, il giro successivo ricontrolla tutto (senza ricopiare i file già presenti e invariati).

