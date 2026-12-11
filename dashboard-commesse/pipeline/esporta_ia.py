"""Esporta i dati per ARIA (Open WebUI sul Mac mini): dist/ia/commesse.json + dizionario.md.
Lo strumento servizio/aria/commesse_tool.py legge questi file; nessun dato esce dal Mac."""
import json
from pathlib import Path

DIZIONARIO = """# SICIET Commesse: come leggere i dati

Dati letti da Mago4 (SQL Server) in sola lettura. Aggiornati al {aggiornato}. Ricalcolo dell'analisi economica di Mago: {ricalcolo}.

## Perimetro
- Le commesse sono accorpate per i primi 5 caratteri del codice (padre + varianti). Cliente e data di apertura vengono dalla commessa principale.
- Sono escluse: commesse in economia (SM, SL, SF), commesse interne (cliente 00010), sospese senza movimenti, e quelle di capi commessa non più in azienda.
- Capi commessa attuali: {capi}.
- Una commessa è **Aperta** se almeno una delle sue righe non è chiusa; **Chiusa** altrimenti. La data di chiusura è quella registrata in Mago (ultimo passaggio a «Chiusa»): se manca, è «n.d.».

## Importi (euro)
- **Ricavi** = fatture di vendita più fatture di acconto meno note di credito. La fattura finale storna l'acconto con una riga negativa, quindi l'acconto non è contato due volte.
- **Costi diretti** = dai documenti di Mago: ore dei rapportini (ore × tariffa), bolle di carico, fatture di acquisto, fatture acconto, DDT (prelievi da magazzino), resi a fornitore. Possono essere più alti dei costi del Prospetto Margine Economico di Mago, che non conta le righe di fattura di tipo articolo senza bolla di carico.
- **MLC** (margine di contribuzione lordo) = ricavi − costi. **MLC %** = MLC / ricavi. Non è il «ricarico» della Cronostoria, che è MLC / costi.
- Soglie: margine minimo {minimo} %, margine buono (verde) da {verde} %. Sotto il minimo la commessa è da attenzionare; sotto 0 è in perdita.
- **Ordine cliente (atteso)** = somma delle righe d'ordine non annullate. **Fatturato netto** = fatture + acconti − note di credito (ricavi di Mago, uguale alla Cronostoria). **Residuo da fatturare** = ordine − fatturato netto; le righe di fattura non collegate all'ordine sono segnalate a parte. Se il residuo è entro {da_chiudere} euro la commessa è «da chiudere» e ordine e residuo restano vuoti.
- Commesse aperte con importi a zero sono «in avvio / senza movimenti».

## Incassi
- Dalle partite clienti di Mago: per ogni fattura la scadenza (rate), gli incassi e se è saldata.
- Gli importi delle partite sono IVA compresa: **incassato**, **da incassare** e **scaduto** sono riportati sull'imponibile della commessa nella stessa proporzione (fattura incassata al 40 % = 40 % del suo imponibile). Le note di credito sono in negativo (compensano le fatture).
- Se una fattura riguarda più commesse, l'incasso è ripartito in proporzione all'imponibile delle righe (approssimazione).
- **Scaduto** = parte non incassata delle rate con scadenza passata. **Giorni di ritardo** = giorni tra la scadenza della rata e l'incasso che la copre (o fino a oggi se non ancora incassata).
- Le partite molto vecchie ancora aperte possono essere crediti mai chiusi in contabilità: verificarle con l'amministrazione.

## Tipologie di commessa
- Tipologia = gruppo commessa scelto in Mago all'apertura (es. INSTALEL, FOTOV., MANUT), quella della commessa principale.
- Il **fatturato per tipologia** è per periodo di fatturazione (mese di competenza nel riepilogo di Mago) e comprende anche le commesse in economia e quelle fuori dal perimetro della dashboard (ex capi commessa), indicate a parte; escluse le commesse interne.

## Cash flow di commessa
- Stessi dati del report «Cash Flow» di Mago: partite di clienti e fornitori con la commessa indicata sulla riga, più le ore dei rapportini come uscite.
- **Incassi** e **pagamenti a fornitori**: alla data effettiva, IVA compresa (sono flussi di cassa). **Personale**: costo orario dei rapportini alla data del rapportino.
- **Saldo di cassa** = incassi − pagamenti − personale. **Previsti**: rate non ancora incassate o pagate, alla scadenza (se già scadute, nel mese corrente).
- Attenzione: con clienti in split payment o reverse charge gli incassi sono senza IVA mentre i fornitori sono pagati con IVA (recuperata a parte): il saldo di cassa della commessa può risultare più basso del margine.

## Avvertenze
- I numeri sono aggiornati all'ultimo ricalcolo dell'analisi economica di Mago: i documenti registrati dopo non sono nei ricavi.
- Le previsioni mensili (futuro) sono stime: il residuo distribuito dal mese corrente all'ultima consegna prevista.
- Documenti con data impossibile restano nei totali ma sono segnalati («documenti_data_errata»).
- Quando non sai una risposta dai dati, dillo: non inventare importi.
"""


def esporta(commesse, cfg, estratto_il, freschezza, cartella, fatturato_tipologie=None):
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    attivi = ", ".join(a.title() for a in cfg["perimetro"]["capi_attivi"])
    ric = (freschezza or {}).get("ricalcolo_il") or "n.d."
    (cartella / "dizionario.md").write_text(DIZIONARIO.format(
        aggiornato=estratto_il[:16].replace("T", " "), ricalcolo=ric.replace("T", " ")[:16], capi=attivi,
        minimo=cfg["margine_minimo_pct"], verde=cfg["margine_verde_pct"], da_chiudere=cfg["soglia_da_chiudere_euro"]), encoding="utf-8")
    dati = dict(estratto_il=estratto_il, freschezza=freschezza, soglie=dict(
        margine_minimo_pct=cfg["margine_minimo_pct"], margine_verde_pct=cfg["margine_verde_pct"], da_chiudere_euro=cfg["soglia_da_chiudere_euro"]),
        commesse=commesse, fatturato_tipologie=fatturato_tipologie)
    (cartella / "commesse.json").write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return cartella
