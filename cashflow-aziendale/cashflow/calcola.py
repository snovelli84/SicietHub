"""Calcolo del cash flow aziendale a partire dall'estrazione e dalle impostazioni (nessun accesso a Mago)."""
import copy
from datetime import date

CAT_CLIENTI, CAT_FORNITORI, CAT_ALTRI = "Clienti", "Fornitori", "Altri movimenti"
SCADUTO = "SCADUTO"          # colonna dello scaduto incluso, prima dei mesi


def _mese_piu(m, n):
    y, mm = int(m[:4]), int(m[5:7]) - 1 + n
    return f"{y + mm // 12:04d}-{mm % 12 + 1:02d}"


def impostazioni_effettive(pred, salvate, estr):
    """Valori predefiniti + impostazioni salvate; una voce per ogni banca aziendale (la cassa non è gestita)."""
    imp = copy.deepcopy(pred["impostazioni"])
    for k, v in (salvate or {}).items():
        if k in imp:
            imp[k] = v
    banche = imp.get("banche") or {}
    elenco = [(b["banca"], b["descrizione"], b["conto_anagrafica"], b["disattivata"]) for b in estr.get("banche", [])]
    validi = {b[0] for b in elenco}
    banche = {k: v for k, v in banche.items() if k in validi}      # la cassa non fa parte del cash flow (solo banche)
    predef = pred.get("conti_banche_predefiniti", {})
    for cod, descr, conto, dis in elenco:
        b = banche.setdefault(cod, {})
        b.setdefault("descrizione", descr)
        if "conti" not in b:
            b["conti"] = predef.get(cod) or ([conto] if conto.startswith(tuple(pred.get("prefissi_conti_liquidita", []))) else [])
        b.setdefault("modo", "proposta")                    # proposta (dai mastrini) | confermato (importo e data) | escluso
        b.setdefault("importo", None)
        b.setdefault("data", None)
        b.setdefault("fido", 0)
        b["descrizione"] = descr or b["descrizione"]
    imp["banche"] = banche
    if not imp.get("categorie_manuali"):
        imp["categorie_manuali"] = pred.get("categorie_manuali", [])
    return imp


def proposta_banca(conti_sel, conti):
    per = {c["conto"]: c for c in conti}
    sel = [per[a] for a in conti_sel if a in per]
    if not sel:
        return dict(importo=None, data=None, dettaglio=[])
    return dict(importo=round(sum(c["saldo"] for c in sel), 2),
                data=max((c["ultima_registrazione"] for c in sel if c["ultima_registrazione"]), default=None),
                dettaglio=[dict(conto=c["conto"], descrizione=c["descrizione"], saldo=c["saldo"],
                                ultima_registrazione=c["ultima_registrazione"]) for c in sel])


def categoria(m, regole):
    if m["tipo"] == "cliente":
        return CAT_CLIENTI
    if m["tipo"] == "fornitore":
        return CAT_FORNITORI
    t = (m.get("categoria_mago") or "").upper()
    for chiave, nome in regole:
        if chiave.upper() in t:
            return nome
    return m.get("categoria_mago") or CAT_ALTRI


def calcola(estr, pred, imp, oggi=None, filtri=None):
    oggi = oggi or date.today()
    filtri = filtri or {}
    o_s = oggi.isoformat()
    n = int(filtri.get("orizzonte") or imp.get("orizzonte_mesi") or 24)
    n = max(1, min(n, 60))
    scaduto_modo = filtri.get("scaduto") or imp.get("scaduto") or "mese_corrente"
    # movimenti manuali scaduti e non segnati «saldata» in Mago: di solito già pagati (e quindi già nel saldo banca)
    scaduto_man = filtri.get("scaduto_manuali") or imp.get("scaduto_manuali") or "escluso"
    bassa = imp.get("includi_solvibilita_bassa", True) if filtri.get("solvibilita_bassa") is None else bool(filtri["solvibilita_bassa"])
    f_banca = filtri.get("banca") or ""
    mese0 = o_s[:7]
    mesi = [_mese_piu(mese0, i) for i in range(n)]
    ultimo = mesi[-1]

    # banche: saldo di partenza
    banche, saldo0, saldi_b = [], 0.0, {}
    for cod, b in sorted(imp["banche"].items()):
        p = proposta_banca(b.get("conti") or [], estr.get("conti", []))
        modo = b.get("modo", "proposta")
        if modo == "confermato" and b.get("importo") is not None:
            val, data, fonte = float(b["importo"]), b.get("data"), "confermato"
        elif modo == "escluso":
            val, data, fonte = 0.0, None, "escluso"
        else:
            val, data, fonte = (p["importo"] or 0.0), p["data"], "proposta dai mastrini"
        diff = round(p["importo"] - val, 2) if (p["importo"] is not None and fonte == "confermato") else None
        vecchio = bool(data and (oggi - date.fromisoformat(data)).days > 7) if fonte != "escluso" else False
        incl = fonte != "escluso" and (not f_banca or f_banca == cod)
        if incl:
            saldo0 += val
            saldi_b[cod] = val
        banche.append(dict(banca=cod, descrizione=b.get("descrizione", cod), conti=b.get("conti") or [], modo=modo, fonte=fonte,
                           saldo=round(val, 2), data=data, proposta=p, differenza_da_proposta=diff, fido=float(b.get("fido") or 0),
                           dati_vecchi=vecchio, inclusa=incl))

    regole = imp.get("categorie_manuali") or []
    agg = {m: {} for m in mesi + [SCADUTO]}
    agg_b = {}
    elenco = []
    tot = dict(scaduto_clienti=[0.0, 0], scaduto_fornitori=[0.0, 0], scaduto_manuali=[0.0, 0],
               oltre_orizzonte=[0.0, 0], parcheggiati=[0.0, 0], esclusi_solvibilita=[0.0, 0], saldi_banca_mago_ignorati=[0.0, 0])
    for m in estr.get("movimenti", []):
        if m.get("saldo_banca") and imp.get("ignora_saldo_banca_mago", True):
            tot["saldi_banca_mago_ignorati"][0] += m["importo"]; tot["saldi_banca_mago_ignorati"][1] += 1
            continue
        if f_banca and (m.get("banca") or "") != f_banca:
            continue
        if not bassa and m.get("solvibilita") == "Basso":
            tot["esclusi_solvibilita"][0] += m["importo"]; tot["esclusi_solvibilita"][1] += 1
            continue
        cat = categoria(m, regole)
        d = m.get("data") or ""
        scaduto = (not d) or d < o_s
        if scaduto:
            chiave = {"cliente": "scaduto_clienti", "fornitore": "scaduto_fornitori"}.get(m["tipo"], "scaduto_manuali")
            tot[chiave][0] += m["importo"]; tot[chiave][1] += 1
            modo = scaduto_man if m["fonte"] == "manuale" else scaduto_modo
            if modo != "mese_corrente":
                elenco.append(dict(m, categoria=cat, mese=None, scaduto=True,
                                   stato="manuale scaduto non saldato: escluso (segnarlo come saldato in Mago se già pagato)"
                                   if m["fonte"] == "manuale" else "scaduto, escluso"))
                continue
            mese = SCADUTO
        else:
            mese = d[:7]
        if mese != SCADUTO and mese > ultimo:
            k = "parcheggiati" if d[:4] >= "2049" else "oltre_orizzonte"
            tot[k][0] += m["importo"]; tot[k][1] += 1
            elenco.append(dict(m, categoria=cat, mese=None, scaduto=False, stato="parcheggiato (data forzata)" if k == "parcheggiati" else "oltre l'orizzonte"))
            continue
        lato = "entrate" if m["importo"] >= 0 else "uscite"
        # le note di credito restano nella categoria (con segno) del lato del partner: cliente -> entrate, fornitore -> uscite
        if m["tipo"] == "cliente":
            lato = "entrate"
        elif m["tipo"] == "fornitore":
            lato = "uscite"
        a = agg[mese].setdefault(lato, {})
        a[cat] = a.get(cat, 0.0) + m["importo"]
        bk = m.get("banca") or "(non assegnata)"
        agg_b.setdefault(bk, {}).setdefault(mese, 0.0)
        agg_b[bk][mese] += m["importo"]
        elenco.append(dict(m, categoria=cat, mese=mese, scaduto=scaduto, stato="scaduto (colonna Scaduto)" if scaduto else "previsto"))

    def riga(mese):
        e = {k: round(v, 2) for k, v in agg[mese].get("entrate", {}).items()}
        u = {k: round(v, 2) for k, v in agg[mese].get("uscite", {}).items()}
        te, tu = sum(e.values()), sum(u.values())
        return dict(mese=mese, entrate=e, uscite=u, tot_entrate=round(te, 2), tot_uscite=round(tu, 2), saldo=round(te + tu, 2))

    scad = riga(SCADUTO)                                     # lo scaduto incluso entra nel saldo prima del primo mese
    scad["progressivo"] = round(saldo0 + scad["saldo"], 2)
    righe, prog = [], saldo0 + scad["saldo"]
    minimo = (prog, SCADUTO) if (scad["tot_entrate"] or scad["tot_uscite"]) else None
    for mese in mesi:
        e = {k: round(v, 2) for k, v in agg[mese].get("entrate", {}).items()}
        u = {k: round(v, 2) for k, v in agg[mese].get("uscite", {}).items()}
        te, tu = sum(e.values()), sum(u.values())
        prog += te + tu
        righe.append(dict(mese=mese, entrate=e, uscite=u, tot_entrate=round(te, 2), tot_uscite=round(tu, 2),
                          saldo=round(te + tu, 2), progressivo=round(prog, 2)))
        if minimo is None or prog < minimo[0]:
            minimo = (prog, mese)
    progressivo_banche = {}
    for bk in sorted(set(saldi_b) | set(agg_b)):
        p, serie = saldi_b.get(bk, 0.0) + agg_b.get(bk, {}).get(SCADUTO, 0.0), []
        for mese in mesi:
            p += agg_b.get(bk, {}).get(mese, 0.0)
            serie.append(round(p, 2))
        progressivo_banche[bk] = serie

    tutte = righe + [scad]
    cats_e = sorted({c for r in tutte for c in r["entrate"]}, key=lambda c: -sum(r["entrate"].get(c, 0) for r in tutte))
    cats_u = sorted({c for r in tutte for c in r["uscite"]}, key=lambda c: sum(r["uscite"].get(c, 0) for r in tutte))
    fidi = sum(b["fido"] for b in banche if b["inclusa"])
    return dict(
        oggi=o_s, estratto_il=estr.get("estratto_il"), mesi=mesi, righe=righe, scaduto=scad, categorie_entrate=cats_e, categorie_uscite=cats_u,
        banche=banche, progressivo_banche=progressivo_banche, saldo_iniziale=round(saldo0, 2), fidi=round(fidi, 2),
        totali={k: dict(importo=round(v[0], 2), numero=v[1]) for k, v in tot.items()},
        kpi=dict(entrate=round(sum(r["tot_entrate"] for r in righe), 2), uscite=round(sum(r["tot_uscite"] for r in righe), 2),
                 scaduto_entrate=scad["tot_entrate"], scaduto_uscite=scad["tot_uscite"],
                 saldo_finale=round(prog, 2), saldo_minimo=round(minimo[0], 2) if minimo else None,
                 mese_saldo_minimo=minimo[1] if minimo else None),
        filtri=dict(orizzonte=n, scaduto=scaduto_modo, scaduto_manuali=scaduto_man, solvibilita_bassa=bassa, banca=f_banca),
        voci_informative=imp.get("voci_informative") or [], movimenti=elenco)
