"""
title: SICIET Commesse
author: SICIET
description: Interroga i dati delle commesse (ricavi, costi, margini, ordini, fatture) letti da Mago4. Sola lettura.
requirements:
version: 0.1.0
"""
import json
from pathlib import Path

try:
    from pydantic import BaseModel, Field
except ImportError:                                   # per i test fuori da Open WebUI
    BaseModel = object
    Field = lambda default=None, **k: default


def _eur(v):
    return "n.d." if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v):
    return "n.d." if v is None else f"{v:.1f}".replace(".", ",") + " %"


def _data(s):
    return "n.d." if not s else f"{s[8:10]}/{s[5:7]}/{s[:4]}"


class Tools:
    class Valves(BaseModel):
        cartella_dati: str = Field(default="/Users/siciet_ai/SicietHub/dashboard-commesse/dist/ia",
                                   description="Cartella con commesse.json e dizionario.md creati da sql_aggiorna.py")

    def __init__(self):
        self.valves = self.Valves()

    # ------------------------------------------------------------------ interni
    def _carica(self):
        f = Path(self.valves.cartella_dati) / "commesse.json"
        if not f.exists():
            raise FileNotFoundError("Dati non trovati: l'aggiornamento da Mago non è ancora stato eseguito.")
        return json.loads(f.read_text(encoding="utf-8"))

    def _filtra(self, d, testo="", capo="", cliente="", stato=""):
        out = []
        for c in d["commesse"]:
            if testo and testo.lower() not in f"{c['codice']} {c['descrizione']} {c['cliente']}".lower():
                continue
            if capo and capo.lower() not in c["capo"].lower():
                continue
            if cliente and cliente.lower() not in c["cliente"].lower():
                continue
            if stato and c["stato"].lower() != stato.lower():
                continue
            out.append(c)
        return out

    def _riga(self, c):
        mp = _pct(c["mlc_pct"])
        return (f"{c['codice']} · {c['descrizione'][:60]} · {c['cliente']} · capo {c['capo']} · {c['stato']} · "
                f"ricavi {_eur(c['ricavi'])} · costi {_eur(c['costi'])} · MLC {_eur(c['mlc'])} ({mp})")

    def _testata(self, d):
        f = d.get("freschezza") or {}
        return f"[Dati aggiornati al {_data(d['estratto_il'][:10])}; ricalcolo analisi economica di Mago: {_data((f.get('ricalcolo_il') or '')[:10])}]"

    # ------------------------------------------------------------------ strumenti per il modello
    def dizionario(self) -> str:
        """Spiega come sono calcolati ricavi, costi, MLC, residuo e il perimetro delle commesse. Usalo quando serve chiarire un numero."""
        return (Path(self.valves.cartella_dati) / "dizionario.md").read_text(encoding="utf-8")

    def stato_dati(self) -> str:
        """Dice quanto sono aggiornati i dati delle commesse e se l'analisi economica di Mago è stata ricalcolata di recente."""
        d = self._carica(); f = d.get("freschezza") or {}
        return (f"Estrazione da Mago: {d['estratto_il'].replace('T', ' ')}. Ultimo ricalcolo dell'analisi economica: {(f.get('ricalcolo_il') or 'n.d.').replace('T', ' ')} "
                f"({f.get('ritardo_ore', 'n.d.')} ore prima dell'estrazione; stato: {f.get('stato', 'n.d.')}). "
                f"Documenti registrati dopo il ricalcolo: {', '.join(f.get('documenti_dopo_ricalcolo') or []) or 'nessuno'}.")

    def riepilogo_azienda(self, stato: str = "", capo: str = "") -> str:
        """Totali di ricavi, costi e margine delle commesse. Filtri facoltativi: stato ('Aperta' o 'Chiusa') e capo commessa (anche solo il cognome)."""
        d = self._carica(); L = self._filtra(d, capo=capo, stato=stato)
        r, c = sum(x["ricavi"] for x in L), sum(x["costi"] for x in L)
        return (f"{self._testata(d)} {len(L)} commesse{(' ' + stato.lower()) if stato else ''}{(' di ' + capo) if capo else ''}: "
                f"ricavi {_eur(r)}, costi {_eur(c)}, MLC {_eur(r - c)}" + (f" ({_pct((r - c) / r * 100)})" if r else "") + ".")

    def riepilogo_per_capo(self, stato: str = "") -> str:
        """Ricavi, costi e margine per ogni capo commessa. Filtro facoltativo: stato ('Aperta' o 'Chiusa')."""
        d = self._carica(); L = self._filtra(d, stato=stato); per = {}
        for x in L:
            p = per.setdefault(x["capo"], [0, 0.0, 0.0]); p[0] += 1; p[1] += x["ricavi"]; p[2] += x["costi"]
        righe = [f"{k}: {v[0]} commesse, ricavi {_eur(v[1])}, costi {_eur(v[2])}, MLC {_eur(v[1] - v[2])}" + (f" ({_pct((v[1] - v[2]) / v[1] * 100)})" if v[1] else "")
                 for k, v in sorted(per.items(), key=lambda kv: -kv[1][1])]
        return self._testata(d) + "\n" + "\n".join(righe)

    def cerca_commesse(self, testo: str = "", capo: str = "", cliente: str = "", stato: str = "", limite: int = 15) -> str:
        """Cerca commesse per codice, descrizione, cliente, capo commessa o stato ('Aperta'/'Chiusa'). Restituisce le prime per ricavi."""
        d = self._carica(); L = sorted(self._filtra(d, testo, capo, cliente, stato), key=lambda x: -x["ricavi"])
        return f"{self._testata(d)} {len(L)} commesse trovate" + (f", prime {limite}:\n" if len(L) > limite else ":\n") + "\n".join(self._riga(x) for x in L[:limite])

    def commesse_critiche(self, capo: str = "", limite: int = 15) -> str:
        """Commesse aperte o recenti in perdita, sotto il margine minimo, aperte senza ordini o da chiudere."""
        d = self._carica(); S = d["soglie"]; L = self._filtra(d, capo=capo); out = []
        for x in L:
            motivi = []
            if x["ricavi"] > 0 and x["mlc"] < 0: motivi.append("in perdita")
            elif x["mlc_pct"] is not None and x["mlc_pct"] < S["margine_minimo_pct"] and x["ricavi"] > 0: motivi.append(f"margine sotto il minimo ({S['margine_minimo_pct']} %)")
            if "aperta_senza_ordini" in x["anomalie"]: motivi.append("aperta senza ordini")
            if x.get("da_chiudere"): motivi.append("da chiudere")
            if motivi: out.append((x, motivi))
        out.sort(key=lambda t: -t[0]["ricavi"])
        return f"{self._testata(d)} {len(out)} commesse da attenzionare:\n" + "\n".join(f"{self._riga(x)} → {', '.join(m)}" for x, m in out[:limite])

    def dettaglio_commessa(self, codice: str) -> str:
        """Tutti i dati di una commessa (codice come S1469): importi, costi per tipologia, ordini, fatture emesse, segnalazioni."""
        d = self._carica(); c = next((x for x in d["commesse"] if x["codice"].lower() == codice.strip().lower()), None)
        if not c: return f"Commessa {codice} non trovata tra quelle monitorate (potrebbe essere esclusa: economia, interna, sospesa o di un capo non più in azienda)."
        t = "\n".join(f"  - {k}: {_eur(v)}" for k, v in (c.get("costi_tipo") or {}).items()) or "  n.d."
        f = c.get("fatture_emesse") or []
        ff = "\n".join(f"  - {_data(r[0])} {r[1]} {r[2]}: {_eur(r[3])}" for r in f[-12:]) or "  nessuna"
        return (f"{self._testata(d)}\n{c['codice']} · {c['descrizione']}\nCliente {c['cliente']} · capo {c['capo']} · {c['stato']} · aperta il {_data(c['apertura'])} · chiusa il {_data(c['chiusura'])}\n"
                f"Ricavi {_eur(c['ricavi'])} · costi {_eur(c['costi'])} · MLC {_eur(c['mlc'])} ({_pct(c['mlc_pct'])})\n"
                f"Ordine cliente {_eur(c.get('ordine_totale_sql'))} · fatturato su ordini {_eur(c.get('fatt_ordini_sql'))} · residuo {_eur(c.get('residuo'))}"
                f"{' (da chiudere)' if c.get('da_chiudere') else ''}\nOre lavorate: {c.get('ore_lavorate') or 0:.0f}\nCosti per tipologia:\n{t}\n"
                f"Costi del Prospetto Margine Economico di Mago: {_eur(c.get('costi_riepilogo'))}\nFatture emesse ({len(f)}, ultime 12):\n{ff}\n"
                f"Segnalazioni: {', '.join(c['anomalie']) or 'nessuna'}")
