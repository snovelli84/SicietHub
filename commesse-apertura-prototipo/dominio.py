"""Utenti e gruppi dal dominio, in sola lettura. Kerberos: la password non viaggia e i dati sono cifrati
(il controller non ha un certificato per LDAPS). La password sta solo nel Portachiavi, voce «siciet-ad»."""
import base64
import os
import re
import subprocess
import time
import unicodedata
from pathlib import Path

BASE = "DC=siciet,DC=it"
SERVER = "ldap://sicietw16dc1.siciet.it"
CACHE = Path(__file__).resolve().parent / "dati-locali"
_blocco = [0.0]                       # dopo un accesso fallito non si riprova per un'ora: l'utenza si bloccherebbe


def _esegui(comando, ingresso=None):
    env = dict(os.environ, KRB5CCNAME=f"FILE:{CACHE / 'krb.cc'}")
    return subprocess.run(comando, input=ingresso, capture_output=True, timeout=30, env=env)


def _accesso():
    CACHE.mkdir(mode=0o700, exist_ok=True)
    if _esegui(["/usr/bin/klist", "--test"]).returncode == 0:
        return
    if time.time() - _blocco[0] < 3600:
        raise RuntimeError("accesso al dominio sospeso dopo un errore")
    voce = _esegui(["/usr/bin/security", "find-generic-password", "-s", "siciet-ad"]).stdout.decode()
    utente = re.search(r'"acct"<blob>="([^"@]+)@', voce)[1]
    password = _esegui(["/usr/bin/security", "find-generic-password", "-s", "siciet-ad", "-w"]).stdout
    if _esegui(["/usr/bin/kinit", "--password-file=STDIN", f"{utente}@SICIET.IT"], password).returncode:
        _blocco[0] = time.time()
        raise RuntimeError("accesso al dominio rifiutato")


def cerca(filtro, *campi):
    _accesso()
    r = _esegui(["/usr/bin/ldapsearch", "-o", "nettimeout=8", "-l", "20", "-LLL", "-o", "ldif-wrap=no", "-Y", "GSSAPI",
                 "-N", "-Q", "-O", "minssf=56", "-H", SERVER, "-b", BASE, "-E", "pr=500/noprompt", filtro, *campi])
    if r.returncode:
        raise RuntimeError(f"ricerca nel dominio fallita ({r.returncode})")
    voci = []
    for blocco in r.stdout.decode().split("\n\n"):
        v = {}
        for riga in blocco.splitlines():
            m = re.match(r"([\w;-]+):(:?) (.*)", riga)
            if m:
                v.setdefault(m[1], []).append(base64.b64decode(m[3]).decode() if m[2] else m[3])
        if "dn" in v:
            voci.append(v)
    return voci


def chiave(nome):
    """«MOTTOLA ALDO» di Mago e «Aldo Mottola» del dominio sono la stessa persona."""
    s = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().upper()
    return " ".join(sorted(re.findall(r"[A-Z]+", s)))


ATTIVI = "(objectCategory=person)(objectClass=user)(givenName=*)(sn=*)(!(userAccountControl:1.2.840.113556.1.4.803:=2))"
nome_di = lambda v: " ".join(f"{v['givenName'][0]} {v['sn'][0]}".split()).upper()


def persone():
    """-> (tutte le persone con utenza attiva, i soli membri di R_CapiCommessa)"""
    tutte = sorted({nome_di(v) for v in cerca(f"(&{ATTIVI})", "givenName", "sn")})
    gruppo = cerca("(&(objectClass=group)(cn=R_CapiCommessa))", "cn")[0]["dn"][0]
    capi = sorted({nome_di(v) for v in cerca(f"(&{ATTIVI}(memberOf:1.2.840.113556.1.4.1941:={gruppo}))", "givenName", "sn")})
    return tutte, capi


_team = {"quando": 0.0, "dati": {}}


def team_commesse():
    """-> {numero: {"capo": [...], "rw": [...], "r": [...], "eco": [...]}} dai gruppi CMnnnn_* (solo lettura, in cache 10 minuti).
    Le varianti (CMnnnn_Q01_RW) non sono incluse."""
    if time.time() - _team["quando"] < 600 and _team["dati"]:
        return _team["dati"]
    nomi = {v["distinguishedName"][0]: nome_di(v) for v in cerca(f"(&{ATTIVI})", "distinguishedName", "givenName", "sn")}
    ruoli = {"Capo": "capo", "TeamRW": "rw", "TeamR": "r", "EcoRW": "eco", "EcoR": "eco"}
    out = {}
    for g in cerca("(&(objectClass=group)(cn=CM*_*))", "cn", "member"):
        m = re.fullmatch(r"CM(\d+)_(Capo|TeamRW|TeamR|EcoRW|EcoR)", g["cn"][0])
        if not m:
            continue
        d = out.setdefault(m[1], {"capo": [], "rw": [], "r": [], "eco": []})
        d[ruoli[m[2]]] += [nomi[x] for x in g.get("member", []) if x in nomi]
    for d in out.values():
        for k in d:
            d[k] = sorted(set(d[k]))
    _team.update(quando=time.time(), dati=out)
    return out


_sam = {"quando": 0.0, "dati": {}}


def sam_persone():
    """-> {chiave del nome: sAMAccountName} delle persone con utenza attiva (cache 10 minuti)."""
    if time.time() - _sam["quando"] < 600 and _sam["dati"]:
        return _sam["dati"]
    dati = {chiave(nome_di(v)): v["sAMAccountName"][0] for v in cerca(f"(&{ATTIVI})", "sAMAccountName", "givenName", "sn")
            if v.get("sAMAccountName")}
    _sam.update(quando=time.time(), dati=dati)
    return dati


_mail = {"quando": 0.0, "dati": {}}


def mail_persona(nome):
    """Indirizzo mail (o, se manca, nome di accesso @siciet.it) dell'utenza attiva con quel nome, solo se unico (cache 10 minuti); altrimenti None."""
    if time.time() - _mail["quando"] > 600 or not _mail["dati"]:
        dati = {}
        for v in cerca(f"(&{ATTIVI})", "givenName", "sn", "mail", "userPrincipalName"):
            a = (v.get("mail") or v.get("userPrincipalName") or [""])[0].lower()   # senza «mail» in AD vale il nome di accesso
            if a:
                dati.setdefault(chiave(nome_di(v)), set()).add(a)
        _mail.update(quando=time.time(), dati=dati)
    trovati = _mail["dati"].get(chiave(nome), set())
    return next(iter(trovati)) if len(trovati) == 1 else None
