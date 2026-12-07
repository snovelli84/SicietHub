"""Incrocio tra cartellini Sfera e rapportini di Mago, abbinamento delle persone e causali."""
import calendar
import difflib
import re
import unicodedata
from datetime import date, timedelta

from riepilogo import SIGLE
from timbrature import analizza, ipotesi, ore as ore_timbrate

CAUSALI = ("Ferie", "Permesso", "Malattia", "Infortunio", "Trasferta", "Formazione", "Smart working",
           "Dimenticata timbratura", "Rapportino da inserire", "Non in forza", "Altro")


def parole(s):
    return re.sub(r"[^A-Z ]", "", unicodedata.normalize("NFKD", (s or "").upper()).encode("ascii", "ignore").decode()).split()


def abbina(persona, mago):
    """Codici Mago con lo stesso nome (anche più di uno: stessa persona con due codici). mago: {codice: nome}."""
    k = set(parole(persona["cognome"] + " " + persona["nome"]))
    out = []
    for codice, nome in mago.items():
        s = set(parole(nome))
        if s and (s == k or (len(s & k) >= 2 and (s <= k or k <= s))):
            out.append(codice)
    return sorted(out)


def simili(persona, mago):
    k = " ".join(sorted(parole(persona["cognome"] + " " + persona["nome"])))
    v = sorted(((difflib.SequenceMatcher(None, k, " ".join(sorted(parole(n)))).ratio(), c) for c, n in mago.items()), reverse=True)
    return [c for r, c in v[:3] if r >= 0.6]


def festivita(anno):
    """Festività nazionali (la festa del patrono non è compresa)."""
    a, b, c = anno % 19, anno // 100, anno % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    pasqua = date(anno, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)
    fisse = ("01-01", "01-06", "04-25", "05-01", "06-02", "08-15", "11-01", "12-08", "12-25", "12-26")
    return {f"{anno}-{x}" for x in fisse} | {(pasqua + timedelta(days=1)).isoformat()}


def valuta(timbrature, ore_rapportino, amministrativo, incompleta=False):
    """-> (stato, manca_rapportino, manca_timbratura). timbrature None = cartellino non ancora disponibile."""
    if timbrature is None:
        manca_r, manca_t = not amministrativo and not ore_rapportino, False
        stato = "manca" if manca_r else ("attesa" if amministrativo else "ok")
    else:
        n = len(timbrature)
        manca_r = not amministrativo and not ore_rapportino
        # solo rapportino, senza timbrature: non è una mancanza
        manca_t = incompleta or (n == 0 and (amministrativo or not ore_rapportino))
        stato = "manca" if manca_r or manca_t else ("solo rapportino" if n == 0 else "ok")
    return stato, manca_r, manca_t


def senza_cartellino(cartellini, persone_cfg, nomi, ore, mesi):
    """Chi ha rapportini nei mesi indicati ma nessun cartellino Sfera: non timbra, si controllano solo i rapportini.
    Più codici con lo stesso nome sono la stessa persona."""
    collegati = {c for p in cartellini for c in persone_cfg.get(p["badge"], {}).get("codici", [])}
    con_ore = {c for (c, data), h in ore.items() if h and data[:7] in mesi}
    per_nome = {}
    for codice in sorted(con_ore - collegati):
        nome = nomi.get(codice) or codice
        per_nome.setdefault(" ".join(sorted(parole(nome))) or codice, (nome, []))[1].append(codice)
    # tutti i codici della persona, anche quelli senza ore nel periodo (così il badge non cambia da un mese all'altro)
    out = []
    for chiave, (nome, _) in per_nome.items():
        codici = sorted(c for c, n in nomi.items() if c not in collegati and " ".join(sorted(parole(n))) == chiave)
        out.append(dict(badge="M-" + codici[0], cognome=nome.title(), nome="", giorni={}, totale_stampato=None,
                        senza_cartellino=True, codici=codici))
    return out


def collega_excel(persone, excel):
    """{badge: nome nell'Excel}. Prima il nome uguale, poi una grafia quasi uguale (un refuso), solo se è unica."""
    out, liberi = {}, dict((n, n) for n in excel)
    for p in persone:
        c = abbina(p, liberi)
        if len(c) == 1:
            out[p["badge"]] = c[0]
            del liberi[c[0]]
    for p in persone:
        if p["badge"] in out:
            continue
        k = " ".join(sorted(parole(p["cognome"] + " " + p["nome"])))
        c = [n for n in liberi if difflib.SequenceMatcher(None, k, " ".join(sorted(parole(n)))).ratio() >= 0.9]
        if len(c) == 1:
            out[p["badge"]] = c[0]
            del liberi[c[0]]
    return out


def attivi(cartellini, persone_cfg, rapportini):
    """Solo chi nel mese dei cartellini ha almeno una timbratura o un rapportino su Mago."""
    mese = cartellini["mese"]
    con_ore = {c for (c, data), ore in rapportini.items() if ore and data.startswith(mese)}
    return [p for p in cartellini["persone"]
            if any(g["timbrature"] for g in p["giorni"].values())
            or con_ore & set(persone_cfg.get(p["badge"], {}).get("codici", []))]


def differenza(ore_excel, ore_mago):
    if abs(ore_excel - ore_mago) < 0.01:
        return ""
    if not ore_mago:
        return "manca in Mago"
    if not ore_excel:
        return "manca in Excel"
    return "ore diverse"


def prospetto(mese, persone, cartellini, persone_cfg, rapportini, causali, riepilogo=None, oggi=None):
    """persone: l'organico (dai cartellini); cartellini: quelli del mese, None se non ancora caricati;
    persone_cfg: {badge: {codici, amministrativo}}; rapportini: {(codice, giorno): ore}; causali: {'badge|giorno': {...}}."""
    oggi = oggi or date.today().isoformat()                # il giorno in corso non si controlla
    anno, m = int(mese[:4]), int(mese[5:])
    del_mese = {p["badge"]: p for p in (cartellini or {}).get("persone", [])}
    stampa_mese = (cartellini or {}).get("stampato_il", "")
    festivi = festivita(anno)
    excel = (riepilogo or {}).get("persone", {})
    collegati = collega_excel(persone, excel)
    out = []
    for p in persone:
        cfg = persone_cfg.get(p["badge"], {})
        codici, amm = cfg.get("codici", []), bool(cfg.get("amministrativo"))
        cart = None if p.get("senza_cartellino") else del_mese.get(p["badge"])
        x = excel.get(collegati.get(p["badge"]), {})
        stampa = (cart or {}).get("stampato_il") or stampa_mese
        giorni, conta = [], {}
        for n in range(1, calendar.monthrange(anno, m)[1] + 1):
            data = f"{mese}-{n:02d}"
            if data >= oggi or p.get("esente"):
                break
            g = cart["giorni"].get(data) if cart and (not stampa or data < stampa) else None
            e = x.get("giorni", {}).get(data)
            sett = ("Lu", "Ma", "Me", "Gi", "Ve", "Sa", "Do")[date(anno, m, n).weekday()]
            ore = round(sum(rapportini.get((c, data), 0) for c in codici), 2)
            fatte = ore or (e["ore"] if e and not codici else 0)
            timbrature = g["timbrature"] if g else None
            # prima dell'assunzione non manca niente (se però ci sono ore o timbrature il giorno si mostra)
            if data < p.get("assunto", "") and not ore and not timbrature and not (e and e["ore"]):
                continue
            continuo = bool(g) and g.get("sede") == "Massa"
            diff = differenza(e["ore"], ore) if e and codici and not amm else ""
            riposo = sett in ("Sa", "Do") or data in festivi
            lavorato = riposo and bool(timbrature or ore)         # sabato e festivi compaiono solo se c'è qualcosa
            if lavorato:
                continuo = True                                   # niente orario aziendale: contano le coppie entrata-uscita
            if not lavorato and (riposo or (g and g["nota"] and not g["timbrature"])):
                if not diff:
                    continue
                stato, manca_r, manca_t, dettaglio = "festivo", False, False, ""
            else:
                incompleta, dettaglio = analizza(timbrature or [], continuo=continuo)
                stato, manca_r, manca_t = valuta(timbrature, fatte, amm, incompleta)
            c = causali.get(f"{p['badge']}|{data}")
            causale, origine = (c["causale"], "HR") if c else ("", "")
            # dall'Excel: F, P, M. Giustificano da soli soltanto una giornata intera senza ore né timbrature
            if not c and e and e["sigla"] in SIGLE:
                causale, origine = SIGLE[e["sigla"]], "Excel"
            giustificato = stato == "manca" and (origine == "HR" or (origine == "Excel" and not fatte and not e["ore"] and not timbrature))
            if giustificato:
                manca_r = manca_t = False
                conta["giustificato"] = conta.get("giustificato", 0) + 1
            elif stato in ("ok", "solo rapportino"):
                conta[stato] = conta.get(stato, 0) + 1
            for k, v in (("rapportino", manca_r), ("timbratura", manca_t), ("diff", diff)):
                if v:
                    conta[k] = conta.get(k, 0) + 1
            giorni.append(dict(data=data, g=sett, riposo=riposo, timbrature=timbrature or [], con_cartellino=g is not None,
                               ore_cartellino=round(g["minuti"] / 60, 2) if g else 0, ore_rapportino=ore, stato=stato,
                               manca_rapportino=manca_r, manca_timbratura=manca_t, dettaglio=dettaglio,
                               minuti_certi=ore_timbrate(timbrature or [], continuo=continuo)[0], minuti_presunti=ore_timbrate(timbrature or [], continuo=continuo)[1],
                               ipotesi=ipotesi(timbrature or [], continuo=continuo),
                               giustificato=giustificato, causale=causale, origine=origine, nota=(c or {}).get("nota", ""),
                               ore_excel=e["ore"] if e else None, sigla=e["sigla"] if e else "",
                               commesse=e["commesse"] if e else [], diff=diff))
        dubbia = bool(cart) and cart["totale_stampato"] is not None and cart["totale_stampato"] != sum(g["minuti"] for g in cart["giorni"].values())
        out.append(dict(badge=p["badge"], cognome=p["cognome"], nome=p["nome"], amministrativo=amm, codici=codici, assunto=p.get("assunto", ""), senza_cartellino=bool(p.get("senza_cartellino")), esente=bool(p.get("esente")), sede=p.get("sede", ""),
                        da_abbinare=not amm and not codici and not p.get("esente"), nel_riepilogo=bool(x),
                        conta=conta, giorni=giorni, lettura_dubbia=dubbia))
    return sorted(out, key=lambda x: (-x["conta"].get("rapportino", 0) - x["conta"].get("timbratura", 0), x["cognome"], x["nome"]))
