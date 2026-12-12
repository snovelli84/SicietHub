"""Documenti delle persone da Quartaevo (sola lettura, tramite le viste SICIET_DOC_PERSONE_*: niente visite mediche).
Elenco per persona, scarico ZIP dei documenti scelti, registro di ogni scarico."""
import io
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import archivio as A
import quartaevo as Q

TIPI = {"DOCTYP0001": "Documento d'identità", "DOCTYP0007": "UNILAV", "DOCTYP0008": "Elenco fornitura DPI"}
LOG = A.DATI / "log_documenti.jsonl"


def _conn():
    if str(Q.COMMESSE / "pipeline") not in sys.path:
        sys.path.append(str(Q.COMMESSE / "pipeline"))
    import sorgente_sql
    cfg = dict(json.loads((Q.COMMESSE / "config/soglie.json").read_text(encoding="utf-8"))["sql"])
    cfg.update(server=Q.SERVER, database=Q.DATABASE, utente="siciet_dashboard", keychain_servizio=Q.PORTACHIAVI,
               password_env="QUARTAEVO_SQL_PASSWORD")
    return sorgente_sql.connetti(cfg)


def _d(x):
    s = x.strftime("%Y-%m-%d") if x else ""
    return s if s > "1900-01-01" else ""


def persone():
    c = _conn()
    try:
        r = c.cursor().execute("SELECT COD_PERSONA, MAX(COGNOME), MAX(NOME), COUNT(*) FROM dbo.SICIET_DOC_PERSONE_ELENCO "
                               "GROUP BY COD_PERSONA ORDER BY MAX(COGNOME), MAX(NOME)").fetchall()
    finally:
        c.close()
    return [dict(cod=x[0], cognome=(x[1] or "").strip(), nome=(x[2] or "").strip(), n=x[3]) for x in r]


def elenco(cod):
    c = _conn()
    try:
        r = c.cursor().execute(
            "SELECT ORIGINE, TIPO, NUMERO, DATA_DOC, SCADENZA, PUN_DOCUMENTI, TIPOL_ISTANZA, NOME_FILE, LUNGHEZZA "
            "FROM dbo.SICIET_DOC_PERSONE_ELENCO WHERE COD_PERSONA = ? ORDER BY ORIGINE, SCADENZA DESC, NOME_FILE", cod).fetchall()
    finally:
        c.close()
    out = []
    for o, t, n, dd, sc, pun, tip, nome, ln in r:
        out.append(dict(id=f"{tip}-{int(pun)}", origine=o, tipo=(TIPI.get(t, "Altro documento") if o == "personale" else (n or "Corso")),
                        data=_d(dd), scadenza=_d(sc) if o == "personale" else "", nome=nome, kb=round((ln or 0) / 1024)))
    return out


def zip_scelti(cod, ids, chi, da):
    """-> (nome zip, byte). Solo documenti della persona: gli id sono riscontrati con l'elenco."""
    permessi = {x["id"]: x for x in elenco(cod)}
    scelti = [permessi[i] for i in ids if i in permessi][:200]
    if not scelti:
        raise ValueError("Nessun documento selezionato.")
    c = _conn()
    buf, usati = io.BytesIO(), set()
    try:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for d in scelti:
                tip, pun = d["id"].split("-")
                r = c.cursor().execute("SELECT OGGETTO FROM dbo.SICIET_DOC_PERSONE_FILE WHERE TIPOL_ISTANZA=? AND PUN_DOCUMENTI=?",
                                       int(tip), int(pun)).fetchone()
                if not r or r[0] is None:
                    continue
                nome = re.sub(r'[\\/:*?"<>|]+', "_", d["nome"]) or f"documento-{pun}"
                if nome in usati:
                    nome = f"{pun}_{nome}"
                usati.add(nome)
                z.writestr(nome, bytes(r[0]))
    finally:
        c.close()
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(dict(quando=datetime.now().isoformat(timespec="seconds"), chi=chi, da=da, persona=cod,
                                file=[d["nome"] for d in scelti]), ensure_ascii=False) + "\n")
    return f"documenti-{cod.split('-')[-1]}.zip", buf.getvalue()
