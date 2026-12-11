"""
title: SICIET Pagamenti Fornitori
author: SICIET
description: Fatture fornitori da pagare, scadenze, autorizzazioni dei capi commessa e (solo Amministrazione e Direzione) documenti e contratti dei subappaltatori. Sola lettura: nessuna decisione si prende da qui.
requirements:
version: 0.1.0
"""
import json
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from pydantic import BaseModel, Field
except ImportError:                                   # per i test fuori da Open WebUI
    BaseModel = object
    Field = lambda default=None, **k: default

STATI = {"da_valutare": "da valutare dal capo", "parziale": "autorizzata in parte", "autorizzata": "autorizzata", "da_bloccare": "NON autorizzata (da bloccare)",
         "bloccata_in_mago": "bloccata in Mago", "risolta": "risolta", "sotto_soglia": "sotto soglia"}
SEMAFORO = {"verde": "in regola", "arancione": "incompleto", "rosso": "bloccato"}


def _eur(v):
    return "n.d." if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _data(s):
    return "n.d." if not s else f"{s[8:10]}/{s[5:7]}/{s[:4]}"


def _n(s):
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().replace("'", "").replace(".", "").strip()


class Tools:
    class Valves(BaseModel):
        url: str = Field(default="http://127.0.0.1:8082", description="Indirizzo di SICIET Pagamenti Fornitori sul Mac mini")
        file_permessi: str = Field(default="/Users/siciet_ai/SicietHub/hub-interno/dati-locali/aria-utenti.json",
                                   description="Chi è chi, scritto dal HUB. Vuoto = prova senza controllo (solo per i test).")

    def __init__(self):
        self.valves = self.Valves()
        self._dati = None                              # per i test: sostituisce le chiamate HTTP

    # ------------------------------------------------------------------ interni
    def _intestazioni(self, utente):
        """Le intestazioni con cui Pagamenti riconosce chi chiede (le stesse che passa il HUB): capi = solo le proprie fatture."""
        if not self.valves.file_permessi:
            return {}
        try:
            d = json.loads(Path(self.valves.file_permessi).read_text(encoding="utf-8"))[str(utente["email"]).lower()]
        except Exception:
            raise PermissionError("Non sei abilitato: entra in ARIA dall'Area riservata di SICIET HUB.") from None
        servizi = d.get("servizi")
        if servizi is not None and "pagamenti" not in servizi:
            raise PermissionError("Non hai accesso ai pagamenti ai fornitori.")
        gruppi = d.get("gruppi") or (["R_Direzione"] if d.get("tutto") else ["R_CapiCommessa"])
        h = {"X-Hub-Utente": urllib.parse.quote(d.get("nome") or d.get("capo") or "ARIA"), "X-Hub-Gruppi": urllib.parse.quote(",".join(gruppi))}
        if not d.get("tutto"):
            h["X-Hub-Solo-Mie"] = "1"
        return h

    def _get(self, percorso, utente):
        if self._dati is not None:
            return self._dati(percorso, utente)
        req = urllib.request.Request(self.valves.url.rstrip("/") + percorso, headers=self._intestazioni(utente))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise PermissionError("Questa informazione è riservata ad Amministrazione e Direzione.") from None
            raise RuntimeError(f"SICIET Pagamenti ha risposto {e.code}.") from None
        except urllib.error.URLError:
            raise RuntimeError("SICIET Pagamenti non risponde in questo momento.") from None

    def _fatture(self, utente):
        d = self._get("/api/fatture", utente)
        return d["fatture"], d

    def _err(self, e):
        return f"Richiesta non eseguibile: {e} Non rispondere con dati diversi da quelli richiesti."

    def _riga(self, f):
        quote = "; ".join(f"{q['commessa']} ({q['responsabile']})" for q in f.get("commesse") or []) or "senza commessa"
        sem = f" · documenti {SEMAFORO[f['documenti']['semaforo']]}" if f.get("documenti") else ""
        return (f"{f['fornitore']} · fattura {f['numero']} del {_data(f['data'])} · da pagare {_eur(f['da_pagare'])} · scadenza {_data(f['scadenza'])}"
                + (f" · SCADUTA da {-f['giorni_alla_scadenza']} giorni" if f.get("scaduta") else f" · tra {f['giorni_alla_scadenza']} giorni")
                + f" · {STATI.get(f['stato'], f['stato'])} · commesse {quote}{sem}" + (" · bloccata in Mago" if f.get("bloccata_mago") else ""))

    def _filtra(self, F, fornitore="", commessa="", scadenza="", stato=""):
        out = []
        for f in F:
            if fornitore and _n(fornitore) not in _n(f["fornitore"]):
                continue
            if commessa and not any(_n(commessa) in _n(q["commessa"]) for q in f.get("commesse") or []):
                continue
            if stato and f["stato"] != stato:
                continue
            g = f.get("giorni_alla_scadenza")
            if scadenza == "scadute" and not f.get("scaduta"):
                continue
            if scadenza.isdigit() and not (g is not None and g <= int(scadenza)):
                continue
            out.append(f)
        return out

    # ------------------------------------------------------------------ strumenti per il modello
    def riepilogo_pagamenti(self, __user__: dict = None) -> str:
        """Quadro delle fatture fornitori ancora da pagare: quante sono, quanto valgono, quante scadute, quante in scadenza e a che punto è l'autorizzazione dei capi commessa."""
        try:
            F, d = self._fatture(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        tot = sum(f["da_pagare"] for f in F)
        scad = [f for f in F if f.get("scaduta")]
        s15 = [f for f in F if not f.get("scaduta") and f.get("giorni_alla_scadenza") is not None and f["giorni_alla_scadenza"] <= 15]
        per = {}
        for f in F:
            per.setdefault(f["stato"], []).append(f)
        righe = [f"- {STATI.get(k, k)}: {len(v)} fatture, {_eur(sum(x['da_pagare'] for x in v))}" for k, v in sorted(per.items())]
        extra = ""
        if d.get("documenti_abilitato"):
            sub = [f for f in F if f.get("documenti")]
            extra = (f"\nSubappalti (documenti): {len(sub)} fatture di subappaltatori, di cui {sum(1 for f in sub if f['documenti']['semaforo'] == 'rosso')} bloccate "
                     f"e {sum(1 for f in sub if f['documenti']['semaforo'] == 'arancione')} incomplete.")
        solo = " (solo le fatture delle tue commesse)" if d.get("solo_mie") else ""
        return (f"Dati Mago al {str(d.get('estratto_il', ''))[:16].replace('T', ' ')}{solo}. Fatture da pagare: {len(F)} per {_eur(tot)} (da pagare, IVA compresa). "
                f"Scadute: {len(scad)} per {_eur(sum(f['da_pagare'] for f in scad))}. In scadenza entro 15 giorni: {len(s15)} per {_eur(sum(f['da_pagare'] for f in s15))}.\n"
                "Per stato di autorizzazione:\n" + "\n".join(righe) + extra)

    def fatture_fornitori(self, fornitore: str = "", commessa: str = "", scadenza: str = "", stato: str = "", limite: int = 20, __user__: dict = None) -> str:
        """
        Fatture fornitori ancora da pagare, dalla più urgente.
        :param fornitore: parte del nome del fornitore; vuoto = tutti.
        :param commessa: codice commessa, es. S2044; vuoto = tutte.
        :param scadenza: «scadute» per le sole scadute, oppure un numero di giorni (15, 30, 60) per quelle in scadenza entro quel termine; vuoto = tutte.
        :param stato: da_valutare, parziale, autorizzata, da_bloccare, bloccata_in_mago; vuoto = tutti.
        :param limite: numero massimo di fatture da elencare (il totale è sempre indicato).
        """
        try:
            F, d = self._fatture(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        L = sorted(self._filtra(F, fornitore, commessa, str(scadenza or ""), stato), key=lambda f: (f.get("giorni_alla_scadenza") is None, f.get("giorni_alla_scadenza") or 0))
        tot = sum(f["da_pagare"] for f in L)
        filtri = ", ".join(f"{k} {v}" for k, v in (("fornitore", fornitore), ("commessa", commessa), ("scadenza", scadenza), ("stato", stato)) if v) or "nessuno"
        righe = [self._riga(f) for f in L[:max(1, int(limite))]]
        resto = f"\n(altre {len(L) - len(righe)} non elencate)" if len(L) > len(righe) else ""
        return f"Filtri: {filtri}. {len(L)} fatture per {_eur(tot)} da pagare.\n" + ("\n".join(righe) if righe else "Nessuna fattura.") + resto

    def fatture_in_scadenza(self, giorni: int = 7, __user__: dict = None) -> str:
        """Fatture fornitori che scadono nei prossimi giorni a partire da oggi (7 = questa settimana, 30 = questo mese), con il totale; elenca a parte quelle già scadute. Usalo per «cosa scade questa settimana / nei prossimi giorni / entro fine mese».
        :param giorni: numero di giorni da oggi (7 per «questa settimana», 14, 30 per «questo mese»).
        """
        try:
            F, d = self._fatture(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        from datetime import date, timedelta
        oggi = date.today()
        g = max(1, int(giorni or 7))
        prossime = sorted((f for f in F if not f.get("scaduta") and f.get("giorni_alla_scadenza") is not None and f["giorni_alla_scadenza"] <= g),
                          key=lambda f: f["giorni_alla_scadenza"])
        scadute = [f for f in F if f.get("scaduta")]
        solo = " (solo le fatture delle tue commesse)" if d.get("solo_mie") else ""
        out = [f"Oggi è {oggi.strftime('%d/%m/%Y')}. Dati Mago al {str(d.get('estratto_il', ''))[:16].replace('T', ' ')}{solo}.",
               f"In scadenza da oggi al {(oggi + timedelta(days=g)).strftime('%d/%m/%Y')} ({g} giorni): {len(prossime)} fatture per {_eur(sum(f['da_pagare'] for f in prossime))}."]
        out += [self._riga(f) for f in prossime[:40]] or ["Nessuna fattura in scadenza in questo periodo."]
        if len(prossime) > 40:
            out.append(f"(altre {len(prossime) - 40} non elencate)")
        out.append(f"Già scadute e ancora da pagare: {len(scadute)} fatture per {_eur(sum(f['da_pagare'] for f in scadute))} (elenco con fatture_fornitori, scadenza «scadute»).")
        return "\n".join(out)

    def scheda_fornitore(self, fornitore: str, __user__: dict = None) -> str:
        """Tutto su un fornitore: fatture aperte e scadenze; per Amministrazione e Direzione anche i documenti legali (DURC, DURF…) e i contratti di subappalto.
        :param fornitore: parte del nome del fornitore.
        """
        try:
            F, d = self._fatture(__user__)
            L = self._filtra(F, fornitore)
            nomi = sorted({f["fornitore"] for f in L})
            if not L:
                return f"Nessuna fattura aperta per «{fornitore}»."
            if len(nomi) > 1:
                return f"«{fornitore}» corrisponde a più fornitori: {'; '.join(nomi)}. Richiama lo strumento con il nome completo."
            L.sort(key=lambda f: f.get("giorni_alla_scadenza") or 0)
            out = [f"{nomi[0]}: {len(L)} fatture aperte per {_eur(sum(f['da_pagare'] for f in L))}."] + [self._riga(f) for f in L[:20]]
            piva = next((f.get("fornitore_piva") for f in L if f.get("fornitore_piva")), "")
            if d.get("documenti_abilitato") and piva:
                out.append(self._documenti(piva, __user__))
            return "\n".join(out)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)

    def _documenti(self, piva, utente):
        try:
            s = self._get(f"/api/fornitore-documenti/{piva}", utente)
        except (PermissionError, RuntimeError):
            return ""
        r = ["Documenti del subappaltatore:"]
        for t in s["tipi"]:
            if t["richiesto"] or t["documenti"] or t.get("quartaevo"):
                r.append(f"- {t['nome']}: {t['stato']} ({t['nota']})" + (f"; buchi di copertura: {len(t['buchi'])}" if t.get("buchi") else ""))
        ct = (s.get("contratti") or {}).get("elenco") or []
        if ct:
            r.append("Contratti: " + "; ".join(f"{c['id']} {c['stato']} commessa {c['commessa'] or 'n.d.'}" for c in ct))
        elif (s.get("contratti") or {}).get("disponibile"):
            r.append("Contratti: nessuno nel registro.")
        return "\n".join(r)

    def documenti_mancanti_fornitore(self, fornitore: str, __user__: dict = None) -> str:
        """Documenti mancanti, scaduti o in scadenza di un fornitore subappaltatore (DURC, DURF, regolarità retributiva, DM10/F24/Uniemens, visura, polizza), con le sue fatture aperte: serve per preparare la mail di richiesta documenti (solo Amministrazione e Direzione).
        :param fornitore: parte del nome del fornitore (es. Montesi).
        """
        try:
            F, d = self._fatture(__user__)
            L = self._filtra(F, fornitore)
            nomi = sorted({f["fornitore"] for f in L})
            if not nomi:
                return f"Nessun fornitore con fatture aperte per «{fornitore}»."
            if len(nomi) > 1:
                return f"«{fornitore}» corrisponde a più fornitori: {'; '.join(nomi)}. Richiama lo strumento con il nome completo."
            piva = next((f.get("fornitore_piva") for f in L if f.get("fornitore_piva")), "")
            s = self._get(f"/api/fornitore-documenti/{piva}", __user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        da_chiedere, ok = [], []
        for t in s["tipi"]:
            if not t["richiesto"] and t["stato"] in ("nr", "ok"):
                continue
            if t["stato"] in ("ok", "nr"):
                ok.append(t["nome"])
            else:
                da_chiedere.append(f"- {t['nome']}: {t['stato']}" + (f" ({t['nota']})" if t.get("nota") else "")
                                   + (f"; valido fino al {_data(t['valido_fino'])}" if t.get("valido_fino") else ""))
        fatt = "; ".join(f"fattura {f['numero']} del {_data(f['data'])} di {_eur(f['da_pagare'])}" for f in L[:8])
        return (f"{nomi[0]} (P.IVA {piva}).\nDocumenti da richiedere o rinnovare:\n" + ("\n".join(da_chiedere) or "nessuno: i documenti sono in regola")
                + (f"\nGià in regola: {', '.join(ok)}." if ok else "") + f"\nFatture aperte: {fatt}."
                + "\nPer la mail: indirizzo del fornitore non disponibile (lascialo da compilare); firma «Ufficio Amministrazione SICIET»; non inventare nomi di persone; "
                  "elenca solo i documenti qui sopra e ricorda che senza documenti in regola il pagamento resta sospeso.")

    def subappalti_da_controllare(self, __user__: dict = None) -> str:
        """Elenco dei subappaltatori con documenti scaduti o mancanti e senza contratto valido (solo Amministrazione e Direzione)."""
        try:
            d = self._get("/api/fornitori-documenti", __user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        R = d["fornitori"]
        righe = []
        for r in sorted(R, key=lambda r: ({"rosso": 0, "arancione": 1, "verde": 2}[r["semaforo"]], r["fornitore"])):
            prob = [f"{k.upper()} {'scaduto il ' + _data(v['valido_fino']) if v['stato'] == 'scaduto' and v.get('valido_fino') else v['stato']}" for k, v in r["tipi"].items()
                    if k in ("durc", "durf") and v.get("stato") not in ("ok", "nr", None)]
            if r["semaforo"] != "verde" or not r["contratti"]:
                righe.append(f"{r['fornitore']} · documenti {SEMAFORO[r['semaforo']]}" + (" (" + ", ".join(prob) + ")" if prob else "")
                             + (f" · contratti validi {', '.join(r['contratti'])}" if r["contratti"] else " · NESSUN contratto valido")
                             + (f" · {r['n_fatture']} fatture aperte per {_eur(r['aperto'])}" if r["n_fatture"] else ""))
        return (f"{len(R)} subappaltatori, {sum(1 for r in R if r['semaforo'] == 'rosso')} con documenti scaduti, {sum(1 for r in R if r['semaforo'] == 'arancione')} incompleti, "
                f"{sum(1 for r in R if not r['contratti'])} senza contratto valido.\n" + "\n".join(righe))
