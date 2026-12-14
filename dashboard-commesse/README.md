# Dashboard commesse SICIET

Pagina statica (nessun servizio esterno) che mostra l'andamento delle commesse. I dati si leggono direttamente da Mago4 in sola lettura e la pagina si rigenera a ogni aggiornamento (`launchd`, ogni 30 minuti).

## Dati letti direttamente da Mago4

`sql_aggiorna.py` legge le tabelle di Mago in **sola lettura** e rigenera la dashboard.
**Ricavi** dal riepilogo di Mago (`IM_JobsCostsRevenuesSummary`: fatture − note di credito). **Costi dai documenti**, come la Cronostoria (vista `Vw_EstrattoContoVariantiFATT`: bolle di carico, fatture di acquisto, fatture acconto, DDT e resi a fornitore, con il segno dato da `ActionOnEconomicAnalysis`; più le ore dei rapportini: ore ÷ 3600 × tariffa). Costi: `config/soglie.json` → `sql.costi_da` (`documenti` o `riepilogo`).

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

## Numero di versione
In fondo a ogni pagina: `Versione maggiore.minore.build · generata il …`. La build aumenta a ogni aggiornamento; maggiore e minore si cambiano in `config/versione.json`.

## Configurazione (`config/`)
- `soglie.json`: margine minimo/verde, soglia «da chiudere», ritardo di fatturazione, perimetro.
- `override.json`: per commessa, «dato da verificare» e note (es. S1469).

## Regole
Economia (SM, SL, SF, SC) esclusa; padre + varianti accorpati per `codice[:5]`; aperta se almeno una riga non è Chiusa;
residuo = ordini − fatturato sugli ordini, vuoto e «da chiudere» se entro 5 €. Costi dai documenti di Mago.

## Controlli
La pagina «Qualità dati» mostra l'aggiornamento del riepilogo di Mago, il controllo automatico sui valori noti (`config/verifica_sql.local.json`, non versionato) e le segnalazioni per commessa. I test: `python3 -m unittest discover -s tests`.

**Riservatezza:** `input/`, `data/`, `dist/` sono in `.gitignore`. Non pubblicarli: questa repository è il sito `hub.siciet.it`.
