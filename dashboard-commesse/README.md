# Dashboard commesse SICIET

Pagina statica (nessun servizio esterno) che mostra l'andamento delle commesse. Si aggiorna con un comando.

```bash
pip install beautifulsoup4 lxml pdfplumber
python3 aggiorna.py
```

Poi si apre `dist/index.html` (anche con doppio clic o da cartella di rete). In alto compare «Dati aggiornati al …».

## File da sostituire in `input/`
| File | Nome |
|---|---|
| Prospetti Margine Economico (uno per capo commessa) | `Prospetto - <nome>.html` |
| Elenco Commesse per Tipologia (con Stato) | `Elenco Commesse per Tipologia.pdf` |
| Elenco con responsabile (opzionale) | `Lista commesse*.pdf` |
| Fatture emesse | `Fatture emesse.pdf` |
| Totali responsabili (controllo) | `Totali responsabili.html` |
| Ordini da cliente | `Ordini da cliente.pdf` |
| Excel v6 (per il confronto, non ancora implementato) | `Andamento_commesse_per_capo_commessa*.xlsx` |

La data «aggiornato al» è presa da una data `gg_mm_aa` nel nome di un file di `input/`, altrimenti dalla data dei file.

## Modalità SQL: dati letti direttamente da Mago4 (consigliata)

Invece dei file esportati, `sql_aggiorna.py` legge le tabelle di Mago in **sola lettura** e rigenera la dashboard.
**Ricavi** dal riepilogo di Mago (`IM_JobsCostsRevenuesSummary`: fatture − note di credito, coincide con il Prospetto). **Costi dai documenti**, come la Cronostoria (vista `Vw_EstrattoContoVariantiFATT`: bolle di carico, fatture di acquisto, fatture acconto, DDT e resi a fornitore, con il segno dato da `ActionOnEconomicAnalysis`; più le ore dei rapportini: ore ÷ 3600 × tariffa). Il Prospetto di Mago perde le righe di fattura di tipo articolo senza bolla di carico: dove i due non coincidono la commessa è segnalata in Qualità dati. Costi: `config/soglie.json` → `sql.costi_da` (`documenti` o `riepilogo`).

```bash
pip install pyodbc                       # e il driver: brew install msodbcsql18 (Mac)
python3 sql_aggiorna.py --verifica       # estrae e controlla i valori noti, senza scrivere nulla
python3 sql_aggiorna.py                  # estrae e rigenera dist/index.html
```

**Impostazioni** (`config/sql.json`, non versionato): `{"server": "...", "database": "...", "utente": "..."}`; gli altri valori sono già in `config/soglie.json` (voce `sql`).
**Password:** mai nei file. Variabile d'ambiente `SICIET_SQL_PASSWORD` oppure Portachiavi di macOS:
`security add-generic-password -s siciet-sql -a siciet -w` (poi la inserisci quando richiesto).
**Utente SQL:** dedicato e di sola lettura (SELECT sulle tabelle `MA_Jobs`, `MA_CustSupp`, `MA_SaleOrd`, `MA_SaleOrdDetails`, `MA_SaleDocDetail`, `IM_JobsSummary`, `IM_JobsHistoryStates`, `IM_JobsCostsRevenuesSummary`, `IM_WorkingReports`, `IM_WorkingReportsDetails`, `MA_SaleDoc`, `MA_PurchaseDoc`, `MA_InventoryEntries` e la vista `Vw_EstrattoContoVariantiFATT`). Il programma accetta solo query `SELECT`.

Regole usate: ricavi = fatture − note di credito; documenti con data vuota o impossibile restano nei totali, vanno al mese valido più vicino e sono segnalati in Qualità dati;
data di chiusura = quella registrata in Mago (ultimo passaggio a «Chiusa» nello storico stati; senza data → «n.d.», nessuna stima); ordine = righe d'ordine non annullate; fatturato sugli ordini = righe di fattura collegate all'ordine.

**Aggiornamento automatico** (Mac): un job `launchd` che lancia `python3 sql_aggiorna.py` ogni 30-60 minuti; la dashboard è un file statico (`dist/index.html`) servibile in intranet con `python3 -m http.server --directory dist`.
La versione pubblica cifrata (`--pubblica`) è opzionale: senza quell'opzione non viene toccato nulla in `commesse/`.

Confronto con una Cronostoria: `python3 tools/leggi_cronostoria.py FILE.pdf --confronta` (richiede `pip install pdfplumber`): costi per tipo di documento, PDF contro database.

Test: `python3 tests/test_sql.py` (prova la logica su un piccolo database SQLite che imita Mago).

## ARIA (Open WebUI)
A ogni aggiornamento SQL vengono scritti `dist/ia/commesse.json` e `dist/ia/dizionario.md`; lo strumento `servizio/aria/commesse_tool.py` (da installare in Open WebUI, vedi `AVVIO_MAC_MINI.md` sezione 5) li legge e risponde con numeri esatti (cerca commesse, dettaglio, riepilogo per capo, commesse critiche, freschezza dei dati).

## Caricamento dati dal browser (scheda «Carica dati»)

Dalla pagina pubblicata (`hub.siciet.it/commesse/`, dopo la password) la scheda **Carica dati** permette di aggiornare i dati senza
usare Python: per ogni capo commessa il prospetto totale (HTML/XML), poi i PDF dell'elenco commesse, dell'elenco con responsabile, degli
ordini e delle fatture emesse. Si può caricare anche un solo file: gli altri restano come sono. Il programma legge i file nel browser,
mostra un confronto «prima / dopo» con i controlli di riconciliazione e, con **Pubblica per tutti**, manda il risultato **cifrato** al servizio.

Il motore che legge i file è `web/js/motore.js`: replica le regole di `pipeline/` ed è verificato contro la pipeline Python
(`npm install` poi `node tests/confronta_motore.mjs`: stessi risultati su tutte le commesse).

### Attivare il servizio di pubblicazione (una volta, in Cloudflare)
1. Cloudflare → *Workers e Pages* → **Crea** → *Worker* → incolla il contenuto di [`servizio/worker.js`](servizio/worker.js) → *Deploy*.
2. *Archiviazione e database* → **KV** → crea uno spazio dei nomi `commesse`; nel Worker → *Impostazioni → Associazioni* → **Aggiungi → Spazio dei nomi KV**, nome variabile **`DATI_COMMESSE`**.
3. Worker → *Impostazioni → Variabili e segreti*: **`PASSWORD_CARICO`** (tipo *Segreto*, la password per caricare dati) e, facoltativa, **`ORIGIN`** = `https://hub.siciet.it`.
4. Scrivi l'indirizzo del Worker (es. `https://commesse.xxx.workers.dev`) in `config/soglie.json`, voce **`api_url`**, rilancia `python3 aggiorna.py` e pubblica `commesse/`.

Finché `api_url` è vuoto la scheda funziona **in prova**: si caricano e si controllano i file e si vedono i risultati in quella sessione, ma non si pubblica.
La password della dashboard (lettura) e `PASSWORD_CARICO` (scrittura) sono diverse; i dati sul servizio sono cifrati con la prima, che il servizio non conosce.
Il servizio tiene anche la versione precedente (`GET /dati?v=precedente`).

## Numero di versione
In fondo a ogni pagina: `Versione maggiore.minore.build · generata il …`. La build aumenta a ogni `aggiorna.py`; maggiore e minore si cambiano in `config/versione.json`.
In fondo compare anche la fonte dei dati («caricamento del …» se arrivano dal servizio).

## Configurazione (`config/`)
- `soglie.json`: margine minimo/verde, soglia «da chiudere», ritardo di fatturazione, perimetro.
- `override.json`: per commessa, «dato da verificare» e note (es. S1469).

## Regole
Economia (SM, SL, SF) esclusa; padre + varianti accorpati per `codice[:5]`; aperta se almeno una riga non è Chiusa;
residuo = ordini − fatturato sugli ordini, vuoto e «da chiudere» se entro 5 €. Costi: dal Prospetto in modalità file, dai documenti in modalità SQL.

## Riconciliazione
`data/riconciliazione.txt` e la pagina «Qualità dati». I test (`python3 -m unittest discover -s tests`) falliscono se
i totali per capo non coincidono con le intestazioni dei prospetti.

**Riservatezza:** `input/`, `data/`, `dist/` sono in `.gitignore`. Non pubblicarli: questa repository è il sito `hub.siciet.it`.
