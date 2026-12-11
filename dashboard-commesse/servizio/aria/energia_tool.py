"""
title: SICIET Energia
author: SICIET
description: Consumi e costi di energia elettrica, gas, acqua e carburanti dei mezzi, produzione del fotovoltaico (sede di Orbetello e flotta). Sola lettura; riservato alla Direzione.
requirements:
version: 0.1.0
"""
import json
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

try:
    from pydantic import BaseModel, Field
except ImportError:                                   # per i test fuori da Open WebUI
    BaseModel = object
    Field = lambda default=None, **k: default

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
VETTORI = {"elettrico": "energia elettrica", "gas": "gas", "gasolio": "gasolio", "benzina": "benzina", "hvo": "HVO", "adblue": "AdBlue"}


def _eur(v):
    return "n.d." if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _num(v, d=0):
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _n(s):
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().replace("'", "").replace(".", "").strip()


class Tools:
    class Valves(BaseModel):
        url: str = Field(default="http://127.0.0.1:8083", description="Indirizzo di SICIET Energia sul Mac mini")
        file_permessi: str = Field(default="/Users/siciet_ai/SicietHub/hub-interno/dati-locali/aria-utenti.json",
                                   description="Chi è chi, scritto dal HUB. Vuoto = prova senza controllo (solo per i test).")

    def __init__(self):
        self.valves = self.Valves()
        self._voci = None                              # per i test

    # ------------------------------------------------------------------ interni
    def _autorizza(self, utente):
        if not self.valves.file_permessi:
            return
        try:
            d = json.loads(Path(self.valves.file_permessi).read_text(encoding="utf-8"))[str(utente["email"]).lower()]
        except Exception:
            raise PermissionError("Non sei abilitato: entra in ARIA dall'Area riservata di SICIET HUB.") from None
        if "energia" not in (d.get("servizi") or []):
            raise PermissionError("I dati di energia e consumi sono riservati alla Direzione.")

    def _dati(self, utente):
        self._autorizza(utente)
        if self._voci is not None:
            return self._voci
        try:
            with urllib.request.urlopen(self.valves.url.rstrip("/") + "/api/dati", timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))["voci"]
        except (urllib.error.URLError, OSError):
            raise RuntimeError("SICIET Energia non risponde in questo momento.") from None

    def _err(self, e):
        return f"Richiesta non eseguibile: {e} Non rispondere con dati diversi da quelli richiesti."

    def _mensili(self, V, vettore="", anno="", sito=""):
        out = []
        for v in V:
            if v["tipo"] != "mensile":
                continue
            d = v["dati"]
            if vettore and _n(vettore) != _n(d["vettore"]):
                continue
            if anno and str(d["anno"]) != str(anno).strip():
                continue
            if sito and _n(sito) not in _n(d["sito"]):
                continue
            out.append(d)
        return out

    # ------------------------------------------------------------------ strumenti per il modello
    def consumi_e_costi(self, vettore: str = "", anno: str = "", mese: str = "", per_mese: bool = False, __user__: dict = None) -> str:
        """
        Consumi e costi (imponibile) di energia elettrica, gas e carburanti, con il dettaglio per anno o per mese.
        :param vettore: elettrico, gas, gasolio, benzina, HVO, AdBlue; vuoto = tutti.
        :param anno: es. 2025; vuoto = tutti gli anni disponibili (dal 2021).
        :param mese: un solo mese, per nome (ottobre) o numero (10); vuoto = tutti. Con il mese indicare anche l'anno.
        :param per_mese: True per il dettaglio mese per mese (utile con un anno indicato).
        """
        try:
            V = self._dati(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        M = self._mensili(V, vettore, anno)
        if mese:
            mm = str(mese).strip().lower()
            num = int(mm) if mm.isdigit() else next((i + 1 for i, n in enumerate(MESI) if n.startswith(mm[:3])), 0)
            M = [d for d in M if d["mese"] == num]
        if not M:
            return "Nessun dato per questi filtri. Vettori disponibili: " + ", ".join(sorted({d['vettore'] for d in self._mensili(V)})) + "."
        righe = []
        chiavi = sorted({(d["vettore"], d["anno"]) for d in M})
        for vet, a in chiavi:
            L = [d for d in M if d["vettore"] == vet and d["anno"] == a]
            q, c = sum(d["quantita"] or 0 for d in L), sum(d["costo"] or 0 for d in L)
            mesi = sorted({d["mese"] for d in L})
            riga = f"{a} · {VETTORI.get(_n(vet), vet)}: {_num(q)} {L[0]['um']}, costo {_eur(c)} ({len(mesi)} mesi con dati)" + (f", {_eur(c / q)} per {L[0]['um']}" if q else "")
            righe.append(riga)
            if per_mese:
                for m in mesi:
                    ml = [d for d in L if d["mese"] == m]
                    righe.append(f"   {MESI[m - 1]}: {_num(sum(d['quantita'] or 0 for d in ml))} {L[0]['um']}, {_eur(sum(d['costo'] or 0 for d in ml))}")
        tot = ""
        if len({d["vettore"] for d in M}) > 1:
            sede = ("elettrico", "energia elettrica", "gas")
            for a in sorted({d["anno"] for d in M}):
                Ma = [d for d in M if d["anno"] == a]
                cs = sum(d["costo"] or 0 for d in Ma if _n(d["vettore"]) in [_n(x) for x in sede])
                cc = sum(d["costo"] or 0 for d in Ma) - cs
                et = f"{a} " + (MESI[num - 1] if mese else "")
                tot += (f"\nTOTALE {et.strip()} (già sommati, non rifare le somme): ENERGIA DELLE SEDI (elettricità + gas) {_eur(cs)}; "
                        f"CARBURANTI E ADDITIVI (gasolio, benzina, HVO, AdBlue) {_eur(cc)}; complessivo {_eur(cs + cc)}. "
                        "Per «energia» senza altre precisazioni riporta elettricità e gas e indica a parte i carburanti.")
        return "Costi senza IVA, da fatture di SICIET Energia. Gli anni parziali hanno meno mesi.\n" + "\n".join(righe) + tot

    def confronto_anni(self, vettore: str, anno1: str, anno2: str, __user__: dict = None) -> str:
        """
        Confronta consumo e costo di un vettore tra due anni, a parità di mesi disponibili in entrambi.
        :param vettore: elettrico, gas, gasolio, benzina.
        :param anno1: primo anno, es. 2025.
        :param anno2: secondo anno, es. 2026.
        """
        try:
            V = self._dati(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        A, B = self._mensili(V, vettore, anno1), self._mensili(V, vettore, anno2)
        comuni = {d["mese"] for d in A} & {d["mese"] for d in B}
        if not comuni:
            return "Non ci sono mesi in comune tra i due anni per questo vettore."
        f = lambda L: (sum(d["quantita"] or 0 for d in L if d["mese"] in comuni), sum(d["costo"] or 0 for d in L if d["mese"] in comuni))
        (qa, ca), (qb, cb) = f(A), f(B)
        um = A[0]["um"]
        var = lambda x, y: "n.d." if not x else f"{(y - x) / x * 100:+.1f} %".replace(".", ",")
        return (f"Confronto {vettore} sui {len(comuni)} mesi disponibili in entrambi gli anni ({', '.join(MESI[m - 1] for m in sorted(comuni))}): "
                f"{anno1}: {_num(qa)} {um}, {_eur(ca)}; {anno2}: {_num(qb)} {um}, {_eur(cb)}. Variazione consumo {var(qa, qb)}, costo {var(ca, cb)}.")

    def fotovoltaico(self, anno: str = "", per_mese: bool = False, __user__: dict = None) -> str:
        """
        Produzione dell'impianto fotovoltaico della sede, autoconsumo, immissione in rete e quota dei consumi coperta dal fotovoltaico.
        :param anno: es. 2025; vuoto = tutti gli anni.
        :param per_mese: True per il dettaglio mese per mese (produzione, autoconsumo, immissione, prelievo).
        """
        try:
            V = self._dati(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        F = [v["dati"] for v in V if v["tipo"] == "fv" and (not anno or str(v["dati"]["anno"]) == str(anno).strip())]
        if not F:
            return "Nessun dato del fotovoltaico per questi filtri."
        righe = []
        for a in sorted({d["anno"] for d in F}):
            L = [d for d in F if d["anno"] == a]
            p, ac, im, pr = (sum(d.get(k) or 0 for d in L) for k in ("produzione_kwh", "autoconsumo_kwh", "immissione_kwh", "prelievo_kwh"))
            tot = sum(d.get("consumo_totale_kwh") or 0 for d in L)
            righe.append(f"{a} ({len(L)} mesi): produzione {_num(p)} kWh, autoconsumo {_num(ac)} kWh, immissione {_num(im)} kWh, prelievo dalla rete {_num(pr)} kWh"
                         + (f", copertura media dei consumi {_num(ac / tot * 100, 1)} %" if tot else "") + f", {L[0].get('kwp', 'n.d.')} kWp")
            if per_mese:
                for d in sorted(L, key=lambda d: d["mese"]):
                    righe.append(f"   {MESI[d['mese'] - 1]}: produzione {_num(d.get('produzione_kwh') or 0)} kWh, autoconsumo {_num(d.get('autoconsumo_kwh') or 0)} kWh, "
                                 f"immissione {_num(d.get('immissione_kwh') or 0)} kWh, prelievo dalla rete {_num(d.get('prelievo_kwh') or 0)} kWh")
        return "\n".join(righe)

    def acqua(self, anno: str = "", __user__: dict = None) -> str:
        """
        Consumi e costi dell'acqua (fatture dell'Acquedotto del Fiora).
        :param anno: anno di emissione della fattura; vuoto = tutti.
        """
        try:
            V = self._dati(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        A = [v["dati"] for v in V if v["tipo"] == "acqua" and (not anno or str(v["dati"]["emessa"])[:4] == str(anno).strip())]
        if not A:
            return "Nessuna fattura dell'acqua per questi filtri."
        righe = []
        for a in sorted({d["emessa"][:4] for d in A}):
            L = [d for d in A if d["emessa"][:4] == a]
            righe.append(f"{a}: {len(L)} fatture, {_num(sum(d.get('mc_fatturato') or 0 for d in L))} mc fatturati, imponibile {_eur(sum(d.get('imponibile') or 0 for d in L))}, totale {_eur(sum(d.get('totale') or 0 for d in L))}")
        return "\n".join(righe)

    def carburante_per_mezzo(self, targa: str = "", mese: str = "", __user__: dict = None) -> str:
        """
        Rifornimenti con carta carburante per targa: litri, importo e numero di rifornimenti.
        :param targa: targa o parte di essa; vuoto = tutti i mezzi, in ordine di spesa.
        :param mese: mese nel formato AAAA-MM, es. 2026-11; vuoto = tutti i mesi caricati.
        """
        try:
            V = self._dati(__user__)
        except (PermissionError, RuntimeError) as e:
            return self._err(e)
        per = {}
        for v in V:
            if v["tipo"] != "carbtx":
                continue
            for x in v["dati"].get("tx") or []:
                if mese and not x["d"].startswith(mese.strip()):
                    continue
                if targa and _n(targa).replace(" ", "") not in _n(x["t"]).replace(" ", ""):
                    continue
                m = per.setdefault(x["t"], dict(l=0.0, v=0.0, n=0, c=set()))
                m["l"] += x.get("l") or 0; m["v"] += x.get("v") or 0; m["n"] += 1; m["c"].add(x.get("c") or "")
        if not per:
            return "Nessun rifornimento per questi filtri."
        righe = [f"{t}: {_num(m['l'], 1)} litri ({', '.join(sorted(c for c in m['c'] if c))}), {_eur(m['v'])} (IVA inclusa), {m['n']} rifornimenti" for t, m in sorted(per.items(), key=lambda kv: -kv[1]["v"])[:30]]
        return f"{len(per)} mezzi" + (f" nel mese {mese}" if mese else "") + ". Importi dei rifornimenti con carta.\n" + "\n".join(righe)
