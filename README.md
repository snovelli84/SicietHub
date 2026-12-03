# SICIET HUB

Portale web con l'elenco delle app aziendali. Toccando un'app:

- **se è installata** sul telefono, viene aperta;
- **se non è installata**, l'utente viene portato allo store (App Store su iOS, Play Store su Android);
- **da PC in sede** (rete aziendale) si apre il programma installato sul PC, se configurato (es. Teams; per Outlook prima la versione web, poi l'app);
- **da PC fuori sede** si apre la versione web, se esiste (es. ZConnect → portale HR); altrimenti compare un pannello con i link agli store. Le app solo per smartphone (MyPerfetto, AuthPoint, Splashtop SOS) da PC non compaiono.

Dopo il tocco compare sempre anche un pannello con i pulsanti "Apri" e "Scarica", come riserva nel caso l'apertura automatica non funzioni.

Il sito è statico (HTML/JS, nessun build): basta pubblicare la cartella su un qualsiasi hosting HTTPS (GitHub Pages, IIS, Apache, Azure Static Web Apps…).
I dipendenti possono aggiungerlo alla schermata Home ("Aggiungi a Home" su iOS / "Installa app" su Android): si apre a schermo intero come un'app.

**Visualizzazione PC / smartphone** – In fondo alla pagina il selettore *Automatica · PC · Smartphone*. "Automatica" (predefinita) segue il dispositivo; scegliendo PC o Smartphone si vedono le app dell'altra visualizzazione e la scelta resta memorizzata su quel dispositivo finché non si torna su "Automatica". In vista Smartphone da PC le app mostrano i link agli store (da PC non si possono aprire); in vista PC da smartphone si aprono le versioni web.

**Saluto e meteo** – In cima al portale: "Buongiorno/Buon pomeriggio/Buonasera *Nome*, bentornato su SICIET HUB. Buon lavoro!" con accanto il foglietto del calendario da tavolo (mese, giorno, giorno della settimana; non richiede Internet) e il riquadro METEO (icona, temperatura attuale, descrizione, minima e massima del giorno). Sugli schermi stretti i due riquadri si compattano per stare sulla stessa riga. Il nome lo scrive l'utente con la matita accanto al saluto e resta memorizzato sul dispositivo (se ha già usato il modulo ferie si usa quel nome). Il meteo arriva da [Open-Meteo](https://open-meteo.com) (gratuito, senza chiave), viene tenuto per 30 minuti e, se il servizio non risponde, il riquadro non compare. Località e coordinate in `SICIET_METEO` (`apps.js`); il codice è in [`saluto.js`](saluto.js).

## Aggiungere o modificare un'app

Tutto si configura in [`apps.js`](apps.js). Esempio:

```js
{
  id: "teams",
  name: "Teams",
  description: "Chat, chiamate e riunioni con colleghi e clienti.",
  category: "Comunicazione",
  emoji: "💬",
  ios:     { scheme: "msteams://", store: "https://apps.apple.com/it/app/microsoft-teams/id1113153706" },
  android: { package: "com.microsoft.teams", scheme: "msteams" },
  web: "https://teams.microsoft.com/",
  verified: true
}
```

- `android.package`: è il valore `id=` nell'indirizzo della pagina Play Store dell'app.
- `ios.store`: l'indirizzo della pagina App Store.
- `soloSede: true`: l'app compare solo quando si è nella rete aziendale (IP in `SICIET_OFFICE_IPS`); con `soloDesktop: true` solo da PC in sede (es. QuartaEVO e Servizi Quadri sui server interni).
- `soloMobile: true`: l'app non compare quando il portale è aperto da PC (es. MyPerfetto, AuthPoint, Splashtop SOS). `soloDesktop: true`: compare solo da PC.
- `web`: da PC si apre direttamente questo indirizzo (es. ZConnect apre il portale HR); senza `web`, da PC compare un pannello con i link agli store.
- Servizi solo web (es. NinjaOne): basta indicare `web` senza `ios`/`android`; al tocco si apre il sito su qualsiasi dispositivo. Con `webSede` si indica un indirizzo diverso da usare quando si è nella rete aziendale: la sede si riconosce dall'IP pubblico (`SICIET_OFFICE_IPS` in `apps.js`, verificato tramite `api.ipify.org`). Es. MailStore: in sede `https://mailstore.siciet.it:8462`, fuori sede `https://mailstore.siciet.it`. Con `iconStoreId` si può usare l'icona dell'eventuale app sull'App Store.
- Icona: viene presa in automatico dall'App Store (icona ufficiale), usando l'ID nel link `ios.store`. Viene salvata nel browser per 7 giorni. Se non è disponibile si usa l'`emoji`. Per forzare un'immagine diversa si può indicare `icon: "https://..."`.
- `desktop.scheme`: l'indirizzo che apre il programma sul PC (es. `msteams:`). Si usa solo da PC in sede. `desktop.name` serve se il programma ha un nome diverso (es. MyPerfetto da PC apre Mago4).
- `scheme`: l'indirizzo "speciale" che apre l'app (es. `msteams://`). Va chiesto al fornitore dell'app o cercato nella sua documentazione.

## Come funziona (e limiti)

**Android** – Se lo scheme è noto si usa un link `intent://` con il package dell'app: Chrome e Samsung Internet aprono l'app se presente, altrimenti vanno direttamente al Play Store. È il metodo ufficiale e affidabile. Se lo scheme non è noto si apre la pagina Play Store, che mostra **Apri** se l'app è già installata o **Installa** se non lo è.

**iOS** – Apple non permette a una pagina web di sapere se un'app è installata. La pagina prova ad aprire lo scheme dell'app; se dopo 2,5 secondi la pagina è ancora visibile, va all'App Store (dove comunque compare **Apri** se l'app c'è). Safari può chiedere conferma ("Aprire in Teams?") o mostrare un avviso di indirizzo non valido se l'app manca: è un comportamento di iOS, non eliminabile.

**Scheme da verificare** – Per Teams e Outlook gli scheme sono documentati. Per MyPerfetto, ZConnect e AuthPoint gli scheme iOS sono tentativi (`verified: false`): se non funzionano, l'utente finisce comunque sull'App Store. Lo stesso tentativo è usato su Android: se lo scheme è sbagliato Chrome apre il Play Store (con il pulsante **Apri**), quindi non ci sono effetti negativi. Gli scheme corretti vanno chiesti ai fornitori (Zucchetti, WatchGuard, Perfetto).

## App desktop dalla rete aziendale

**Come si riconosce la sede** – Da PC la pagina chiede il proprio IP pubblico a `api.ipify.org` e lo confronta con `SICIET_OFFICE_IPS` in [`apps.js`](apps.js). Se l'IP della sede cambia (o si aggiunge una sede), va aggiornata quella lista. Chi lavora in VPN risulta "in sede" solo se la VPN fa uscire anche il traffico Internet dalla sede. Se il controllo non risponde entro 3 secondi, il PC è considerato fuori sede.

**Configurazione dei PC** – Il file [`desktop/protocolli-siciet.reg`](desktop/protocolli-siciet.reg) (da distribuire via GPO o Intune):

1. registra lo scheme `siciet-outlook:`, che apre Outlook classico di Microsoft 365 (`OUTLOOK.EXE` in `C:\Program Files\Microsoft Office\root\Office16`);
2. imposta la policy di Edge e Chrome `AutoLaunchProtocolsFromOrigins`, così il browser non chiede "Aprire Microsoft Teams?" ogni volta, solo per `https://hub.siciet.it`.

Con lo stesso schema si può far aprire altri programmi: si sceglie uno scheme (es. `siciet-nomeprogramma:`), lo si registra nel `.reg` e lo si indica in `desktop.scheme`. Attenzione: Sophos blocca il browser quando avvia cmd, PowerShell o Esplora risorse (per questo Mago4, che è un'applicazione ClickOnce, non è stato aggiunto); il comando registrato deve avviare direttamente l'eseguibile del programma.

**Limiti** – Il browser non dice se il programma si è aperto davvero: per questo dopo il click compare sempre un pannello con "Apri" e "Apri versione web" come riserva. Teams (`msteams:`) è documentato. Per Outlook si apre prima la versione web; in sede il pannello offre anche Outlook classico (`desktop.preferWeb`).

## Pulsante MailStore in Outlook

La cartella [`outlook/`](outlook/) contiene un componente aggiuntivo di Outlook che aggiunge il pulsante **MailStore** in Outlook Web e nel nuovo Outlook. Il pulsante apre un pannello con il collegamento a MailStore Web Access (`https://mailstore.siciet.it`). È un semplice collegamento: non richiede certificati o porte aperte su MailStore, perché il pannello è ospitato su questo sito.

Installazione (una volta, da amministratore):

1. Interfaccia di amministrazione di Microsoft 365 → **Impostazioni → App integrate → Carica app personalizzate**.
2. Tipo di app: **Componente aggiuntivo di Office**; caricare il file `outlook/manifest.xml` (o indicare `https://hub.siciet.it/outlook/manifest.xml`).
3. Assegnare l'app a tutta l'organizzazione o a un gruppo e confermare. Può servire fino a qualche ora prima che compaia.

Uso: aprire un messaggio in Outlook → **App** (o i "…" della barra del messaggio) → **MailStore** → **Apri archivio MailStore**.

Se si modifica `manifest.xml` aumentare `<Version>`, senza cambiare `<Id>`.

## Richiesta ferie e permessi

L'app **Ferie e permessi** (categoria Risorse umane, definita in `apps.js` come le altre) apre [`richieste.html`](richieste.html): un modulo con nome, cognome ed email del dipendente (obbligatoria, anche personale), una o più voci (Ferie, Permesso, Permesso L.104, Donazione sangue, Altro; ciascuna a giornate intere o a ore) e note. Con **+ Aggiungi un'altra voce** si chiedono più periodi o permessi diversi nella stessa richiesta (fino a 10): nell'email le voci sono in ordine di data, con il totale di giorni e ore. All'invio la richiesta arriva via email agli addetti del personale. Non serve un account o un'email aziendale: nome, cognome ed email restano memorizzati sul dispositivo per le richieste successive.

**Invio delle email** – Il sito è statico, quindi le email le spedisce [EmailJS](https://www.emailjs.com) (gratuito fino a 200 invii al mese), collegato alla casella Microsoft 365 dedicata agli invii. Le credenziali della casella restano su EmailJS; nella pagina ci sono solo tre codici pubblici, in `RICHIESTE_CONFIG` all'inizio dello script di `richieste.html`:

- `serviceId` (`siciet_hub`): la casella collegata, in *Email Services*;
- `templateId` (`richiesta_ferie`): il modello della email, in *Email Templates*;
- `publicKey`: in *Account → General*.

Il servizio `siciet_hub` è di tipo **SMTP server** (`smtp.office365.com`, porta 587) con la casella dedicata agli invii. Le email escono come **SICIET HUB** da una casella condivisa generica (`From Email` nel modello), su cui la casella degli invii ha il permesso **Invia come**: così non compare l'indirizzo di una persona.

Destinatari, mittente, oggetto e testo si cambiano nel modello su EmailJS, senza toccare il sito. Il campo **To Email** del modello deve contenere indirizzi fissi, mai una variabile `{{…}}`: altrimenti il modulo potrebbe essere usato per mandare email ad altri indirizzi dalla casella aziendale. Per lo stesso motivo `{{email}}` va usata solo in **Reply To** (così rispondendo si scrive al dipendente) e mai in CC o BCC. Il modulo passa al modello le variabili `{{subject}}`, `{{dipendente}}`, `{{email}}`, `{{voci}}` (una voce per riga: nel modello va dentro un `<pre>`), `{{totale}}`, `{{note}}` e `{{inviata_il}}`.

Nello stesso punto di `richieste.html` si possono cambiare i tipi di richiesta (`tipi`) e quelli proposti a ore (`tipiAOre`). Se uno dei tre codici è vuoto il modulo funziona in prova: mostra il riepilogo ma non invia nulla.

**Allegato .ics (opzionale)** – Con `allegatoIcs: true` in `RICHIESTE_CONFIG` ogni email porta in allegato un file `.ics` con tutte le voci (variabile `{{ics}}`, creata da [`calendar.js`](calendar.js)). Richiede un piano EmailJS a pagamento: nel modello, scheda **Attachments**, allegato di tipo **Variable Attachment**, parametro `ics`, nome file `richiesta.ics`, tipo `text/calendar`. Con il piano gratuito resta disattivato e si usa il pulsante qui sotto.

**Aggiungi al calendario** – La email contiene il pulsante **Aggiungi al calendario**, che apre [`calendario.html`](calendario.html) con le voci della richiesta. Per ogni voce: **Aggiungi a Outlook** apre Outlook sul web / nuovo Outlook con l'evento compilato (titolo "Tipo – Cognome Nome"), **Scarica .ics** crea il file per Outlook classico (evento segnato come Disponibile); con più voci **Scarica tutti (.ics)** crea un unico file. I dati viaggiano nel link dopo `#` (variabile `{{calendario}}`, codificata dal modulo); la pagina li controlla e li mostra solo come testo. Nel modello EmailJS l'indirizzo del pulsante è fisso:

```html
<p><a href="https://hub.siciet.it/calendario.html#{{calendario}}" style="display:inline-block;background:#005baa;color:#ffffff;text-decoration:none;font-weight:bold;padding:10px 18px;border-radius:8px">Aggiungi al calendario</a></p>
```

**Limiti** – Il modulo non verifica chi lo compila: chiunque abbia il link può inviare una richiesta con qualsiasi nome. Gli addetti devono quindi considerare l'email come una segnalazione da confermare con il dipendente. I giorni lavorativi indicati contano lunedì–venerdì e non tengono conto delle festività.

## Altri progetti

La cartella [`quality/`](quality/) contiene **SICIET Quality** (controllo qualità dei componenti per JOB e TAG), un progetto separato che non compare nel portale: vedi [`quality/README.md`](quality/README.md).

La cartella [`sharedocs/`](sharedocs/) contiene **SICIET ShareDocs** (transmittal e ciclo di revisione documentale con i clienti), all'indirizzo `https://hub.siciet.it/sharedocs/`: per ora la pagina di test di connessione a Microsoft 365 (Entra ID e SharePoint), vedi [`sharedocs/README.md`](sharedocs/README.md). Non compare nel portale.

La cartella [`hr/`](hr/) contiene **SICIET HR** (comunicazione delle nuove assunzioni al consulente del lavoro e agli uffici interni), raggiungibile solo all'indirizzo `https://hub.siciet.it/hr` e protetta da password: vedi [`hr/README.md`](hr/README.md).

La cartella [`inventrack/`](inventrack/) contiene **SICIET InvenTrack** (inventario del magazzino generale e dei magazzini di commessa: report del gestionale, conteggio dal telefono, Excel delle differenze), all'indirizzo `https://hub.siciet.it/inventrack/` e protetta da password: vedi [`inventrack/README.md`](inventrack/README.md). Non compare nel portale.

La cartella [`pdr/`](pdr/) contiene **SICIET PDR 125** (stato ed evidenze degli indicatori dell'audit UNI/PdR 125:2022 sulla parità di genere, punteggio stimato e scheda stampabile), raggiungibile solo all'indirizzo `https://hub.siciet.it/pdr/`. Non compare nel portale: vedi [`pdr/README.md`](pdr/README.md).

La cartella [`energia/`](energia/) contiene **SICIET Energia** (dashboard dei consumi di elettricità, gas, carburanti, fotovoltaico e flotta, con la scheda di monitoraggio degli indicatori e l'inserimento mese per mese), all'indirizzo `https://hub.siciet.it/energia/`. Non compare nel portale. I dati **non sono nel repository**: stanno nel database di un servizio Cloudflare protetto da password, oppure (finché il servizio non è attivato) solo nel browser del dispositivo: vedi [`energia/README.md`](energia/README.md).

## Webapp installata sui PC (NinjaOne)

Lo script [`desktop/installa-webapp-siciethub.ps1`](desktop/installa-webapp-siciethub.ps1) imposta la policy `WebAppInstallForceList` di Chrome ed Edge: il browser installa SICIET HUB come app per tutti gli utenti del PC (icona nel menu Start e sul desktop, finestra senza barra degli indirizzi). Tocca solo la voce di SICIET HUB: le altre app e policy restano come sono.

Con NinjaOne: **Amministrazione → Libreria → Automazione → Aggiungi script**, linguaggio PowerShell, esecuzione come **Sistema**, incollando il contenuto del file; poi eseguirlo sui dispositivi o inserirlo in una policy. Il browser applica la policy al riavvio successivo (o subito da `chrome://policy` / `edge://policy` → *Ricarica criteri*).

Così com'è, **senza parametri**, lo script installa la webapp in Chrome ed Edge e la apre **con Chrome all'accesso a Windows di qualsiasi utente**, tramite l'attività pianificata "SICIET HUB - apertura all'accesso" (20 secondi dopo l'accesso, `chrome.exe --app=https://hub.siciet.it/`, gruppo Utenti senza privilegi elevati). Sono stati provati e scartati, perché sui PC aziendali non aprivano la webapp, la policy `WebAppSettings`/`run_on_os_login` di Chrome e un collegamento nella cartella Esecuzione automatica comune: lo script li toglie.

Parametri facoltativi (campo *Parametri preimpostati* dello script), solo se serve cambiare il comportamento:
- `-NonAprireAlLogin`: installa la webapp ma non la apre all'accesso a Windows;
- `-Browser Edge`: all'accesso la apre con Edge invece che con Chrome;
- `-ApriAllAvvio`: apre anche hub.siciet.it come scheda all'avvio di Chrome ed Edge (`RestoreOnStartup` = 4);
- `-Rimuovi`: toglie la webapp e le aperture automatiche impostate dallo script.

Lo script descrive lo stato voluto: rieseguendolo con `-NonAprireAlLogin` l'apertura all'accesso viene tolta.

## Pagina Direzione

[`direzione/`](direzione/index.html) (`https://hub.siciet.it/direzione/`) raccoglie i collegamenti ai servizi interni per la direzione: SICIET Commesse, SICIET Cash Flow Aziendale, SICIET Pagamenti Fornitori, SICIET Energia e SICIET Aria (sul Mac Mini in sede, `10.10.60.14`), SICIET PDR 125 (online, con la sua password). Non è collegata dal portale e non è indicizzata dai motori di ricerca.

- I collegamenti compaiono **solo dalla rete aziendale** (stesso controllo dell'IP del portale, `SICIET_OFFICE_IPS`); fuori sede compare "Disponibile solo dalla rete aziendale".
- **Non è una protezione**: il codice della pagina è pubblico. I servizi restano protetti dalle loro password e quelli sul Mac Mini non sono raggiungibili da fuori.
- **Loghi** (cartella `direzione/logo/`, copiati dalla grafica comune del Mac Mini): atomo SICIET (`mark.png`) + barra + scritta vettoriale del servizio (`commesse.svg`, `cashflow.svg`, `pagamenti.svg`, `energia.svg`), con le stesse proporzioni del lockup di Commesse; Aria usa il suo logo quadrato (`aria.png`). SICIET PDR 125 non ha un logo proprio (i suoi file sono una copia del logo «HUB») e per ora mostra un simbolo. Se un'immagine non si carica compare il simbolo di riserva.
- I servizi si configurano in `SERVIZI_DIREZIONE`, all'inizio dello script della pagina (nome, descrizione, `url`, `dove`: `macmini` / `online`, icona). Con `url` vuoto la scheda mostra "Indirizzo da configurare".
- Accesso con Microsoft 365 (fase successiva): va messo **davanti** alla pagina, per esempio con Cloudflare Access collegato a Entra ID, senza modificarla.
