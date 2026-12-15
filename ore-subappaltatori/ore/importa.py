"""Legge il file mensile delle ore di cantiere (foglio RIEP) compilato finora a mano: persone dei subappaltatori, ore per variante."""
import io
import re

import openpyxl

from . import db


def _jobs(testo):
    """'1104092-94-95' -> {1104092, 1104094, 1104095}; '1105599-600' -> {1105599, 1105600}."""
    parti = re.split(r"[-/\s]+", str(testo).strip())
    out, base = set(), ""
    for p in parti:
        if re.fullmatch(r"\d{7}", p):
            base = p; out.add(p)
        elif re.fullmatch(r"\d{1,6}", p) and base:
            out.add(base[:7 - len(p)] + p)
    return out


def _colonne(righe, varianti, commessa):
    ih = next((n for n, r in enumerate(righe) if str(r[4] or "").strip() == "JOB BH"), None)
    if ih is None:
        return None, None, []
    colonne, mancanti = {}, []
    for ci in range(5, 18):
        v = righe[ih][ci] if ci < len(righe[ih]) else None
        if ci == 5:
            colonne[ci] = commessa
            continue
        if v in (None, ""):
            continue
        job = next(iter(_jobs(v)), None)
        cod = next((k for k, d in varianti.items() if job in d["jobs"]), None)
        if cod:
            colonne[ci] = cod
        else:
            mancanti.append(str(v).replace("\n", " "))
    return ih, colonne, mancanti


def leggi_giorni(wb, varianti, commessa):
    """Un foglio per giorno («01»…«31»): ore di ogni persona per variante. -> {giorno: {(cognome, nome): {variante: ore}}}"""
    out = {}
    for ws in wb.worksheets:
        if not re.fullmatch(r"\d{1,2}", ws.title.strip()):
            continue
        righe = [list(r) for r in ws.iter_rows(values_only=True)]
        ih, colonne, _ = _colonne(righe, varianti, commessa)
        if ih is None:
            continue
        g = {}
        for r in righe[ih + 1:]:
            if isinstance(r[2], str) and isinstance(r[3], str) and r[2].strip():
                ore = {}
                for ci in colonne:
                    if ci < len(r) and isinstance(r[ci], (int, float)) and r[ci]:
                        ore[colonne[ci]] = ore.get(colonne[ci], 0) + float(r[ci])
                if ore:
                    g[(" ".join(r[2].split()).upper(), " ".join(r[3].split()).upper())] = ore
        out[int(ws.title.strip())] = g
    return out


def leggi(contenuto, commessa):
    wb = openpyxl.load_workbook(io.BytesIO(contenuto), data_only=True)
    ws = wb["RIEP"]
    righe = [list(r) for r in ws.iter_rows(values_only=True)]
    # variante <- lavoro del cliente (dalla tabella in fondo: «S1852 V27 (1104092-94-95)» accanto al nome del cliente)
    varianti, ordine = {}, []
    for r in righe:
        for i, x in enumerate(r):
            m = re.fullmatch(rf"{commessa}\s*V(\d+)\s*\(([^)]*)\)", str(x or "").strip())
            if m:
                cod = f"{commessa}V{int(m.group(1))}"
                if cod not in varianti:
                    varianti[cod] = dict(cliente=str(r[i - 1] or "").strip(), jobs=_jobs(m.group(2)))
                    ordine.append(cod)
    # intestazione: riga «JOB BH» con i codici dei lavori; la colonna senza codice è la commessa generica
    ih = next((n for n, r in enumerate(righe) if str(r[4] or "").strip() == "JOB BH"), None)
    if ih is None:
        raise ValueError("Non trovo la riga «JOB BH» nel foglio RIEP: il file non ha il formato atteso.")
    colonne, mancanti = {}, []
    for ci in range(5, 18):
        v = righe[ih][ci] if ci < len(righe[ih]) else None
        if ci == 5:
            colonne[ci] = commessa
            continue
        if v in (None, ""):
            continue
        job = next(iter(_jobs(v)), None)
        cod = next((k for k, d in varianti.items() if job in d["jobs"]), None)
        if cod:
            colonne[ci] = cod
        else:
            mancanti.append(str(v).replace("\n", " "))
    persone, buffer, gruppi = [], [], {}
    for r in righe[ih + 1:]:
        etichetta = str(r[19] or "").strip() if len(r) > 19 else ""
        if etichetta.upper().startswith("TOT ORE"):
            # il totale di un gruppo sta dopo le sue persone, ma i totali dei subappaltatori si leggono di seguito: si prendono le persone
            # dalla testa dell'elenco finché la somma delle loro ore uguaglia il totale della riga
            bersaglio = float(r[18]) if len(r) > 18 and isinstance(r[18], (int, float)) else None
            presi, somma = [], 0.0
            while buffer and (bersaglio is None or abs(somma - bersaglio) > 0.01):
                p = buffer.pop(0)
                presi.append(p)
                somma += sum(p["ore"].values())
            gruppi[etichetta.upper().replace("TOT ORE", "").strip()] = presi
            continue
        if isinstance(r[2], str) and isinstance(r[3], str) and r[2].strip():
            ore = {}
            for ci in colonne:                                      # più colonne dello stesso lavoro (es. due codici job) si sommano
                if ci < len(r) and isinstance(r[ci], (int, float)) and r[ci]:
                    ore[colonne[ci]] = ore.get(colonne[ci], 0) + float(r[ci])
            buffer.append(dict(cognome=" ".join(r[2].split()).upper(), nome=" ".join(r[3].split()).upper(), qualifica=str(r[4] or "").upper(), ore=ore))
    gruppi.pop("SICIET", None)                                      # i dipendenti SICIET non sono subappalto
    return dict(varianti={k: dict(cliente=v["cliente"], jobs=sorted(v["jobs"])) for k, v in varianti.items()}, ordine=ordine, gruppi=gruppi,
                colonne_non_riconosciute=mancanti, giorni=leggi_giorni(wb, varianti, commessa))


def importa(contenuto, commessa, mese, chi):
    db.verifica_commessa(commessa)
    d = leggi(contenuto, commessa)
    with db.BLOCCO, db.conn() as c:
        db._aperto(c, commessa, mese)
        c.execute("INSERT OR IGNORE INTO varianti VALUES (?,?,?,?,?)", (commessa, commessa, "generica", "", 0))   # ore sulla commessa senza variante
        for n, cod in enumerate(d["ordine"], 1):
            v = d["varianti"][cod]
            c.execute("INSERT OR REPLACE INTO varianti VALUES (?,?,?,?,?)", (commessa, cod, v["cliente"], ",".join(v["jobs"]), n))
        n_ore = n_pers = n_giorni = 0
        mm = re.fullmatch(r"(\d{4})-(\d{2})", mese)
        if d["giorni"]:
            c.execute("DELETE FROM ore_giorno WHERE commessa=? AND giorno LIKE ? AND persona_id IN (SELECT id FROM persone)", (commessa, mese + "-%"))
        avvisi = []
        for et, persone in d["gruppi"].items():
            f = c.execute("SELECT id FROM fornitori WHERE UPPER(etichetta) LIKE ? OR UPPER(nome) LIKE ?", (f"%{et}%", f"%{et}%")).fetchone()
            if not f:
                continue
            for p in persone:
                c.execute("INSERT OR IGNORE INTO persone (fornitore_id, cognome, nome, qualifica) VALUES (?,?,?,?)", (f["id"], p["cognome"], p["nome"], p["qualifica"]))
                pid = c.execute("SELECT id FROM persone WHERE fornitore_id=? AND cognome=? AND nome=?", (f["id"], p["cognome"], p["nome"])).fetchone()["id"]
                n_pers += 1
                c.execute("DELETE FROM ore WHERE commessa=? AND mese=? AND persona_id=?", (commessa, mese, pid))
                ore_p = dict(p["ore"])
                if d["giorni"]:                                     # con i fogli dei giorni il totale è la somma dei giorni
                    somma = {}
                    for g, per in d["giorni"].items():
                        for var, h in per.get((p["cognome"], p["nome"]), {}).items():
                            c.execute("INSERT OR REPLACE INTO ore_giorno VALUES (?,?,?,?,?)", (commessa, f"{mese}-{g:02d}", pid, var, h))
                            somma[var] = somma.get(var, 0) + h
                            n_giorni += 1
                    if {k: round(v, 2) for k, v in somma.items()} != {k: round(v, 2) for k, v in ore_p.items()}:
                        avvisi.append(f"{p['cognome']} {p['nome']}: giorni {round(sum(somma.values()), 2)} h, riepilogo {round(sum(ore_p.values()), 2)} h")
                    ore_p = somma
                for var, h in ore_p.items():
                    c.execute("INSERT INTO ore VALUES (?,?,?,?,?)", (commessa, mese, pid, var, round(h, 2)))
                    n_ore += 1
        db.log(c, chi, "importa", commessa, mese, f"file Excel: {n_pers} persone, {n_ore} voci di ore, {n_giorni} giornate, {len(d['varianti'])} varianti" + (f"; differenze giorni/riepilogo: {len(avvisi)}" if avvisi else ""))
    return dict(persone=n_pers, voci=n_ore, varianti=len(d["varianti"]), giornate=n_giorni, differenze=avvisi, non_riconosciute=d["colonne_non_riconosciute"])
