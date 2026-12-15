# SICIET Costi Generali (porta 8093, solo 127.0.0.1; HUB: https://hub.siciet.it:8453)
Costi generali di SICIET letti **da Mago in tempo reale** (sola lettura): anno in corso contro l'anno precedente, con altri anni a scelta.
Solo Direzione e Amministrazione (il controllo è dell'HUB: `permessi.json`, Gestione accessi).

- **Quali conti**: quelli del piano dei conti di Mago (`MA_ChartOfAccounts`) con la nota che inizia per **GENERAL** (GENERALE/GENERALI) tra i `06xxxxxx` di 8 cifre. Nota GIANNUTRI e note vuote (costi di commessa) restano fuori. Per includere un conto basta scrivere GENERALE nel campo Note in Mago.
- **Saldi**: `MA_JournalEntriesGLDetail` + `MA_JournalEntries`, dare − avere (segno dare = 4980736), anno = anno della data di registrazione, **escluse le scritture di chiusura (causale BCE)**. Verificato: per il 2024 i conti coincidono al centesimo con il vecchio Excel.
- **Imposte sul reddito** = classe 0620 (escluse nel totale «senza imposte»). **Anno chiuso** = in Mago esiste la sua scrittura BCE.
- **Periodo**: «stesso periodo» (dal 1/1 allo stesso giorno di ogni anno) o anno intero. Il grafico mensile è sempre senza imposte.
- **Volume d'affari**: per ora dall'Excel di Simone (`config/volume_affari_excel.json`, 2008–2025); correggibile/inseribile dalla pagina (`data/volume_affari.json` + `data/registro.jsonl`). TODO: calcolo automatico dalla dichiarazione IVA.
- Memoria di 30 s sulle letture da Mago (`cache_secondi`), pulsante «Aggiorna da Mago» per rileggere subito.
- Dati in `data/` (esclusa da git). Avvio: launchd `it.siciet.costi.generali` (venv di dashboard-commesse, pyodbc). Prove: `python -m unittest discover -s tests`.
