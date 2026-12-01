# SICIET CashFlow Aziendale

Cash flow aziendale previsionale letto da Mago4 **in sola lettura**, tutto in locale sul Mac mini (porta 8081).
Sostituisce l'Excel «Analisi Flussi Finanziari» e la procedura di Mago «Generazione movimenti previsionali»
(che non va più lanciata: attualizzazione delle scadenze e assegnazione della banca si calcolano qui, in memoria).

## Fonti (Mago4, solo SELECT)
- Scadenze aperte di clienti e fornitori (`MA_PyblsRcvbls`, `MA_PyblsRcvblsDetails`): residuo per rata, date forzate
  dall'amministrazione (`AN_InstallmentDateFP`, es. 2050) rispettate, banca (AN_Bank → banca di presentazione →
  banca del documento → banca dell'anagrafica), tipo di pagamento, livello di solvibilità, commessa del documento.
- Movimenti finanziari previsionali inseriti a mano nel modulo Analisi finanziaria (`AN_PureForecastFE*`), solo
  quelli non saldati: stipendi, F24, imposte, finanziamenti, affitti, assicurazioni…
  Le righe «SALDO BANCA» sono ignorate (il saldo di partenza viene dai mastrini o da Impostazioni).
- Saldi contabili dei conti di liquidità (`MA_JournalEntriesGLDetail`, `MA_ChartOfAccounts`) e banche aziendali (`MA_Banks`).

La connessione è quella di SICIET Commesse (`../dashboard-commesse/config`, password nel Portachiavi).

## Calcolo
- Saldo di partenza per banca: **proposta dai mastrini** (somma dei conti collegati) oppure **saldo confermato**
  a mano (importo e data, es. home banking) oppure banca esclusa.
- Scadenze di clienti e fornitori già scadute: nel mese corrente (come l'attualizzazione di Mago) o escluse.
- Movimenti manuali con data passata e non segnati «saldata» in Mago: esclusi di default (di solito già pagati e
  quindi già nel saldo della banca) e segnalati.
- Scadenze parcheggiate (data forzata dal 2049 in poi) mai incluse, mostrate a parte.

## Uso
```sh
../dashboard-commesse/.venv/bin/python -m cashflow.estrai     # estrazione (launchd ogni 30 minuti)
../dashboard-commesse/.venv/bin/python server.py --porta 8081  # server (launchd)
../dashboard-commesse/.venv/bin/python -m unittest discover -s tests
```

## Dati (cartella `data/`, esclusa da git: il repository è pubblicato come sito)
- `estrazione.json`: ultima estrazione da Mago.
- `impostazioni.json`: impostazioni salvate dalla pagina Impostazioni.
- `registro_modifiche.jsonl`: ogni modifica delle impostazioni con data e postazione.

## Accessi
Per ora nessun login (scelta: trasparenza). In prospettiva solo Direzione e Amministrazione, con login AD
(vedi il piano degli accessi per persona di SICIET Commesse).
