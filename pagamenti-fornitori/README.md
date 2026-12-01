# SICIET Pagamenti Fornitori

Fatture fornitori ancora da pagare, per commessa e capo commessa, con il dettaglio della fattura (righe da Mago e PDF
dall'archivio documentale). Tutto in locale sul Mac mini (porta 8082), **sola lettura su Mago**.

## Fase 1 (attiva)
- Elenco delle fatture e note di credito fornitori non pagate: scadenza (date forzate rispettate), importo da pagare
  al netto dei pagamenti parziali, commesse con la loro quota, responsabile (capo della commessa da SICIET Commesse;
  altrimenti Amministrazione), blocco pagamento di Mago, PDF disponibili, ordini a fornitore collegati.
- Soglia di autorizzazione modificabile (partenza 500 € IVA compresa); filtri per responsabile, scadenza, stato, testo.
- Segnala le **scadenze sospette** (scadenza in Mago anteriore alla data della fattura: probabile errore di inserimento).
- Dettaglio: righe della fattura (MA_PurchaseDocDetail) lette al momento, PDF dalla vista
  `SICIET_DMS_M4.dbo.vw_SICIET_AllegatiAcquisti` (solo allegati di fatture, note di credito e ordini a fornitore).

## Fase 2 (da fare)
Autorizza / non autorizza (motivo obbligatorio) da parte dei capi, mail ad amministrazione@siciet.it per le non
autorizzate, solleciti ai capi, vista completa per l'amministrazione, lettura del blocco da Mago. Richiede gli accessi AD.

## Uso
```sh
../dashboard-commesse/.venv/bin/python -m pagamenti.mago        # estrazione (launchd ogni 30 minuti)
../dashboard-commesse/.venv/bin/python server.py --porta 8082     # server (launchd)
../dashboard-commesse/.venv/bin/python -m unittest discover -s tests
```
Dati in `data/` (esclusa da git: il repository è pubblicato come sito).
