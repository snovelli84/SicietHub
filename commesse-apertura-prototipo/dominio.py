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
