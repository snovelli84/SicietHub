"""Costruisce dati/libreria.json (blocchi di attività + modelli di scheda fase + procedure) da dati/libreria_fasi.json e crea i profili sito.
La libreria è poi modificabile dal programma: questo script serve solo per partire (non sovrascrive file già esistenti, salvo --forza)."""
import json, re, sys
from pathlib import Path
D = Path(__file__).resolve().parent.parent / "dati"
forza = "--forza" in sys.argv

def slug(s, parole=None):
    r = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return "-".join(r.split("-")[:parole]) if parole else r

def pulisci(nome):
    return re.sub(r"[.:\s]+$", "", nome).strip()

def costruisci():
    src = json.load(open(D / "libreria_fasi.json", encoding="utf-8"))
    varianti, modelli = {}, []
    for f in src["fasi"]:
        ordine, gruppi = [], {}
        for r in f["righe"]:
            n = pulisci(r["attivita"])
            if n not in gruppi:
                gruppi[n] = []; ordine.append(n)
            gruppi[n].append(dict(rischio=r["rischio"], P=r["P"], D=r["D"], valore=r["valore"], misure_impresa=r["misure_impresa"], misure_lavoratori=r["misure_lavoratori"]))
        for n, rischi in gruppi.items():
            varianti.setdefault(n, []).append(rischi)
        modelli.append(dict(id=f["id"], fase=f["fase"], titolo=f["descrizione"], blocchi=[slug(n, 3) for n in ordine]))
    blocchi = []
    for n, v in varianti.items():                       # tra le varianti si tiene la più completa (più rischi, poi più testo)
        migliore = max(v, key=lambda rs: (len(rs), sum(len(" ".join(x["misure_impresa"] + x["misure_lavoratori"])) for x in rs)))
        blocchi.append(dict(id=slug(n, 3), nome=n, rischi=migliore, varianti_nei_modelli=len(v)))
    return dict(versione=2, blocchi=blocchi, modelli_fase=modelli, procedure=src["procedure"])

if __name__ == "__main__":
    if forza or not (D / "libreria.json").exists():
        json.dump(costruisci(), open(D / "libreria.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if forza or not (D / "profili_sito.json").exists():
        json.dump(dict(versione=1, profili=[dict(
            id="nuovo-pignone-firenze", nome="Nuovo Pignone – Firenze (Via Felice Matteucci 2)", ubicazione="Via Felice Matteucci 2, 50127 Firenze (FI)",
            intro="Si prevede che presso il cantiere in oggetto, per la realizzazione delle opere di cui al presente piano, saranno presenti un massimo di {addetti} addetti dell’azienda, con turno di lavoro {turni}.",
            testo=[
 "Ogni attività sarà organizzata in conformità a quanto richiesto dalla committenza, nonché dalla proprietà dello stabilimento.",
 "Per lo svolgimento delle attività impiegheremo le nostre attrezzature.",
 "Per quanto concerne i servizi igienici, i locali di riposo, ecc. si impiegheranno quelli già esistenti all’interno dello stabilimento, con le modalità previste dalla proprietà.",
 "Per la mensa la nostra impresa si organizzerà in modo autonomo, usufruendo di servizi esterni all’azienda.",
 "Il servizio antincendio e di primo soccorso interno sono disponibili durante tutte le ore di lavorazione dello stabilimento, in ogni caso i ns. addetti sono addestrati secondo quanto richiesto dal D.Lgs. 81/08.",
 "Oltre a quanto riportato nel presente POS, si seguiranno scrupolosamente le procedure organizzative e di sicurezza predisposte dalla proprietà.",
 "Presidi antincendio e primo soccorso",
 "La nostra azienda dispone di estintori a polvere e cassette di pronto soccorso a bordo dei propri automezzi. Il contenuto della cassetta risponde ai requisiti dell’allegato 1 al Decreto 388/03.",
 "Piano di emergenza",
 "I percorsi preferenziali sono riportati su una planimetria ubicata nel locale infermeria e nel locale sorveglianza.",
 "L'unità produttiva è dotata di Pronto Soccorso presso l'infermeria di stabilimento, presidiato da personale medico 24h/24 dal lunedì al venerdì, sabato dalle 6:00 alle 20:00. Il servizio di Pronto Soccorso è a disposizione di tutto il personale presente all'interno del sito industriale per qualsiasi tipo di intervento.",
 "Per segnalare un’emergenza è disponibile il numero di emergenza interno 2000 raggiungibile 24/24h oppure il numero 055-4232000 raggiungibile da qualsiasi telefono anche cellulare.",
 "Per il servizio di emergenza è a disposizione una macchina che può far raggiungere al personale medico tutte le aree dell'insediamento in pochi minuti; inoltre i medici hanno a disposizione una borsa per il primo soccorso contenente tutto ciò che è elencato nell'allegato 1 e 2 al Decreto 388/03.",
 "Al verificarsi di una qualsiasi emergenza tutti sono tenuti ad attivarsi senza compromettere la propria e altrui incolumità. È importante specificare il luogo, la tipologia di evento, e l'eventuale presenza di infortunati.",
 "Ogni edificio dispone di piante di emergenza su cui sono riportate le seguenti informazioni: A) vie di esodo e uscite di sicurezza; B) ubicazione del luogo di raccolta; C) ubicazione dei mezzi antincendio.",
 "Qui di seguito quanto estratto dal DUVRI aziendale:",
 "NUMERI UTILI: numero unico di emergenza 112."],
            note="Ricavato dai POS S2051 e S2060 (stesso testo). Il DUVRI del sito va allegato a parte.",
            turni_predefiniti="dalle 8.30 alle 12.00 e dalle 13.30 alle 17.30", addetti_predefiniti="5"),
            dict(id="libero", nome="Altro sito (testo libero)", ubicazione="", intro="Si prevede che presso il cantiere in oggetto, per la realizzazione delle opere di cui al presente piano, saranno presenti un massimo di {addetti} addetti dell’azienda, con turno di lavoro {turni}.",
                 testo=[], note="Scrivi il testo del capitolo 4 per questo sito; potrai poi salvarlo come profilo.", turni_predefiniti="", addetti_predefiniti="")]),
            open(D / "profili_sito.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if forza or not (D / "squadre.json").exists():
        json.dump(dict(squadre=[]), open(D / "squadre.json", "w", encoding="utf-8"), indent=1)
    L = json.load(open(D / "libreria.json", encoding="utf-8"))
    print(len(L["blocchi"]), "blocchi:", [b["id"] for b in L["blocchi"]])
    for m in L["modelli_fase"]: print("modello", m["fase"], "->", m["blocchi"])
