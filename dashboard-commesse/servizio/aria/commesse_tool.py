"""
title: SICIET Commesse
author: SICIET
description: Interroga i dati delle commesse (ricavi, costi, margini, ordini, fatture) letti da Mago4. Sola lettura.
requirements:
version: 0.6.1
"""
import json
import re
import unicodedata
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


def _n(s):
    """Minuscolo, senza accenti né apostrofi: «Dessì», «DESSI'» e «dessi» coincidono."""
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().replace("'", "").strip()


def _anni(testo):
    """'' -> None; '2025' -> {2025}; '2025-2026' -> {2025, 2026}; '2024,2026' -> {2024, 2026}."""
    testo = str(testo or "").strip()
    if not testo:
        return None
    anni = set()
    for parte in re.split(r"[,;\s]+", testo):
        m = re.fullmatch(r"(\d{4})(?:\s*-\s*(\d{4}))?", parte)
        if not m:
            raise ValueError(f"Anno non valido: «{parte}». Usa ad esempio 2025, 2025-2026 o 2024,2026.")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        anni.update(range(min(a, b), max(a, b) + 1))
    return anni


class Tools:
    class Valves(BaseModel):
        cartella_dati: str = Field(default="/Users/siciet_ai/SicietHub/dashboard-commesse/dist/ia",
                                   description="Cartella con commesse.json e dizionario.md creati da sql_aggiorna.py")
        file_permessi: str = Field(default="/Users/siciet_ai/SicietHub/hub-interno/dati-locali/aria-utenti.json",
                                   description="Chi vede cosa, scritto dal HUB. Vuoto = nessun filtro (solo per le prove).")

    def __init__(self):
        self.valves = self.Valves()

    # ------------------------------------------------------------------ interni
    def _carica(self, utente=None):
        f = Path(self.valves.cartella_dati) / "commesse.json"
        if not f.exists():
            raise FileNotFoundError("Dati non trovati: l'aggiornamento da Mago non è ancora stato eseguito.")
        d = json.loads(f.read_text(encoding="utf-8"))
        percorso = getattr(self.valves, "file_permessi", "")
        if not percorso:
            return d
        try:
            diritto = json.loads(Path(percorso).read_text(encoding="utf-8"))[str(utente["email"]).lower()]
        except Exception:
            raise PermissionError("Non sei abilitato ai dati delle commesse: entra in ARIA dall'Area riservata di SICIET HUB.") from None
        if diritto.get("tutto") is True:
            return d
        mio = sorted(_n(diritto.get("capo")).split())
        d["commesse"] = [c for c in d["commesse"] if mio and any(sorted(_n(x).split()) == mio for x in (c.get("capi") or [c["capo"]]))]
        d.pop("fatturato_tipologie", None)                       # è di tutta l'azienda
        d["solo_capo"] = diritto.get("capo")
        return d

    def _filtra(self, d, testo="", capo="", cliente="", stato="", anno_apertura="", anno_chiusura="", tipologia=""):
        """Restituisce (commesse, note): le note dicono quali filtri sono stati applicati e cosa è stato escluso."""
        aa, ac = _anni(anno_apertura), _anni(anno_chiusura)
        out, senza_ap, senza_ch = [], 0, 0
        for c in d["commesse"]:
            if testo and _n(testo) not in _n(f"{c['codice']} {c['descrizione']} {c['cliente']}"):
                continue
            if capo and _n(capo) not in _n(c["capo"]):
                continue
            if cliente and _n(cliente) not in _n(c["cliente"]):
                continue
            if stato and c["stato"].lower() != stato.lower():
                continue
            if tipologia and _n(tipologia) not in _n(f"{c.get('tipologia', '')} {c.get('tipologia_descr', '')}"):
                continue
            if aa is not None:
                if not c.get("apertura"):
                    senza_ap += 1; continue
                if int(c["apertura"][:4]) not in aa:
                    continue
            if ac is not None:
                if c["stato"] != "Chiusa":
                    continue
                if not c.get("chiusura"):
                    senza_ch += 1; continue
                if int(c["chiusura"][:4]) not in ac:
                    continue
            out.append(c)
        filtri = [f"{k} {v}" for k, v in (("testo", testo), ("capo", capo), ("cliente", cliente), ("stato", stato),
                                          ("anno di apertura", anno_apertura), ("anno di chiusura", anno_chiusura), ("tipologia", tipologia)) if v]
        note = "Filtri applicati: " + (", ".join(filtri) if filtri else "nessuno") + "."
        if capo:
            capi = {}
            for c in d["commesse"]:
                if _n(capo) in _n(c["capo"]):
                    capi.setdefault(c["capo"], [0, 0])[0 if c["stato"] == "Aperta" else 1] += 1
            if len(capi) > 1:
                elenco = "; ".join(f"{k} ({v[0]} aperte, {v[1]} chiuse)" for k, v in sorted(capi.items()))
                note += (f" ATTENZIONE: il filtro capo «{capo}» corrisponde a {len(capi)} capi commessa diversi: {elenco}. "
                         "I risultati li comprendono tutti: se l'utente ne intendeva uno solo, richiama lo strumento con il nome completo.")
        if capo and d.get("solo_capo") and not any(_n(capo) in _n(c["capo"]) for c in d["commesse"]):
            note = f"NON ABILITATO: l'utente può vedere solo le proprie commesse, non quelle di «{capo}». Rispondi: «Puoi vedere solo le tue commesse»."
        if senza_ap:
            note += f" Escluse {senza_ap} commesse senza data di apertura."
        if senza_ch:
            note += f" Escluse {senza_ch} commesse chiuse senza data di chiusura in Mago (non è possibile sapere in che anno sono state chiuse)."
        return out, note

    def _riga(self, c):
        mp = _pct(c["mlc_pct"])
        return (f"{c['codice']} · {c['descrizione'][:60]} · {c['cliente']} · capo {c['capo']} · {c['stato']} · tipologia {c.get('tipologia_descr') or c.get('tipologia') or 'n.d.'} · "
                f"aperta {_data(c.get('apertura'))} · chiusa {_data(c.get('chiusura'))} · "
                f"ricavi {_eur(c['ricavi'])} · costi {_eur(c['costi'])} · MLC {_eur(c['mlc'])} (margine {mp}, ricarico {_pct(c.get('ricarico_pct'))})")

    def _testata(self, d):
        f = d.get("freschezza") or {}
        solo = (f" [L'utente è il capo commessa {d['solo_capo']} e può vedere SOLO le proprie commesse: i totali riguardano solo quelle; "
                "se chiede di altre commesse, di altri capi o di tutta l'azienda, rispondi che non è abilitato.]") if d.get("solo_capo") else ""
        return f"[Dati aggiornati al {_data(d['estratto_il'][:10])}; ricalcolo analisi economica di Mago: {_data((f.get('ricalcolo_il') or '')[:10])}]{solo}"

    def _elenco(self, righe, totale, limite, cosa):
        limite = max(1, int(limite or 1))
        if totale > limite:
            intro = (f"TOTALE {totale} {cosa}; ELENCO TRONCATO: mostrate le prime {limite}. "
                     f"Dillo all'utente; per vederle tutte richiama lo strumento con limite={totale}.\n")
        else:
            intro = f"TOTALE {totale} {cosa} (elenco completo):\n"
        return intro + "\n".join(righe[:limite])

    def _incassi_tot(self, L):
        if not any("incassato" in x for x in L):
            return ""
        i, r, s = (sum(x.get(k) or 0 for x in L) for k in ("incassato", "da_incassare", "scaduto"))
        return f"Incassi: incassato {_eur(i)}, da incassare {_eur(r)}, di cui scaduto {_eur(s)} (imponibile)."

    def _err(self, e):
        return f"Richiesta non eseguibile: {e} Non rispondere con dati diversi da quelli richiesti."

    # ------------------------------------------------------------------ strumenti per il modello
    def dizionario(self) -> str:
        """Spiega come sono calcolati ricavi, costi, MLC, residuo e il perimetro delle commesse. Usalo quando serve chiarire un numero."""
        return (Path(self.valves.cartella_dati) / "dizionario.md").read_text(encoding="utf-8")

    def stato_dati(self, __user__: dict = None) -> str:
        """Dice quanto sono aggiornati i dati delle commesse e se l'analisi economica di Mago è stata ricalcolata di recente."""
        d = self._carica(__user__); f = d.get("freschezza") or {}
        return (f"Estrazione da Mago: {d['estratto_il'].replace('T', ' ')}. Ultimo ricalcolo dell'analisi economica: {(f.get('ricalcolo_il') or 'n.d.').replace('T', ' ')} "
                f"({f.get('ritardo_ore', 'n.d.')} ore prima dell'estrazione; stato: {f.get('stato', 'n.d.')}). "
                f"Documenti registrati dopo il ricalcolo: {', '.join(f.get('documenti_dopo_ricalcolo') or []) or 'nessuno'}.")

    def riepilogo_azienda(self, stato: str = "", capo: str = "", anno_apertura: str = "", anno_chiusura: str = "", tipologia: str = "", __user__: dict = None) -> str:
        """
        Totali di ricavi, costi e margine (MLC) di un insieme di commesse.
        :param stato: 'Aperta' o 'Chiusa'; vuoto = tutte.
        :param capo: capo commessa (basta il cognome); vuoto = tutti.
        :param anno_apertura: anno di apertura, es. '2026', '2025-2026' o '2024,2026'; vuoto = qualsiasi.
        :param anno_chiusura: anno di chiusura (solo commesse chiuse), es. '2025' o '2025-2026'; vuoto = qualsiasi.
        :param tipologia: tipologia di commessa (codice come INSTALEL, FOTOV. o parte della descrizione, es. fotovoltaico); vuoto = tutte.
        """
        d = self._carica(__user__)
        try:
            L, note = self._filtra(d, capo=capo, stato=stato, anno_apertura=anno_apertura, anno_chiusura=anno_chiusura, tipologia=tipologia)
        except ValueError as e:
            return self._err(e)
        r, c = sum(x["ricavi"] for x in L), sum(x["costi"] for x in L)
        return (f"{self._testata(d)} {note}\nTOTALE {len(L)} commesse: ricavi {_eur(r)}, costi {_eur(c)}, MLC {_eur(r - c)}"
                + (f" ({_pct((r - c) / r * 100)}, calcolato sui totali)" if r else "") + ". "
                + self._incassi_tot(L))

    def riepilogo_per_capo(self, stato: str = "", anno_apertura: str = "", anno_chiusura: str = "", __user__: dict = None) -> str:
        """
        Ricavi, costi e margine (MLC) per ogni capo commessa.
        :param stato: 'Aperta' o 'Chiusa'; vuoto = tutte.
        :param anno_apertura: anno di apertura, es. '2026' o '2025-2026'; vuoto = qualsiasi.
        :param anno_chiusura: anno di chiusura (solo commesse chiuse), es. '2025'; vuoto = qualsiasi.
        """
        d = self._carica(__user__)
        try:
            L, note = self._filtra(d, stato=stato, anno_apertura=anno_apertura, anno_chiusura=anno_chiusura)
        except ValueError as e:
            return self._err(e)
        per = {}
        for x in L:
            p = per.setdefault(x["capo"], [0, 0.0, 0.0, []]); p[0] += 1; p[1] += x["ricavi"]; p[2] += x["costi"]; p[3].append(x)
        righe = [f"{k}: {v[0]} commesse, ricavi {_eur(v[1])}, costi {_eur(v[2])}, MLC {_eur(v[1] - v[2])}" + (f" ({_pct((v[1] - v[2]) / v[1] * 100)})" if v[1] else "")
                 + " · " + self._incassi_tot(v[3])
                 for k, v in sorted(per.items(), key=lambda kv: -kv[1][1])]
        return f"{self._testata(d)} {note}\nTOTALE {len(L)} commesse, {len(per)} capi commessa (elenco completo):\n" + "\n".join(righe)

    def cerca_commesse(self, testo: str = "", capo: str = "", cliente: str = "", stato: str = "",
                       anno_apertura: str = "", anno_chiusura: str = "", tipologia: str = "", limite: int = 30, __user__: dict = None) -> str:
        """
        Elenca le singole commesse che rispettano i filtri, ordinate per ricavi decrescenti.
        :param testo: parte del codice, della descrizione o del cliente.
        :param capo: capo commessa (basta il cognome).
        :param cliente: parte del nome del cliente.
        :param stato: 'Aperta' o 'Chiusa'.
        :param anno_apertura: anno di apertura, es. '2026' o '2025-2026'.
        :param anno_chiusura: anno di chiusura (solo commesse chiuse), es. '2025'.
        :param tipologia: tipologia di commessa (codice o parte della descrizione).
        :param limite: numero massimo di commesse da elencare (il totale è sempre indicato).
        """
        d = self._carica(__user__)
        try:
            L, note = self._filtra(d, testo, capo, cliente, stato, anno_apertura, anno_chiusura, tipologia)
        except ValueError as e:
            return self._err(e)
        L.sort(key=lambda x: -x["ricavi"])
        return f"{self._testata(d)} {note}\n" + self._elenco([self._riga(x) for x in L], len(L), limite, "commesse trovate")

    def commesse_in_perdita(self, capo: str = "", stato: str = "", anno_apertura: str = "", anno_chiusura: str = "",
                            limite: int = 50, __user__: dict = None) -> str:
        """
        Commesse in perdita (ricavi maggiori di zero e MLC negativo), dalla perdita maggiore.
        :param capo: capo commessa (basta il cognome); vuoto = tutti.
        :param stato: 'Aperta' o 'Chiusa'; vuoto = tutte.
        :param anno_apertura: anno di apertura, es. '2026' o '2025-2026'.
        :param anno_chiusura: anno di chiusura (solo commesse chiuse), es. '2025'.
        :param limite: numero massimo di commesse da elencare (il totale è sempre indicato).
        """
        d = self._carica(__user__)
        try:
            L, note = self._filtra(d, capo=capo, stato=stato, anno_apertura=anno_apertura, anno_chiusura=anno_chiusura)
        except ValueError as e:
            return self._err(e)
        P = sorted([x for x in L if x["ricavi"] > 0 and x["mlc"] < 0], key=lambda x: x["mlc"])
        tot = sum(x["mlc"] for x in P)
        return (f"{self._testata(d)} {note} Perdita complessiva: {_eur(tot)}.\n"
                + self._elenco([self._riga(x) for x in P], len(P), limite, "commesse in perdita"))

    def fatture_da_incassare(self, capo: str = "", cliente: str = "", codice: str = "", solo_scadute: bool = False,
                             limite: int = 30, __user__: dict = None) -> str:
        """
        Fatture non ancora incassate (in tutto o in parte), con scadenza e giorni di ritardo; dalla più scaduta.
        :param capo: capo commessa (basta il cognome); vuoto = tutti.
        :param cliente: parte del nome del cliente; vuoto = tutti.
        :param codice: codice della commessa, es. S2040; vuoto = tutte.
        :param solo_scadute: True per le sole fatture con rate già scadute e non incassate.
        :param limite: numero massimo di fatture da elencare (il totale è sempre indicato).
        """
        d = self._carica(__user__)
        L, note = self._filtra(d, testo=codice, capo=capo, cliente=cliente)
        F = []
        for c in L:
            for f in c.get("fatture_incassi") or []:
                if f["residuo"] > 0.005 and (not solo_scadute or f["scaduto"] > 0.005):
                    F.append((c, f))
        F.sort(key=lambda t: (-t[1]["scaduto"], -t[1]["giorni_ritardo"], -t[1]["residuo"]))
        righe = [f"{c['codice']} · {c['cliente']} · capo {c['capo']} · {f['tipo']} {f['nr']} del {_data(f['data'])} · imponibile {_eur(f['imponibile'])} · "
                 f"da incassare {_eur(f['residuo'])}" + (f" · SCADUTO {_eur(f['scaduto'])} da {f['giorni_ritardo']} giorni" if f["scaduto"] > 0.005 else "")
                 + f" · scadenza {_data(f['scadenza'])}" for c, f in F]
        tot_r, tot_s = sum(f["residuo"] for _, f in F), sum(f["scaduto"] for _, f in F)
        return (f"{self._testata(d)} {note}{' Solo scadute.' if solo_scadute else ''} Da incassare {_eur(tot_r)}, di cui scaduto {_eur(tot_s)} "
                "(imponibile, quota della commessa).\n" + self._elenco(righe, len(righe), limite, "fatture da incassare"))

    def fatturato_per_tipologia(self, anno: str = "", tipologia: str = "", periodo: str = "anno", includi_economia: bool = True,
                                includi_altre: bool = True, __user__: dict = None) -> str:
        """
        Fatturato (fatture + acconti − note di credito) per tipologia di commessa e per periodo di FATTURAZIONE, per l'analisi
        dell'amministrazione. Comprende anche le commesse in economia e quelle fuori perimetro (ex capi commessa), escluse le interne.
        :param anno: anno o anni di fatturazione, es. '2025', '2024-2026'; vuoto = tutti.
        :param tipologia: una sola tipologia (codice o parte della descrizione); vuoto = tutte.
        :param periodo: 'anno', 'trimestre' o 'mese'.
        :param includi_economia: True per includere le commesse in economia (SM, SL, SF, SC).
        :param includi_altre: True per includere le commesse fuori dal perimetro della dashboard (capi non più in azienda, sospese).
        """
        d = self._carica(__user__); ft = d.get("fatturato_tipologie")
        if not ft: return "Dati sul fatturato per tipologia non disponibili."
        try:
            anni = _anni(anno)
        except ValueError as e:
            return self._err(e)
        nomi = ft.get("nomi") or {}
        per = periodo.strip().lower() if periodo.strip().lower() in ("anno", "trimestre", "mese") else "anno"
        chiave = (lambda k: k) if per == "mese" else (lambda k: f"{k[:4]} T{(int(k[5:7]) - 1) // 3 + 1}") if per == "trimestre" else (lambda k: k[:4])
        tab, tot_t = {}, {}
        for k, dd in ft["mesi"].items():
            if anni is not None and int(k[:4]) not in anni:
                continue
            for t, v in dd.items():
                nome = nomi.get(t, t)
                if tipologia and _n(tipologia) not in _n(f"{t} {nome}"):
                    continue
                x = v[0] + (v[1] if includi_economia else 0) + (v[2] if includi_altre else 0)
                tab.setdefault(chiave(k), {}).setdefault(nome, 0.0); tab[chiave(k)][nome] += x
                tot_t[nome] = tot_t.get(nome, 0.0) + x
        if not tab: return f"{self._testata(d)} Nessun fatturato con i filtri richiesti."
        totale = sum(tot_t.values())
        righe = [f"  - {n}: {_eur(v)} ({_pct(v / totale * 100) if totale else 'n.d.'})" for n, v in sorted(tot_t.items(), key=lambda kv: -kv[1])]
        dett = [f"  - {p}: " + " · ".join(f"{n} {_eur(v)}" for n, v in sorted(tab[p].items(), key=lambda kv: -kv[1]) if abs(v) >= 0.5) + f" · TOTALE {_eur(sum(tab[p].values()))}"
                for p in sorted(tab)]
        incl = ", ".join(x for x, f in (("commesse in economia", includi_economia), ("commesse fuori perimetro", includi_altre)) if f) or "solo commesse nel perimetro"
        return (f"{self._testata(d)} Fatturato per tipologia per periodo di fatturazione (imponibile; comprende: {incl}; escluse le commesse interne)."
                f"{(' Anni: ' + anno + '.') if anno else ''}{(' Tipologia: ' + tipologia + '.') if tipologia else ''}\n"
                f"TOTALE {_eur(totale)}. Per tipologia:\n" + "\n".join(righe) + f"\nPer {per}:\n" + "\n".join(dett))

    def riepilogo_per_tipologia(self, stato: str = "", capo: str = "", anno_apertura: str = "", anno_chiusura: str = "", __user__: dict = None) -> str:
        """
        Ricavi, costi e margine (MLC) delle commesse del perimetro raggruppate per tipologia (valori dell'intera vita della commessa).
        Per il fatturato per anno di fatturazione usa fatturato_per_tipologia.
        :param stato: 'Aperta' o 'Chiusa'; vuoto = tutte.
        :param capo: capo commessa (basta il cognome); vuoto = tutti.
        :param anno_apertura: anno di apertura, es. '2026'.
        :param anno_chiusura: anno di chiusura (solo commesse chiuse), es. '2025'.
        """
        d = self._carica(__user__)
        try:
            L, note = self._filtra(d, capo=capo, stato=stato, anno_apertura=anno_apertura, anno_chiusura=anno_chiusura)
        except ValueError as e:
            return self._err(e)
        per = {}
        for x in L:
            k = x.get("tipologia_descr") or x.get("tipologia") or "(senza tipologia)"
            p = per.setdefault(k, [0, 0.0, 0.0]); p[0] += 1; p[1] += x["ricavi"]; p[2] += x["costi"]
        righe = [f"{k}: {v[0]} commesse, ricavi {_eur(v[1])}, costi {_eur(v[2])}, MLC {_eur(v[1] - v[2])}" + (f" ({_pct((v[1] - v[2]) / v[1] * 100)})" if v[1] else "")
                 for k, v in sorted(per.items(), key=lambda kv: -kv[1][1])]
        return f"{self._testata(d)} {note}\nTOTALE {len(L)} commesse, {len(per)} tipologie (elenco completo):\n" + "\n".join(righe)

    def cash_flow(self, codice: str, periodo: str = "anno", __user__: dict = None) -> str:
        """
        Cash flow di una commessa: incassi da clienti, pagamenti a fornitori, personale (rapportini), saldo di cassa progressivo
        e flussi previsti (rate non ancora incassate o pagate).
        :param codice: codice della commessa, es. S2040.
        :param periodo: raggruppamento: 'mese', 'trimestre' o 'anno'.
        """
        d = self._carica(__user__); c = next((x for x in d["commesse"] if x["codice"].lower() == codice.strip().lower()), None)
        if not c: return f"Commessa {codice} non trovata tra quelle monitorate."
        cf = c.get("cash_flow")
        if not cf: return f"{self._testata(d)} Nessun movimento di cassa registrato per la commessa {c['codice']}."
        per = periodo.strip().lower() if periodo.strip().lower() in ("mese", "trimestre", "anno") else "anno"
        chiave = (lambda k: k) if per == "mese" else (lambda k: f"{k[:4]} T{(int(k[5:7]) - 1) // 3 + 1}") if per == "trimestre" else (lambda k: k[:4])
        G = {}
        for k, v in cf["mesi"].items():
            a = G.setdefault(chiave(k), [0.0] * 5)
            for i in range(5): a[i] += v[i]
        prog, progp, righe = 0.0, 0.0, []
        for k in sorted(G):
            inc, forn, pers, ip, pp = G[k]; sm = inc - forn - pers; prog += sm; progp += sm + ip - pp
            righe.append(f"  - {k}: incassi {_eur(inc)} · fornitori {_eur(forn)} · personale {_eur(pers)} · saldo periodo {_eur(sm)} · progressivo {_eur(prog)}"
                         + (f" · previsti: incassi {_eur(ip)}, pagamenti {_eur(pp)}, progressivo previsto {_eur(progp)}" if (ip or pp) else ""))
        return (f"{self._testata(d)}\nCash flow {c['codice']} · {c['descrizione']} (importi IVA compresa; personale al costo dei rapportini)\n"
                f"Incassi {_eur(cf['incassi'])} · pagamenti a fornitori {_eur(cf['pagamenti_fornitori'])} · personale {_eur(cf['personale'])} · "
                f"saldo di cassa {_eur(cf['saldo'])}\nPrevisti: da incassare {_eur(cf['incassi_previsti'])} (scaduto {_eur(cf['scaduto_clienti'])}) · "
                f"da pagare {_eur(cf['pagamenti_previsti'])} (scaduto {_eur(cf['scaduto_fornitori'])}) · saldo finale previsto {_eur(cf['saldo_previsto'])}\n"
                f"Per {per}:\n" + "\n".join(righe))

    def commesse_critiche(self, capo: str = "", limite: int = 30, __user__: dict = None) -> str:
        """
        Commesse da attenzionare per qualsiasi motivo: in perdita, sotto il margine minimo, aperte senza ordini o da chiudere.
        Per le sole commesse in perdita usa commesse_in_perdita.
        :param capo: capo commessa (basta il cognome); vuoto = tutti.
        :param limite: numero massimo di commesse da elencare (il totale è sempre indicato).
        """
        d = self._carica(__user__); S = d["soglie"]; L, note = self._filtra(d, capo=capo); out = []
        for x in L:
            motivi = []
            if x["ricavi"] > 0 and x["mlc"] < 0: motivi.append("in perdita")
            elif x["mlc_pct"] is not None and x["mlc_pct"] < S["margine_minimo_pct"] and x["ricavi"] > 0: motivi.append(f"margine sotto il minimo ({S['margine_minimo_pct']} %)")
            if "aperta_senza_ordini" in x["anomalie"]: motivi.append("aperta senza ordini")
            if x.get("da_chiudere"): motivi.append("da chiudere")
            if motivi: out.append((x, motivi))
        out.sort(key=lambda t: -t[0]["ricavi"])
        return (f"{self._testata(d)} {note}\n"
                + self._elenco([f"{self._riga(x)} → {', '.join(m)}" for x, m in out], len(out), limite, "commesse da attenzionare"))

    def dettaglio_commessa(self, codice: str, __user__: dict = None) -> str:
        """
        Tutti i dati di una commessa: importi, costi per tipologia, ordini, fatture emesse, segnalazioni.
        :param codice: codice della commessa, es. S1469.
        """
        d = self._carica(__user__); c = next((x for x in d["commesse"] if x["codice"].lower() == codice.strip().lower()), None)
        if not c: return f"Commessa {codice} non trovata tra quelle monitorate (potrebbe essere esclusa: economia, interna, sospesa o di un capo non più in azienda)."
        t = "\n".join(f"  - {k}: {_eur(v)}" for k, v in (c.get("costi_tipo") or {}).items()) or "  n.d."
        f = c.get("fatture_emesse") or []
        ff = "\n".join(f"  - {_data(r[0])} {r[1]} {r[2]}: {_eur(r[3])}" for r in f[-12:]) or "  nessuna"
        return (f"{self._testata(d)}\n{c['codice']} · {c['descrizione']}\nCliente {c['cliente']} · capo {c['capo']} · {c['stato']} · aperta il {_data(c['apertura'])} · chiusa il {_data(c['chiusura'])}"
                f" · tipologia {c.get('tipologia_descr') or c.get('tipologia') or 'n.d.'}\n"
                f"Ricavi {_eur(c['ricavi'])} · costi {_eur(c['costi'])} · MLC {_eur(c['mlc'])} (margine {_pct(c['mlc_pct'])} sui ricavi)\n"
                f"Ricarico {_pct(c.get('ricarico_pct'))} (come la Cronostoria: MLC diviso i costi) · ordini a fornitore aperti {_eur(c.get('ordini_fornitore_aperti'))}"
                f" · costi consuntivati e previsti {_eur(c.get('costi_previsti'))} · ricarico con ordini aperti {_pct(c.get('ricarico_previsto_pct'))}\n"
                f"Ordine cliente {_eur(c.get('ordine_totale_sql'))} · fatturato su ordini {_eur(c.get('fatt_ordini_sql'))} · residuo {_eur(c.get('residuo'))}"
                f"{' (da chiudere)' if c.get('da_chiudere') else ''}\n"
                + (f"Fatture di acconto: {'; '.join(f'{_data(a[0])} {a[1]} {_eur(a[3])}' for a in c['acconti'])} · "
                   f"acconti non ancora stornati in una fattura finale: {_eur(c.get('acconti_da_stornare'))}\n" if c.get("acconti") else "")
                + f"Ore lavorate: {c.get('ore_lavorate') or 0:.0f}\nCosti per tipologia:\n{t}\n"
                f"Fatture emesse ({len(f)}"
                + (", ultime 12" if len(f) > 12 else "") + f"):\n{ff}\n"
                + self._incassi_dettaglio(c)
                + f"Segnalazioni: {', '.join(c['anomalie']) or 'nessuna'}")

    def _incassi_dettaglio(self, c):
        fi = c.get("fatture_incassi")
        if fi is None:
            return ""
        testa = (f"Incassi (imponibile): incassato {_eur(c.get('incassato'))} · da incassare {_eur(c.get('da_incassare'))} · "
                 f"di cui scaduto {_eur(c.get('scaduto'))}" + (f" ({c.get('fatture_scadute')} fatture, ritardo massimo {c.get('ritardo_max')} giorni)" if c.get("scaduto") else "") + "\n")
        def stato(f):
            if f["saldata"]:
                return ("saldata" + (f" con ritardo massimo di {f['giorni_ritardo']} giorni" if f["giorni_ritardo"] else " puntualmente")
                        + f", ultimo incasso il {_data(f['data_incasso'])}")
            s = f"da incassare {_eur(f['residuo'])}"
            return s + (f", scaduto {_eur(f['scaduto'])} da {f['giorni_ritardo']} giorni" if f["scaduto"] > 0.005 else "")
        righe = "\n".join(f"  - {f['tipo']} {f['nr']} del {_data(f['data'])}: {_eur(f['imponibile'])} · scadenza {_data(f['scadenza'])} · {stato(f)}" for f in fi[-12:])
        return testa + (f"Scadenze e incassi per fattura ({len(fi)}" + (", ultime 12" if len(fi) > 12 else "") + f"):\n{righe}\n" if fi else "")
