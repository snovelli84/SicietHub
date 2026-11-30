# Avvio sul Mac mini (modalità SQL)

Stato al 30/11/2026. Codice e test pronti; **mai provato sul database vero**: il primo lancio è la verifica.

## 1. Installazione (una volta)
```bash
git clone <repo> && cd SicietHub/dashboard-commesse     # branch claude/quirky-ritchie-drmsr9
brew install msodbcsql18 && pip3 install pyodbc cryptography
security add-generic-password -s siciet-sql -a siciet -w   # password dell'utente SQL di sola lettura
```
`config/sql.json` (non versionato): `{"server": "...", "database": "...", "utente": "..."}`.
`config/verifica_sql.local.json` (non versionato): valori noti per il controllo automatico (vedi `config/verifica_sql.example.json`).

## 2. Primo lancio
```bash
python3 tests/test_sql.py                 # logica (SQLite)
python3 sql_aggiorna.py --verifica        # legge Mago, non scrive nulla
```
I valori attesi sono in `config/verifica_sql.local.json` (non versionato).

## 3. Cosa è stato accertato
- Una Cronostoria (63 pagine) è stata letta riga per riga: il totale costi si ricostruisce al centesimo come bolle di carico + fatture di acquisto + DDT netti + ore dei rapportini. Nessun errore interno, nessun doppio conteggio.
- Il riepilogo di Mago (e quindi il Prospetto) non conta le righe di fattura di acquisto di tipo articolo (`TipoRiga = 3538947`) registrate senza bolla di carico: sottostima i costi, circa il 2-3 % del totale aziendale ma concentrato su poche commesse.
- Il riepilogo si aggiorna solo con il ricalcolo dell'analisi economica (lanciato a mano il 30/11 alle 08:55): prima di allora i costi erano gonfiati per ore non ricalcolate.
- «Ricarico» della Cronostoria = (ricavi − costi) / costi; MLC % della dashboard = (ricavi − costi) / ricavi.
- Importi e commesse di riferimento: nel file locale `config/note_verifiche.local.md` (non su git: copialo a mano dal Mac di lavoro precedente, insieme a `config/verifica_sql.local.json`).

## 4. Da verificare sul Mac (ordine consigliato)
1. Esportare 3-4 Cronostorie (con «dalla data» molto indietro, es. 01/01/2000; PDF) e confrontarle con lo strumento `python3 tools/leggi_cronostoria.py FILE.pdf --confronta` (serve `pip install pdfplumber`: stampa i costi per tipo di documento, Cronostoria contro database, e segnala le differenze). Scegliere commesse di altri capi: una grande, una media, una piccola. Il confronto è la prova che i tipi documento inclusi (`sql` → query `costi_documenti`) sono giusti. Da decidere: **reso da cliente (6684703)** è escluso; **fatture acconto (6684707)** e **reso a fornitore (6684706)** sono inclusi senza prova (in S1469 non ci sono).
2. Responsabili non mappati in `config/soglie.json` → `sql.responsabili` (S0250, S0014, ALI01, S0002, S0287, S0342, S0356, S0124, I0090, SIMO): confermato che non sono più in azienda, le loro commesse restano escluse. Il codice `PICCIOLINI` è Picciolini Vincenzo (non più in azienda, distinto dal figlio Giacomo `S0349`); `S0386` e `S0394` sono entrambi Moreschi Riccardo.
3. Stato `19595268` (1 commessa): sconosciuto. Commesse «Chiusa» con `Disabled=1` (40): trattate come chiuse valide.
4. Ricavi: controllare che le note di credito siano contate col segno giusto su qualche commessa con NC.
5. Chiedere al consulente il **ricalcolo notturno** dell'analisi economica e di valutare il problema delle righe articolo senza bolla.
6. Poi: job `launchd` ogni 30-60 minuti, pagina servita in rete (con password), uscita per ARIA (JSON + dizionario dati).

## 5. ARIA (Open WebUI sul Mac mini)
`sql_aggiorna.py` scrive a ogni aggiornamento `dist/ia/commesse.json` e `dist/ia/dizionario.md`. Lo strumento `servizio/aria/commesse_tool.py` li legge (sola lettura, nessuna rete).
1. Open WebUI → **Area di lavoro → Strumenti → +** → incolla il contenuto di `servizio/aria/commesse_tool.py` → salva.
2. Nelle impostazioni dello strumento (ingranaggio) controlla che `cartella_dati` punti a `.../dashboard-commesse/dist/ia`.
3. **Accesso:** limita lo strumento al solo utente/gruppo autorizzato (margini e costi sono riservati): nell'elenco degli strumenti, «Accesso», non lasciarlo pubblico.
4. In una chat attiva lo strumento sul modello (il modello deve supportare le chiamate a funzioni, es. Llama 3.1+ / Qwen 2.5+ con Ollama) e prova: «Com'è l'andamento delle commesse di Benni?», «Dettaglio della S1469», «Quali commesse sono in perdita?».
