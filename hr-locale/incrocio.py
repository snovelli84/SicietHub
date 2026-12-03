"""Incrocio tra cartellini Sfera e rapportini di Mago, abbinamento delle persone e causali."""
import difflib
import re
import unicodedata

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


def stato_giorno(g, ore_rapportino, amministrativo):
    """None = giorno non lavorativo senza niente da segnalare."""
    n = len(g["timbrature"])
    if g["g"] in ("Sa", "Do") or (g["nota"] and not n):
        return None
    if n % 2:
        return "incompleta"
    if amministrativo:
        return "ok" if n else "scoperto"
    if n and ore_rapportino:
        return "ok"
    if ore_rapportino:
        return "fuori sede"
    return "senza rapportino" if n else "scoperto"


def prospetto(cartellini, persone_cfg, rapportini, causali):
    """persone_cfg: {badge: {codici, amministrativo}}; rapportini: {(codice, giorno): ore}; causali: {'badge|giorno': {...}}"""
    out = []
    for p in cartellini["persone"]:
        cfg = persone_cfg.get(p["badge"], {})
        codici, amm = cfg.get("codici", []), bool(cfg.get("amministrativo"))
        giorni, conta = [], {}
        for data, g in sorted(p["giorni"].items()):
            if cartellini["stampato_il"] and data >= cartellini["stampato_il"]:
                continue                                    # il giorno della stampa non è ancora finito
            ore = round(sum(rapportini.get((c, data), 0) for c in codici), 2)
            stato = stato_giorno(g, ore, amm)
            if stato is None:
                continue
            c = causali.get(f"{p['badge']}|{data}")
            chiave = "giustificato" if c and stato != "ok" else stato
            conta[chiave] = conta.get(chiave, 0) + 1
            giorni.append(dict(data=data, g=g["g"], timbrature=g["timbrature"], ore_cartellino=round(g["minuti"] / 60, 2),
                               ore_rapportino=ore, stato=stato, causale=(c or {}).get("causale", ""), nota=(c or {}).get("nota", "")))
        letto = sum(g["minuti"] for g in p["giorni"].values())
        out.append(dict(badge=p["badge"], cognome=p["cognome"], nome=p["nome"], amministrativo=amm, codici=codici,
                        da_abbinare=not amm and not codici, conta=conta, giorni=giorni,
                        lettura_dubbia=p["totale_stampato"] is not None and p["totale_stampato"] != letto))
    return sorted(out, key=lambda x: (-x["conta"].get("scoperto", 0), x["cognome"], x["nome"]))
