# SICIET ADF – rapporti dal campo

Pagina per i **tecnici sul campo** (Acquedotto del Fiora e le altre commesse di interventi), pubblicata su `https://hub.siciet.it/adf/` (cartella [`adf/`](.) di questa repository, come InvenTrack). Non compare nel portale e non è indicizzata. Si aggiunge alla schermata Home del telefono.

Il tecnico entra con il **nome utente e la password che gli dà l'ufficio**, sceglie la commessa e l'intervento (ODL), indica com'è andata (in corso / sospeso / finito), le ore, la squadra, le **attività svolte**, i **materiali**, i problemi, e allega le **foto**. Il rapporto arriva nella scheda «Dal campo» di SICIET Interventi Fiora (Mac mini), da dove l'ufficio compila il consuntivo.

**Senza rete** il rapporto (con le foto) resta sul telefono e parte da solo appena torna la copertura; in alto compare «N rapporti in attesa di invio».

## Come funziona

```
telefono  →  Cloudflare Worker «siciet-adf» (D1)  ←  Mac mini (ogni 2 minuti, solo in uscita)
 pagina       cassetta della posta temporanea          porta su ODL aperti e utenti,
 /adf/        rapporti + foto                          ritira i rapporti e li fa cancellare
```

- La pagina è statica; **non contiene dati né chiavi**.
- Il servizio ([`api/worker.js`](api/worker.js)) tiene gli utenti (solo impronta della password), l'elenco degli ODL aperti **senza importi** e, per poco, i rapporti non ancora ritirati. Dopo l'importazione il Mac mini li fa cancellare.
- Il Mac mini **non apre porte** verso internet. Utenti e commesse abilitate si gestiscono da SICIET Interventi Fiora → Impostazioni → *Tecnici sul campo*.
- Password: nessuna copia in chiaro. Dopo 8 errori in 15 minuti il login si blocca per un po'. Disattivando un tecnico o cambiando la password il suo telefono perde l'accesso subito.

## Messa in linea (una volta)

1. **Cloudflare** → *Archiviazione e database* → **D1 SQL Database** → **Crea database** → nome `siciet-adf`. Le tabelle le crea il servizio.
2. **Workers e Pages** → **Crea applicazione** → **Worker** (partendo dal modello «Hello World») → nome `siciet-adf` → *Distribuisci* → **Modifica codice**: cancella tutto, incolla il contenuto di `adf/api/worker.js` → *Distribuisci*.
3. Nel worker: **Impostazioni → Associazioni → Aggiungi → Database D1** → nome variabile `DB`, database `siciet-adf`.
4. **Impostazioni → Variabili e segreti** → aggiungi come **Segreto**:
   - `FIRMA`: una stringa lunga a caso (es. da `openssl rand -hex 32` sul Mac mini);
   - `CHIAVE_MAC`: un'altra stringa lunga a caso (`openssl rand -hex 32`), **la stessa** che darai al Mac mini;
   - (facoltativo, consigliato) `ORIGIN` = `https://hub.siciet.it` come variabile normale: solo questo sito potrà chiamare il servizio.
5. L'indirizzo del worker sarà `https://siciet-adf.amministrazione-c44.workers.dev` (quello scritto in `adf/adf.js`; se il nome è diverso, va corretto lì).
6. **Mac mini**: `~/SicietHub/dashboard-commesse/.venv/bin/python ~/SicietHub/interventi-fiora/tools/adf_config.py` → indirizzo del worker e `CHIAVE_MAC` (finisce nel Portachiavi).
7. In SICIET Interventi Fiora → Impostazioni → *Tecnici sul campo* → **Sincronizza ora**: lo stato deve diventare «0 rapporti importati». Poi si creano i tecnici.
8. Pubblicare la cartella `adf/` su GitHub (commit e push), come per le altre pagine.

## Prova senza Cloudflare

`python adf/test/prova_worker.py` (serve il venv di `dashboard-commesse`): esegue il vero `worker.js` in Chromium con un database SQLite al posto di D1, il vero Mac mini (`adf_sync.py`) e la vera pagina dei tecnici: login, blocco dopo 8 errori, ODL solo delle commesse abilitate, rapporto e foto, importazione, revoca, invio dopo mancanza di rete.
