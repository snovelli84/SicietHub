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
- **Ricavi** = fatture di vendita meno note di credito.
- **Costi diretti** = dai documenti di Mago: ore dei rapportini (ore × tariffa), bolle di carico, fatture di acquisto, fatture acconto, DDT (prelievi da magazzino), resi a fornitore. Possono essere più alti dei costi del Prospetto Margine Economico di Mago, che non conta le righe di fattura di tipo articolo senza bolla di carico.
- **MLC** (margine di contribuzione lordo) = ricavi − costi. **MLC %** = MLC / ricavi. Non è il «ricarico» della Cronostoria, che è MLC / costi.
- Soglie: margine minimo {minimo} %, margine buono (verde) da {verde} %. Sotto il minimo la commessa è da attenzionare; sotto 0 è in perdita.
- **Ordine cliente (atteso)** = somma delle righe d'ordine non annullate. **Fatturato su ordini** = righe di fattura collegate a un ordine. **Residuo da fatturare** = ordine − fatturato su ordini. Se il residuo è entro {da_chiudere} euro la commessa è «da chiudere» e ordine e residuo restano vuoti.
- Commesse aperte con importi a zero sono «in avvio / senza movimenti».

## Avvertenze
- I numeri sono aggiornati all'ultimo ricalcolo dell'analisi economica di Mago: i documenti registrati dopo non sono nei ricavi.
- Le previsioni mensili (futuro) sono stime: il residuo distribuito dal mese corrente all'ultima consegna prevista.
- Documenti con data impossibile restano nei totali ma sono segnalati («documenti_data_errata»).
- Quando non sai una risposta dai dati, dillo: non inventare importi.
"""


def esporta(commesse, cfg, estratto_il, freschezza, cartella):
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    attivi = ", ".join(a.title() for a in cfg["perimetro"]["capi_attivi"])
    ric = (freschezza or {}).get("ricalcolo_il") or "n.d."
    (cartella / "dizionario.md").write_text(DIZIONARIO.format(
        aggiornato=estratto_il[:16].replace("T", " "), ricalcolo=ric.replace("T", " ")[:16], capi=attivi,
        minimo=cfg["margine_minimo_pct"], verde=cfg["margine_verde_pct"], da_chiudere=cfg["soglia_da_chiudere_euro"]), encoding="utf-8")
    dati = dict(estratto_il=estratto_il, freschezza=freschezza, soglie=dict(
        margine_minimo_pct=cfg["margine_minimo_pct"], margine_verde_pct=cfg["margine_verde_pct"], da_chiudere_euro=cfg["soglia_da_chiudere_euro"]),
        commesse=commesse)
    (cartella / "commesse.json").write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return cartella
