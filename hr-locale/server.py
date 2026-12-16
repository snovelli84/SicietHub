"""SICIET HR – presenze e rapportini (solo libreria standard), porta 8085.

Incrocia i cartellini esportati da Sfera con i rapportini di Mago (sola lettura) e raccoglie le causali.
Per ora senza password, su decisione aziendale: arriveranno gli accessi AD."""
import argparse
import base64
import csv
import importlib.util
import io
import json
import time
import re
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, unquote

import archivio as A
import cartellini as C
import documenti as DOC
import ferie as FER
import da_mago as M
import incrocio as I
import paghe as P
import profilo as PRO
import quartaevo as Q
import riepilogo as R
import scheda as SCH

VERSIONE = "3.4 (16/12/2026)"
QUI = Path(__file__).resolve().parent
DESIGN = QUI.parent / "design"
_spec = importlib.util.spec_from_file_location("veste", DESIGN / "aziende.py")      # selettore SICIET / ICEM
VESTE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VESTE)


def mesi_disponibili():
    """I mesi con cartellini, più il mese in corso (si controllano i rapportini anche senza cartellini)."""
    return sorted(set(A.mesi()) | {date.today().isoformat()[:7]}, reverse=True) if A.mesi() else []


def configurazione(persone, nomi):
    cfg = A.persone()
    for p in persone:                               # chi è nuovo si abbina per nome
        if p.get("senza_cartellino"):               # codici da Mago; azienda dal codice (I… = ICEM)
            vecchio = cfg.get(p["badge"], {})
            cfg[p["badge"]] = dict(codici=p["codici"], amministrativo=False,
                                   azienda=vecchio.get("azienda") or ("icem" if p["codici"][:1] and p["codici"][0].startswith("I") else "siciet"))
        else:
            cfg.setdefault(p["badge"], dict(codici=I.abbina(p, nomi), amministrativo=False))
    return cfg


def organico(mese=None):
    """I dipendenti del mese: chi ha timbrature o rapportini; senza cartelli del mese valgono i più recenti.
    Si aggiunge chi ha solo rapportini (non timbra). -> (persone, cartellini del mese, nomi, ore, cfg)"""
    ultimo = A.mesi()[0]
    mese = mese or ultimo
    cart = A.cartellini(mese)
    rif = cart or A.cartellini(ultimo)
    nomi, ore = M.rapportini(mese)
    ore_rif = ore if rif["mese"] == mese else M.rapportini(rif["mese"])[1]
    cfg = configurazione(rif["persone"], nomi)
    persone = I.attivi(rif, cfg, ore_rif)
    soli = I.senza_cartellino(rif["persone"], cfg, nomi, {**ore_rif, **ore}, {rif["mese"], mese})
    cfg = configurazione(soli, nomi)  | {p["badge"]: cfg[p["badge"]] for p in rif["persone"]}
    mano = A.aggiunti(persone + soli)
    cfg = configurazione(mano, nomi) | {p["badge"]: cfg[p["badge"]] for p in persone + soli if p["badge"] in cfg}
    return persone + soli + mano, cart, nomi, ore, cfg


def mese_completo(mese):
    if mese not in mesi_disponibili():
        raise ValueError("Mese non disponibile.")
    persone_mese, cart, nomi, ore, cfg = organico(mese)
    riep = A.riepilogo(mese)
    in_q = assunzioni()[0]
    persone_mese = [dict(p, assunto=data_assunzione(p, in_q)) for p in persone_mese]
    persone = I.prospetto(mese, persone_mese, cart, cfg, ore, A.causali(), riep)
    for p in persone:
        p["azienda"] = cfg.get(p["badge"], {}).get("azienda", "siciet")
        orig = dict(cognome=p["cognome"], nome=p["nome"])
        p["nomi_mago"] = [f"{c} {nomi.get(c, '')}".strip() for c in p["codici"]]
        p["proposte"] = [dict(codice=c, nome=nomi[c]) for c in I.simili(orig, nomi)] if p["da_abbinare"] else []
    return dict(mese=mese, persone=persone, caricato_il=(cart or {}).get("caricato_il", ""), stampato_il=(cart or {}).get("stampato_il", ""),
                riepilogo_il=(riep or {}).get("caricato_il", ""),
                mago_letto_il=datetime.now().isoformat(timespec="seconds"), causali=I.CAUSALI,
                festivi=sorted(d for d in I.festivita(int(mese[:4])) if d.startswith(mese)))


def schede_paghe(mese, azienda):
    """Le schede paghe del mese: quelle chiuse restano come al momento della chiusura."""
    if mese not in mesi_disponibili():
        raise ValueError("Mese non disponibile.")
    persone, cart, _, ore, cfg = organico(mese)
    in_q = assunzioni()[0]
    del_mese = {p["badge"]: p for p in (cart or {}).get("persone", [])}
    archivio = P.archiviate(mese)
    out = []
    for p in persone:
        c = cfg.get(p["badge"], {})
        if c.get("azienda", "siciet") != azienda:
            continue
        s = archivio.get(p["badge"], {})
        chiusa = s.get("chiusa")
        if chiusa:
            scheda = chiusa["scheda"]
        else:
            assunto = data_assunzione(p, in_q)
            scheda = dict(badge=p["badge"], nome=f"{p['cognome']} {p['nome']}".strip(), assunto=assunto,
                          amministrativo=bool(c.get("amministrativo")),
                          giorni=P.giorni(mese, dict(p, assunto=assunto),
                                          None if p.get("senza_cartellino") else del_mese.get(p["badge"]),
                                          (cart or {}).get("stampato_il", ""), c.get("codici", []), ore))
        out.append(dict(scheda, manuali=s.get("giorni", {}),
                        chiusa=dict(quando=chiusa["quando"], operatore=chiusa["operatore"]) if chiusa else None))
    return dict(mese=mese, schede=sorted(out, key=lambda x: x["nome"]))


def funzioni_hub(richiesta):
    """Le pagine di HR consentite alla persona, decise dall'HUB (Gestione accessi). None = richiesta non passata dall'HUB:
    valgono le regole locali di prima (elenchi in data/)."""
    v = richiesta.headers.get("X-Hub-Funzioni")
    if v is None or richiesta.client_address[0] != "127.0.0.1":
        return None
    return {x for x in unquote(v).split(",") if x}


def vede_costi(indirizzo, utente="", funzioni=None):
    """I costi orari sono dati riservati e HR non ha password: solo dal Mac mini, più le postazioni
    elencate in data/postazioni_costi.json (es. ["10.10.60.20"])."""
    if funzioni is not None:                           # deciso dall'HUB
        return "paghe" in funzioni
    if utente and utente.lower() in {u.lower() for u in A._leggi("utenti_senza_paghe.json", [])}:
        return False                                  # persone abilitate a HR ma senza costi e paghe
    return indirizzo in {"127.0.0.1", "::1", *A._leggi("postazioni_costi.json", [])}


def scheda_mago(codici, nome, azienda, schede, ultimi):
    """-> (qualifica, categoria, ultimo rapportino, disabilitato, costi). Chi non ha codici abbinati (amministrativi)
    si cerca per nome nell'anagrafica, solo per mostrare la scheda: l'abbinamento non viene salvato."""
    codici = codici or I.abbina(dict(cognome=nome, nome=""), {k: v[0]["nome"] for k, v in schede.items()})
    voci = [x for k in codici for x in schede.get(k, [])]
    date_az = {}
    for k in codici:
        for az, d in ultimi.get(k, {}).items():
            date_az[az] = max(d, date_az.get(az, ""))
    ultimo = max(date_az.values(), default="")
    # prima l'azienda della persona; l'altra solo se ci ha fatto rapportini quest'anno (molte schede sono ferme)
    voci.sort(key=lambda x: (x["azienda"] != azienda, x["disabilitato"], -x["costo"]))
    buone, viste = [], set()
    for x in voci:
        propria = x["azienda"] == azienda
        if x["azienda"] in viste or x["disabilitato"] or not x["costo"] or not (propria or date_az.get(x["azienda"], "")[:4] == ultimo[:4] != ""):
            continue
        viste.add(x["azienda"])
        buone.append(dict(azienda=x["azienda"], costo=x["costo"]))
    prima = lambda k: next((x[k] for x in voci if x[k]), "")
    return prima("qualifica"), prima("categoria"), ultimo, bool(voci) and all(x["disabilitato"] for x in voci), buone


_assunzioni = [0.0, None]          # (letto alle, risultato): Quartaevo non si interroga a ogni pagina


def assunzioni():
    """-> ({nome: scheda Quartaevo} di chi è in forza, letto?). Se Quartaevo non risponde l'anagrafica resta usabile."""
    if _assunzioni[1] is not None and time.time() - _assunzioni[0] < 600:
        return _assunzioni[1], True
    try:
        _assunzioni[1] = {f'{p["cognome"]} {p["nome"]}': p for p in Q.in_forza(Q.dipendenti())}
        _assunzioni[0] = time.time()
        return _assunzioni[1], True
    except Exception as e:                                      # noqa: BLE001
        print("ERRORE Quartaevo", type(e).__name__, e)
        return _assunzioni[1] or {}, False


def data_assunzione(persona, in_q):
    """Abbinata per nome, solo se il nome corrisponde a una persona sola."""
    trovati = I.abbina(persona, {k: k for k in in_q})
    return in_q[trovati[0]]["assunto"] if len(trovati) == 1 else ""


def scadenza_contratto(persona, in_q):
    """Fine del contratto a termine da Quartaevo (solo se il nome corrisponde a una persona sola), '' se manca."""
    trovati = I.abbina(persona, {k: k for k in in_q})
    return in_q[trovati[0]].get("contratto_fino", "") if len(trovati) == 1 else ""


def anagrafica(azienda, con_costi, con_livelli=False):
    persone, _, _, _, cfg = organico(date.today().isoformat()[:7])
    schede, ultimi = M.dipendenti(), M.ultimi_rapportini()
    in_q, q_letto = assunzioni()
    righe = []
    for p in persone:
        c = cfg.get(p["badge"], {})
        if c.get("azienda", "siciet") != azienda:
            continue
        nome = f'{p["cognome"]} {p["nome"]}'.strip()
        qualifica, categoria, ultimo, disabilitato, costi = scheda_mago(c.get("codici", []), nome, azienda.upper(), schede, ultimi)
        riga = dict(badge=p["badge"], nome=nome, azienda=azienda.upper(), codici=c.get("codici", []),
                    badge_sfera="" if p.get("senza_cartellino") else p["badge"], sede=p.get("sede", ""),
                    tipo="esente" if p.get("esente") else "non timbra" if p.get("senza_cartellino") else "amministrativo" if c.get("amministrativo") else "timbra",
                    qualifica=qualifica, categoria=categoria, ultimo=ultimo, disabilitato=disabilitato)
        riga["assunto"] = data_assunzione(dict(cognome=nome, nome=""), in_q)
        pr = PRO.profilo(nome, riga)
        riga.update(sede_lavoro=pr["campi"]["sede_lavoro"]["valore"], ruolo=pr["campi"]["ruolo"]["valore"], timbra=pr["campi"]["timbra"]["valore"])
        if pr["buste"] and pr["buste"]["contratto"] == "Tempo determinato":
            riga["determinato"] = True
            riga["scadenza"] = scadenza_contratto(dict(cognome=nome, nome=""), in_q)
        if con_livelli and pr["buste"]:
            riga.update(livello=pr["buste"]["livello"], livello_ex=pr["buste"]["livello_ex"], ccnl=pr["buste"]["ccnl"])
        if con_costi:
            riga["costi"] = costi
        righe.append(riga)
    return dict(persone=sorted(righe, key=lambda r: r["nome"].upper()), costi_visibili=con_costi, quartaevo=q_letto,
                mago_letto_il=datetime.now().isoformat(timespec="seconds"))


_ana = {}


def riga_anagrafica(nome, azienda):
    """La riga di Anagrafica della persona (da qui si propone se timbra). Letta da Mago, quindi si tiene un minuto."""
    try:
        if time.time() - _ana.get(azienda, (0, None))[0] > 60:
            _ana[azienda] = (time.time(), anagrafica(azienda, False)["persone"])
        return next((r for r in _ana[azienda][1] if PRO.stessa(nome, r["nome"])), None)
    except Exception as e:                                      # noqa: BLE001
        print("ERRORE anagrafica per la scheda", type(e).__name__, e)
        return None


def esporta(d):
    hm = lambda m: "" if m is None else f"{m // 60}:{m % 60:02d}"
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Cognome", "Nome", "Tipo", "Data", "Giorno", "Timbrature", "Ore timbrate", "Ore presunte", "Ipotesi", "Ore Sfera", "Ore Mago", "Ore Excel", "Sigla Excel", "Commesse Excel", "Stato", "Manca rapportino", "Manca timbratura", "Excel/Mago", "Timbrature: cosa manca", "Causale", "Causale da", "Nota"])
    sicuro = lambda s: "'" + s if str(s).startswith(("=", "+", "-", "@")) else s         # niente formule in Excel
    for p in sorted(d["persone"], key=lambda x: (x["cognome"], x["nome"])):
        for g in p["giorni"]:
            w.writerow([sicuro(p["cognome"]), sicuro(p["nome"]), "amministrativo" if p["amministrativo"] else "esente" if p["esente"] else "non timbra" if p["senza_cartellino"] else "con rapportini",
                        "/".join(reversed(g["data"].split("-"))), g["g"], " ".join(g["timbrature"]),
                        hm(g["minuti_certi"]), hm(g["minuti_presunti"]), g["ipotesi"], str(g["ore_cartellino"]).replace(".", ","), str(g["ore_rapportino"]).replace(".", ","),
                        "" if g["ore_excel"] is None else str(g["ore_excel"]).replace(".", ","), sicuro(g["sigla"]),
                        sicuro(" ".join(f"{c}={o:g}" for c, o in g["commesse"])),
                        "giustificato" if g["giustificato"] else g["stato"], "sì" if g["manca_rapportino"] else "", "sì" if g["manca_timbratura"] else "", g["diff"], sicuro(g["dettaglio"]), g["causale"], g["origine"], sicuro(g["nota"])])
    return ("﻿" + out.getvalue()).encode("utf-8")


def chi_hub(richiesta):
    """Il nome passato dall'HUB; vale solo se la richiesta arriva dal Mac mini stesso."""
    n = richiesta.headers.get("X-Hub-Utente")
    return unquote(n)[:60] if n and richiesta.client_address[0] == "127.0.0.1" else ""


def puo_documenti(richiesta):
    """Documenti delle persone: solo chi è elencato in data/utenti_documenti.json (via HUB), o il Mac mini stesso."""
    f = funzioni_hub(richiesta)
    if f is not None:
        return "documenti" in f
    chi = login_hub(richiesta)
    if chi_hub(richiesta) or chi:
        return chi in {u.lower() for u in A._leggi("utenti_documenti.json", [])}
    return richiesta.client_address[0] in {"127.0.0.1", "::1"}


def puo_scheda(richiesta):
    f = funzioni_hub(richiesta)
    return "scheda" in f if f is not None else puo_ferie(richiesta)


def puo_ferie(richiesta):
    """Stato ferie e permessi: solo chi è in data/utenti_ferie.json (via HUB), o il Mac mini stesso."""
    f = funzioni_hub(richiesta)
    if f is not None:
        return "ferie" in f
    chi = login_hub(richiesta)
    if chi_hub(richiesta) or chi:
        return chi in {u.lower() for u in A._leggi("utenti_ferie.json", [])}
    return richiesta.client_address[0] in {"127.0.0.1", "::1"}


def solo_documenti(richiesta):
    """Persone abilitate a HR solo per i Documenti (data/utenti_solo_documenti.json): nient'altro. Solo regole locali (senza HUB)."""
    if funzioni_hub(richiesta) is not None:
        return False
    return login_hub(richiesta) in {u.lower() for u in A._leggi("utenti_solo_documenti.json", [])}


PAGINE_PERCORSI = {"documenti": r"/(documenti|api/documenti|api/documenti-zip)\b", "ferie": r"/(ferie|api/ferie)\b", "scheda": r"/(scheda|api/scheda)\b",
                   "paghe": r"/(paghe|api/paghe)\b"}


def limitato(richiesta):
    """Pagine consentite quando la persona NON ha «Presenze» (la vista base): vede solo quelle. None = nessun limite."""
    f = funzioni_hub(richiesta)
    return f if f is not None and "presenze" not in f else None


def consentito_a(percorso, funzioni):
    if re.match(r"/(design/|api/stato$)", percorso):
        return True
    return any(re.match(PAGINE_PERCORSI[p], percorso) for p in funzioni if p in PAGINE_PERCORSI)


def percorso_consentito(percorso):
    return bool(re.match(r"/(documenti|api/documenti|api/documenti-zip|design/)", percorso))


def login_hub(richiesta):
    """Il login (es. simone.novelli) che l'HUB passa in X-Hub-Login; vale solo se la richiesta arriva dal Mac mini stesso."""
    n = richiesta.headers.get("X-Hub-Login")
    return unquote(n).strip().lower()[:60] if n and richiesta.client_address[0] == "127.0.0.1" else ""


class Gestore(BaseHTTPRequestHandler):
    server_version = "SICIET-HR/1.0"

    def log_message(self, fmt, *args):
        print(f"{datetime.now().isoformat(timespec='seconds')} {self.client_address[0]} {fmt % args}")

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8", nome=None):
        dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if nome:
            self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
        self.end_headers()
        self.wfile.write(dati)

    def do_GET(self):
        if self.path == "/icem":
            self.send_response(301)
            self.send_header("Location", "/icem/")
            self.end_headers()
            return
        azienda, percorso = VESTE.separa(self.path)
        u = urlparse(percorso)
        lim = limitato(self)
        if lim is not None and not consentito_a(u.path, lim):
            if u.path == "/" and lim:
                self.send_response(302)
                self.send_header("Location", next(p for p in ("documenti", "ferie", "scheda", "paghe") if p in lim))
                self.end_headers()
                return
            return self._invia(403, {"error": "Pagina non abilitata per te."})
        if solo_documenti(self) and not percorso_consentito(u.path):
            if u.path == "/":
                self.send_response(302)
                self.send_header("Location", "documenti")
                self.end_headers()
                return
            return self._invia(403, {"error": "Accesso limitato ai documenti."})
        mese = parse_qs(u.query).get("mese", [""])[0]
        try:
            if u.path == "/":
                return self._invia(200, VESTE.vesti((QUI / "web/index.html").read_text(encoding="utf-8"), azienda).encode("utf-8"), "text/html; charset=utf-8")
            if u.path == "/api/stato":
                return self._invia(200, {"versione": VERSIONE, "mesi": mesi_disponibili(),
                                         "paghe": vede_costi(self.client_address[0], login_hub(self), funzioni_hub(self)),
                                         "documenti": puo_documenti(self), "ferie": puo_ferie(self), "scheda": puo_scheda(self)})
            if u.path in ("/paghe", "/api/paghe"):          # stesse postazioni dei costi orari
                if not vede_costi(self.client_address[0], login_hub(self), funzioni_hub(self)):
                    return self._invia(403, {"error": "Scheda paghe riservata: postazione non autorizzata."})
                if u.path == "/api/paghe":
                    return self._invia(200, schede_paghe(mese, azienda))
                return self._invia(200, VESTE.vesti((QUI / "web/paghe.html").read_text(encoding="utf-8"), azienda).encode("utf-8"), "text/html; charset=utf-8")
            if u.path in ("/ferie", "/api/ferie"):
                if not puo_ferie(self):
                    return self._invia(403, {"error": "Stato ferie e permessi: accesso non abilitato."})
                if u.path == "/ferie":
                    return self._invia(200, VESTE.vesti((QUI / "web/ferie.html").read_text(encoding="utf-8"), azienda).encode("utf-8"), "text/html; charset=utf-8")
                return self._invia(200, FER.carica(parse_qs(u.query).get("periodo", [""])[0]))
            if u.path in ("/scheda", "/api/scheda"):         # come le ferie, ma con la propria pagina nei permessi
                if not puo_scheda(self):
                    return self._invia(403, {"error": "Scheda dipendente: accesso non abilitato."})
                if u.path == "/scheda":
                    return self._invia(200, VESTE.vesti((QUI / "web/scheda.html").read_text(encoding="utf-8"), azienda).encode("utf-8"), "text/html; charset=utf-8")
                nome = parse_qs(u.query).get("persona", [""])[0].strip()[:80]
                if not nome:
                    return self._invia(400, {"error": "Manca la persona."})
                return self._invia(200, SCH.scheda(nome, login_hub(self) or chi_hub(self) or "mac mini", self.client_address[0],
                                                   riga_anagrafica(nome, azienda)))
            if u.path in ("/documenti", "/api/documenti"):
                if not puo_documenti(self):
                    return self._invia(403, {"error": "Documenti delle persone: accesso non abilitato."})
                if u.path == "/documenti":
                    return self._invia(200, VESTE.vesti((QUI / "web/documenti.html").read_text(encoding="utf-8"), azienda).encode("utf-8"), "text/html; charset=utf-8")
                cod = parse_qs(u.query).get("persona", [""])[0]
                return self._invia(200, DOC.elenco(cod) if cod else DOC.persone())
            if u.path == "/api/mese":
                return self._invia(200, mese_completo(mese))
            if u.path == "/api/anagrafica":
                return self._invia(200, anagrafica(azienda, vede_costi(self.client_address[0], login_hub(self), funzioni_hub(self)), puo_scheda(self)))
            if u.path == "/api/commesse":
                q = parse_qs(u.query)
                persona, giorno = q.get("persona", [""])[0], q.get("giorno", [""])[0]
                datetime.strptime(giorno, "%Y-%m-%d")
                # i codici Mago sono quelli abbinati in HR, mai presi dalla richiesta
                codici = A.persone().get(persona, {}).get("codici")
                if codici is None:
                    codici = next((p["codici"] for p in mese_completo(giorno[:7])["persone"] if p["badge"] == persona), [])
                return self._invia(200, {"righe": M.commesse(codici, giorno)})
            if u.path == "/api/esporta":
                d = mese_completo(mese)                  # ogni azienda esporta i propri dipendenti
                d["persone"] = [p for p in d["persone"] if p["azienda"] == azienda]
                return self._invia(200, esporta(d), "text/csv; charset=utf-8", f"presenze-{azienda}-{mese}.csv")
            m = re.fullmatch(r"/design/((?:logo/(?:icem/)?)?[\w\-]+\.(css|svg|png))", u.path)
            if m and (DESIGN / m.group(1)).is_file():
                tipo = {"css": "text/css; charset=utf-8", "svg": "image/svg+xml", "png": "image/png"}[m.group(2)]
                return self._invia(200, (DESIGN / m.group(1)).read_bytes(), tipo)
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        except ValueError as e:
            return self._invia(400, {"error": str(e)})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", type(e).__name__, e)
            return self._invia(502, {"error": "Errore (Mago non risponde?): riprova tra poco."})

    def do_POST(self):
        percorso = urlparse(VESTE.separa(self.path)[1]).path
        lim = limitato(self)
        if lim is not None and not consentito_a(percorso, lim):
            return self._invia(403, {"error": "Pagina non abilitata per te."})
        if solo_documenti(self) and not percorso_consentito(percorso):
            return self._invia(403, {"error": "Accesso limitato ai documenti."})
        if percorso not in ("/api/cartellini", "/api/riepilogo", "/api/persona", "/api/causale", "/api/paghe", "/api/documenti-zip", "/api/ferie", "/api/scheda-profilo", "/api/scheda-buste"):
            return self._invia(404, {"error": "Richiesta sconosciuta."})
        # solo JSON: così un sito esterno aperto nel browser di un collega non può scrivere qui
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._invia(415, {"error": "Dati non validi."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= 15 * 1024 * 1024:
                return self._invia(413, {"error": "File vuoto o troppo grande."})
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            chi, da = chi_hub(self) or str(d.get("operatore") or "")[:60], self.client_address[0]
            if percorso in ("/api/scheda-profilo", "/api/scheda-buste"):
                if not puo_scheda(self):
                    return self._invia(403, {"error": "Scheda dipendente: accesso non abilitato."})
                if percorso == "/api/scheda-profilo":
                    PRO.salva_profilo(str(d.get("persona") or ""), d.get("valori") or {}, chi, da)
                    _ana.clear()
                    return self._invia(200, {"ok": True})
                pdf = base64.b64decode(d.get("pdf") or "", validate=True)
                if not pdf.startswith(b"%PDF"):
                    raise ValueError("Serve il PDF delle buste paga.")
                periodo, persone = PRO.da_pdf(pdf)
                _ana.clear()
                return self._invia(200, {"periodo": periodo, "persone": PRO.salva_buste(periodo, persone, chi, da)})
            if percorso == "/api/ferie":
                if not puo_ferie(self):
                    return self._invia(403, {"error": "Stato ferie e permessi: accesso non abilitato."})
                pdf = base64.b64decode(d.get("pdf") or "", validate=True)
                if not pdf.startswith(b"%PDF"):
                    raise ValueError("Serve il PDF «Situazione ratei di ferie e permessi».")
                r = FER.da_pdf(pdf)
                FER.salva(r, chi, da)
                return self._invia(200, {"periodo": r["periodo"], "persone": len(r["persone"])})
            if percorso == "/api/documenti-zip":
                if not puo_documenti(self):
                    return self._invia(403, {"error": "Documenti delle persone: accesso non abilitato."})
                nome, dati = DOC.zip_scelti(str(d.get("persona") or ""), [str(x) for x in d.get("ids", [])], chi or "locale", da)
                return self._invia(200, dati, "application/zip", nome)
            if percorso == "/api/cartellini":
                pdf = base64.b64decode(d.get("pdf") or "", validate=True)
                if not pdf.startswith(b"%PDF"):
                    raise ValueError("Serve il PDF dei cartellini di Sfera.")
                c = C.leggi(C.testo_pdf(pdf))
                A.salva_cartellini(c, chi, da)
                return self._invia(200, {"mese": c["mese"], "persone": len(c["persone"])})
            if percorso == "/api/riepilogo":
                xls = base64.b64decode(d.get("xls") or "", validate=True)
                if not xls.startswith(b"\xd0\xcf\x11\xe0"):
                    raise ValueError("Serve il riepilogo ore in formato .xls.")
                r = R.leggi(xls)
                if not A.mesi():
                    raise ValueError("Carica prima i cartellini Sfera.")
                collegati = set(I.collega_excel(organico()[0], r["persone"]).values())
                r["persone"] = {n: v for n, v in r["persone"].items() if n in collegati}   # solo i dipendenti
                A.salva_riepilogo(r, chi, da)
                return self._invia(200, {"mese": r["mese"], "persone": len(r["persone"]), "cartellini": r["mese"] in mesi_disponibili()})
            if percorso == "/api/paghe":
                if not vede_costi(da, login_hub(self), funzioni_hub(self)):
                    return self._invia(403, {"error": "Scheda paghe riservata: postazione non autorizzata."})
                mese, badge, azione = str(d.get("mese")), str(d.get("badge")), d.get("azione")
                if azione not in ("salva", "chiudi", "riapri"):
                    raise ValueError("Azione sconosciuta.")
                azienda = VESTE.separa(self.path)[0]
                scheda = next((x for x in schede_paghe(mese, azienda)["schede"] if x["badge"] == badge), None)
                if scheda is None:
                    raise ValueError("Dipendente non trovato.")
                istantanea = {k: v for k, v in scheda.items() if k not in ("manuali", "chiusa")}
                P.registra(mese, badge, azione, chi, da, d.get("giorni"), istantanea)
                return self._invia(200, {"ok": True})
            if percorso == "/api/persona":
                A.salva_persona(d.get("badge"), [str(x).strip() for x in d.get("codici", []) if str(x).strip()], d.get("amministrativo"), chi, da, d.get("azienda"))
            else:
                A.salva_causale(d.get("badge"), d.get("data"), d.get("causale", ""), d.get("nota", ""), chi, da)
            return self._invia(200, {"ok": True})
        except (ValueError, TypeError, AttributeError) as e:
            return self._invia(400, {"error": str(e) or "Dati non validi."})
        except Exception as e:                                  # noqa: BLE001
            print("ERRORE", type(e).__name__, e)
            return self._invia(500, {"error": "Errore del servizio (vedi log)."})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8085)
    ap.add_argument("--indirizzo", default="0.0.0.0")
    a = ap.parse_args()
    print(f"SICIET HR su http://{a.indirizzo}:{a.porta}/")
    ThreadingHTTPServer((a.indirizzo, a.porta), Gestore).serve_forever()


if __name__ == "__main__":
    main()
