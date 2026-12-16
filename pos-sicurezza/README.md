# SICIET POS (porta 8094, solo 127.0.0.1)
Aiuta a redigere il Piano Operativo di Sicurezza (D.Lgs. 81/08, All. XV) di una commessa.
- **Commessa e offerta**: da Apertura Commessa (SQLite e allegati, SOLA LETTURA) — scheda cantiere precompilata, elenco documenti, visualizzatore dell'offerta.
- **Libreria delle fasi e dei rischi** (`dati/libreria_fasi.json`, da `strumenti/importa_libreria.py`): 4 fasi, 42 righe con P×D e misure, 3 procedure.
- **Persone, visite e abilitazioni**: Quartaevo (sola lettura, permessi per colonna). Della visita medica si legge solo la data (`DT_HEALTH_GENERAL`). Ogni lettura va in `registro` (db).
- **Mezzi e attrezzature**: `dati/mezzi_attrezzature.json` (elenco provvisorio dagli Allegati 3 dei POS esistenti).
- **Archivio**: `dati/pos.db` (un POS per commessa, revisione di archivio, registro di ogni salvataggio).
- **Accesso**: `config/predefinite.json` → `utenti` (login). Gli amministratori dell'HUB entrano sempre; senza HUB solo dal Mac mini.
Stato: v0.1 (16/12/2026). Manca: generatore del Word (corpo + 3 allegati + organigramma), editor della libreria, avviso in Apertura Commessa, registrazione nell'HUB.
Avvio: launchd `it.siciet.pos.server` (log in ~/Library/Logs/pos/server.log). Test: `python3 -m unittest discover -s tests`.
