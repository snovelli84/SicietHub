# SICIET Energia

Il logo (`icons/logo.png`, `icons/lockup.png`, monogramma «SE» per le icone dell'app) segue lo stile di SICIET ShareDocs: marchio SICIET e scritta ENERGIA in Oxanium ExtraBold con sfumatura blu → verde (`#1472B8 → #3C8F8C → #82BA3A`).

Dashboard dei consumi energetici aziendali (elettricità, gas, carburanti, fotovoltaico, flotta) con la scheda di monitoraggio degli indicatori **All. MGE**. È pubblicata all'indirizzo `https://hub.siciet.it/energia/`, non compare nel portale e non è indicizzata dai motori di ricerca.

## Uso

- **Panoramica, Elettricità, Gas, Carburanti, Fotovoltaico, Flotta**: grafici e indicatori, sempre calcolati sui dati inseriti. **Fotovoltaico** comprende la produzione, l'immissione e l'autoconsumo dell'impianto da 20 kW (scambio sul posto), la produzione e i ricavi dell'impianto da 30 kW (ritiro dedicato), lo storico annuo dal 2008, gli avvisi automatici quando un mese produce meno della metà dello stesso mese degli anni precedenti e i **pagamenti GSE incassati** (incentivo lordo, ritenuta del 4%, vendita in ritiro dedicato, scambio sul posto, trattenute e netto per anno e impianto, con l'elenco dei bonifici) e la simulazione del nuovo impianto con accumulo. La scheda segnala anche quando il consumo totale della sede (prelievo + autoconsumo FV) supera del 25% lo stesso mese dell'anno prima, e il **registro degli interventi** sugli impianti (es. revamping) fa sì che un calo di produzione in quei mesi sia mostrato come atteso e non come guasto.
- **Riferimenti**: il registro di tutti gli identificativi (POD e forma GSE, PDR, numeri cliente, codici offerta, matricole e codici dei contatori con le sostituzioni, codici impianto, convenzioni e ID del GSE, utenza dell'acqua, carte carburante), raggruppati per fornitura o impianto, con ricerca, **Copia** di ogni codice, **＋ codice** per aggiungerne e 🗑 per toglierne, ed **Esporta CSV**. In testa alle schede Elettricità, Gas, Acqua, Carburanti e Fotovoltaico compare la riga con gli identificativi principali dei dati che si stanno guardando.
- **Versione**: in fondo a ogni pagina compaiono la versione della pagina, l'archivio in uso (servizio condiviso o solo questo dispositivo) e l'ultimo mese con dati. Il numero (`VERSIONE` all'inizio dello script di `index.html`) va aumentato a ogni modifica.
- **Confronto**: si scelgono i due periodi da confrontare (anno in corso contro anno precedente, ultimi 12 mesi contro i 12 precedenti, ultimi 3 mesi contro gli stessi dell'anno prima, oppure due periodi a scelta, mese per mese). Per elettricità, consumo totale della sede, produzione dei due impianti, gas, acqua, gasolio, benzina e costi la tabella mostra totale, numero di mesi con dati, variazione e percentuale di A rispetto a B; la variazione si calcola solo sui mesi presenti in entrambi i periodi (nella stessa posizione), così un mese mancante non falsa il confronto. Per i mezzi ci sono anche i **km percorsi per tipo di carburante** (gasolio, benzina, auto elettrica se inseriti) e il **consumo in l/100 km** dello stesso gruppo di mezzi e mesi, da confrontare con i litri: i km sono stime dagli odometri dei rifornimenti (interpolazione tra le letture) e, dove inseriti, i km a mano del modulo mensile; il carburante di ogni mezzo e i mezzi con odometro inaffidabile sono registrati nella flotta (esclusi dal calcolo). Sotto c'è il grafico mese per mese della voce scelta.
- **Letture contatori**: il modulo mensile con le letture dei contatori dei due impianti e dei contatori interni (uffici, officina 1 e 2), i consumi calcolati e il confronto con E-Distribuzione e le bollette; in **Gas** e **Acqua** le letture dei rispettivi contatori.
- **Acqua**: le fatture dell'Acquedotto del Fiora (consumi e costi sono attribuiti alla sede SICIET: il sito è registrato in ogni fattura) (consumo, importi, contatore). Il pulsante **Leggi fatture PDF** legge una o più fatture nel browser (i file non vengono inviati), mostra un'anteprima con gli eventuali avvisi (fattura già presente, codice utenza diverso, consumo alto, imponibile + IVA che non fa il totale) e salva dopo la conferma; in alternativa i dati si inseriscono a mano. Il consumo di ogni periodo è quello fatturato al netto degli acconti già pagati (nei conguagli): il grafico mostra i m³ al giorno per periodo di lettura e segnala in rosso un consumo oltre 2,5 volte la mediana (possibile perdita), con avviso anche per le fatture di credito e per la fattura che manca da troppo tempo. Gli importi sono quelli fatturati nell'anno di emissione; gli addebiti o accrediti extra fattura (rate, compensazioni) non sono costi di consumo.
- **Carburanti – carica i file delle carte**: **Scegli i file** legge insieme i file del mese: l'estratto dei rifornimenti IP Plus (`.xls`), la fattura Enilive Multicard (PDF) e i due file della fattura Q8 (`PJ…_TRS.zip.CSV` con le transazioni e `PJ…_ACC.zip.CSV` con il riepilogo, che sono archivi zip rinominati). Ogni transazione (data, targa, carburante, litri, imponibile, IVA inclusa, km) va in un archivio, **una sola volta**: ricaricare lo stesso file non duplica niente. L'anteprima controlla che le righe quadrino con il riepilogo del fornitore (Q8: per prodotto e imponibile; Enilive: per prodotto, imponibile e totale), segnala prodotti sconosciuti e targhe non presenti nell'elenco della flotta, e dice quali mesi cambiano. I totali mensili di **gasolio, benzina, HVO e AdBlue** si aggiornano solo per i mesi successivi all'ultimo già presente e per quelli già calcolati da transazioni (nota «Da transazioni…»): i mesi con dati da altre fonti non vengono toccati, ma le transazioni restano nell'archivio. Un mese resta «parziale» finché non si caricano i file di tutte e tre le carte. Il grafico «Litri per carta» mostra l'archivio (IP Plus dal 2020; prima del 2024 non è il totale aziendale).
- **Monitoraggio**: la scheda *All. MGE – Monitoraggio indicatori energetici* con i 4 indicatori (consumo benzina e gasolio in l/100 km, % di km fatti dall'auto elettrica, rendimento FV Prp > 0,8) per anno. Il **risultato** è il valore calcolato dai dati mensili, se ci sono; altrimenti il **valore della scheda**, che si può scrivere o correggere nella colonna omonima. **Stampa la scheda** produce la pagina da firmare.
- **＋ Inserisci mese**: un modulo per mese con elettricità (kWh, F1/F2/F3, potenza, cos φ, costi, fattura), gas, carburanti per tipo, fotovoltaico (produzione, immissione, autoconsumo, producibile, Prp) e km dei mezzi. Il mese proposto è quello appena concluso; sopra il modulo compaiono i mesi senza dati dell'anno, da toccare per aprirli. Se il mese ha già dei dati compaiono nei campi e si possono correggere; un riquadro svuotato del tutto elimina i dati del mese (con conferma).
  - Numeri all'italiana: `3.012` è tremiladodici, i decimali si scrivono con la virgola (`850,5`).
  - Se vuoti si calcolano da soli: i kWh dalla somma F1+F2+F3, l'autoconsumo FV (produzione − immissione), la copertura FV e il Prp (produzione / producibile). Se F1+F2+F3 non torna con il prelievo la pagina lo segnala.
  - Per il fotovoltaico c'è anche la produzione mensile dell'impianto da 30 kW.
  - I **km** servono per gli indicatori 1–3: il l/100 km di un mese si calcola solo se per quel mese sono stati inseriti i km e i litri.
- **Dati**: tabella di tutte le righe, con filtri ed **Esporta CSV**.

## Pagina per chi inserisce le letture (senza password)

Per chi legge i contatori e non deve vedere i dati c'è una pagina a parte, `https://hub.siciet.it/letture/` (cartella `letture/` del repository): non compare nel portale, non è indicizzata e non è collegata a SICIET Energia. All'apertura chiede il **nome e cognome** (nessuna password; il nome resta memorizzato sul telefono) e **che lettura inserire**: *Energia elettrica / Fotovoltaico* (i contatori dei due impianti e i tre contatori interni, come sul foglio di lettura), *Gas* oppure *Acqua*. Prima dell'invio c'è una schermata di controllo; se la lettura è più bassa dell'ultima ricevuta o troppo più alta (virgola dei decimali) la pagina avvisa e chiede conferma.

Le letture **non diventano dati subito**: arrivano in una coda (tabella `invii` del database) e compaiono nella scheda **Letture ricevute** di SICIET Energia (numero tra parentesi accanto al titolo). Per ognuna si vedono nome, data e consumi calcolati; **Accetta** la registra (fotovoltaico: nel mese scelto, completando la produzione del mese; acqua: tra le letture del contatore; gas: tra le letture del gas), **Rifiuta** la scarta. Il nome di chi l'ha inserita resta registrato.

Protezioni (il servizio di invio è l'unica rotta senza password, ma non legge né scrive i dati): nome obbligatorio, date entro 45 giorni, valori numerici entro limiti ragionevoli, al massimo 15 invii l'ora per indirizzo, al massimo 400 letture in attesa, campo trappola contro i programmi automatici, nessun dato restituito. Per attivarla serve **ricopiare `api/worker.js` su Cloudflare** (aggiunge la tabella `invii` e le rotte `/invio`, `/invii`, `/invii/esito`).

## Dove stanno i dati

I dati **non sono nel repository** (il sito è pubblico). Due modi di funzionare, secondo `ENERGIA_CONFIG.api` all'inizio dello script di `index.html`:

1. **Con il servizio di archivio** (`api` compilato: dalla versione 1.3 punta a `https://siciet-energia.amministrazione-c44.workers.dev/api`): i dati stanno nel database D1 di Cloudflare, protetti da password. Chi apre la pagina inserisce nome e password; ogni inserimento è visibile subito sugli altri dispositivi (aggiornamento ogni 30 secondi, `secondi`). Se manca la rete le modifiche restano in coda sul dispositivo e partono da sole ("⏳ N modifiche da inviare").
2. **In locale** (`api` vuoto): i dati restano nella memoria del browser del dispositivo. **Esporta** scarica una copia (`siciet_dashboard_data.json`), **Importa file** la ricarica. Utile per provare; per lavorare in più persone serve il servizio.

**Primo caricamento** – Alla prima apertura la pagina chiede il file `siciet_dashboard_data.json` (generato dal progetto Claude "Analisi Energetica"; con la scheda di monitoraggio aggiunta come `monitoraggio`). Con il servizio attivo i dati vengono caricati sul database una volta sola; poi si lavora dal modulo. **Importa file** riesegue lo stesso caricamento: i mesi del file sostituiscono quelli già presenti con lo stesso mese.

## Attivare il servizio di archivio (Cloudflare)

Lo schema è quello di SICIET InvenTrack, sullo stesso account Cloudflare (piano gratuito).

1. **Cloudflare** → *Archiviazione e database* → **D1 SQL Database** → **Crea database** → nome `siciet-energia`. La tabella la crea il servizio al primo uso.
2. *Workers e Pages* → **Crea** → **Inizia con Hello World** → nome `siciet-energia` → **Distribuisci**.
   - **Modifica codice** → cancellare il codice di esempio, incollare il contenuto di [`api/worker.js`](api/worker.js) (su GitHub: *Raw*, seleziona tutto, copia) → **Distribuisci**;
   - *Associazioni* (Bindings) → **Aggiungi** → **Database D1** → nome variabile `DB`, database `siciet-energia`;
   - *Variabili e segreti* → **Aggiungi** → tipo **Segreto**, nome `PASSWORD`, valore la password da dare a chi inserisce o consulta i dati;
   - facoltativo: variabile `ORIGIN` = `https://hub.siciet.it`, così solo questo sito può chiamare il servizio;
   - annotare l'indirizzo del worker (es. `https://siciet-energia.<nome-account>.workers.dev`).
3. In `index.html` impostare `api: "https://<indirizzo del worker>/api"`.

Verifica: aprire `hub.siciet.it/energia/`, inserire nome e password, caricare il file dati e inserire/correggere un mese. "Servizio non configurato" indica che manca l'associazione `DB` o il segreto `PASSWORD`.

Quando si modifica `api/worker.js` va ricopiato su Cloudflare allo stesso modo (la versione 1.2 ha aggiunto il tipo di voce `fv30`, la 1.3 il tipo `acqua` e la 1.7 il tipo `carbtx` per le transazioni dei carburanti: dopo ogni aggiornamento del file il worker su Cloudflare va ricopiato, altrimenti quei dati restano solo sul dispositivo).

## Limiti

- La password è unica e condivisa: chi la conosce vede e modifica tutti i dati. Va cambiata su Cloudflare se esce dall'azienda.
- I dati stanno nel database D1, non in Microsoft 365: conviene scaricare ogni tanto una copia con **Esporta**.
- La tabella **Flotta** (litri e km per targa) e le note dell'analisi vengono dal file iniziale e non si aggiornano dal modulo mensile; il l/100 km della scheda usa i km totali per tipo di vettura inseriti ogni mese.
- Ricariche elettriche, fatturato e dipendenti non sono tra i dati.
- Le fatture dell'acqua sono lette con il formato dell'Acquedotto del Fiora: un altro fornitore richiede un nuovo lettore.
