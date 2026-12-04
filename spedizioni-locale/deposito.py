"""Archivio locale (SQLite): voci attese, spedizioni in entrata, arrivi e controlli. Nulla si cancella:
un errore si annulla e resta nello storico."""
import base64
import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

DATI = Path(__file__).resolve().parent / "data"
CAMPI = ("categoria", "codice", "desc_en", "desc_it", "mat_en", "mat_it", "misure", "circuito", "giunti", "note",
         "qta", "um", "pezzo", "viaggio")
AZIONI_KO = ("rifà il fornitore", "si sistema in sede")

SCHEMA = f"""
create table if not exists voci(id integer primary key, commessa text, ondata int, {", ".join(CAMPI)},
  unique(commessa, categoria, codice));
create table if not exists spedizioni(id integer primary key, commessa text, data text, ddt text, nota text, chi text, quando text);
create table if not exists eventi(id integer primary key, voce int references voci(id), tipo text, qta real,
  spedizione int, azione text, difetti text, nota text, foto text, chi text, quando text, annullato text);
create index if not exists eventi_voce on eventi(voce);
create table if not exists ricevuti(uid text primary key, risposta text);
"""


@contextmanager
def db():
    DATI.mkdir(exist_ok=True)
    c = sqlite3.connect(DATI / "spedizioni.db", timeout=20)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    try:
        with c:
            yield c
    finally:
        c.close()


_momento = threading.local()


def adesso():
    """Ora del fatto: una registrazione arrivata dalla coda di un dispositivo conta da quando è stata fatta."""
    return (datetime.now() - timedelta(seconds=getattr(_momento, "fa", 0))).isoformat(timespec="seconds")


@contextmanager
def avvenuto(secondi_fa):
    _momento.fa = secondi_fa
    try:
        yield
    finally:
        _momento.fa = 0


def gia_ricevuta(uid):
    with db() as c:
        r = c.execute("select risposta from ricevuti where uid=?", (uid,)).fetchone() if uid else None
    return json.loads(r[0]) if r else None


def ricevuta(uid, risposta):
    if uid:
        with db() as c:
            c.execute("insert or ignore into ricevuti values(?,?)", (uid, json.dumps(risposta)))


def chiave(codice):
    """SS-SU-001, SSSU1 (sul disegno) e «su 1» diventano la stessa chiave: SU1; VCDSS01 = VCD1."""
    s = re.sub(r"[^A-Z0-9]", "", str(codice).upper())
    m = re.fullmatch(r"(?:SS)?([A-Z]+?)(?:SS)?0*(\d+)", s)
    return m[1] + m[2] if m else s


def carica_voci(commessa, ondata, righe):
    with db() as c:
        for r in righe:
            nomi = ("commessa", "ondata", *CAMPI)
            c.execute(f"insert into voci({','.join(nomi)}) values({','.join('?' * len(nomi))}) "
                      f"on conflict(commessa,categoria,codice) do update set "
                      + ",".join(f"{n}=excluded.{n}" for n in nomi), [commessa, ondata, *(r[k] for k in CAMPI)])


def stato(voce, eventi):
    """-> (stato, arrivata). Per un pezzo conta l'ultimo fatto registrato."""
    validi = [e for e in eventi if not e["annullato"]]
    arrivata = sum(e["qta"] or 0 for e in validi if e["tipo"] == "arrivo")
    if not validi:
        return "atteso", 0
    ultimo = validi[-1]
    if ultimo["tipo"] != "ko" and not voce["pezzo"] and arrivata < voce["qta"]:
        return "parziale", arrivata
    if ultimo["tipo"] == "ok":
        return "approvato", arrivata
    if ultimo["tipo"] == "ko":
        return "non conforme", arrivata
    return "arrivato", arrivata


def tutto(commessa):
    with db() as c:
        voci = [dict(r) for r in c.execute("select * from voci where commessa=? order by id", (commessa,))]
        eventi = {}
        for e in c.execute("select e.* from eventi e join voci v on v.id=e.voce where v.commessa=? order by e.id", (commessa,)):
            eventi.setdefault(e["voce"], []).append(dict(e))
        spedizioni = [dict(r) for r in c.execute("select * from spedizioni where commessa=? order by id desc", (commessa,))]
    try:                                       # pezzi dubbi da segnalare a chi controlla: {tag: testo}
        avvisi = json.loads((DATI / f"avvisi-{re.sub(r'[^A-Za-z0-9]', '', commessa)}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        avvisi = {}
    cartella = DATI / "flange" / re.sub(r"[^A-Za-z0-9]", "", commessa)
    f = DATI / f"tabella-{re.sub(r'[^A-Za-z0-9]', '', commessa)}.json"
    tabella = json.loads(f.read_text()) if f.is_file() else {}
    for v in voci:
        v.update(tabella.get(v["codice"], {"peso": None, "bocca2": "", "diametro": ""}))
        v["flange"] = sorted(f.name for f in cartella.glob(f"{v['codice']}_*.jpg")) if re.fullmatch(r"[\w-]+", v["codice"]) else []
        v["flange_previste"] = len(re.findall(r"F\d\d", v["giunti"]))
        v["avviso"] = avvisi.get(v["codice"], "")
        v["etichetta"] = (DATI / "etichette" / re.sub(r"[^A-Za-z0-9]", "", commessa) / f"{v['codice']}.jpg").is_file()
        v["eventi"] = eventi.get(v["id"], [])
        v["stato"], v["arrivata"] = stato(v, v["eventi"])
        v["chiave"] = chiave(v["codice"])
    return dict(commessa=commessa, voci=voci, spedizioni=spedizioni)


def commesse():
    with db() as c:
        return [r[0] for r in c.execute("select distinct commessa from voci order by 1")]


def _chi(chi):
    if not str(chi).strip():
        raise ValueError("Scrivi prima il tuo nome.")
    return str(chi).strip()[:60]


def nuova_spedizione(commessa, data, ddt, nota, chi):
    datetime.strptime(data, "%Y-%m-%d")
    with db() as c:
        return c.execute("insert into spedizioni(commessa,data,ddt,nota,chi,quando) values(?,?,?,?,?,?)",
                         (commessa, data, str(ddt)[:60], str(nota)[:200], _chi(chi), adesso())).lastrowid


def _voce(c, i):
    v = c.execute("select * from voci where id=?", (int(i),)).fetchone()
    if not v:
        raise ValueError("Voce sconosciuta.")
    eventi = [dict(e) for e in c.execute("select * from eventi where voce=? order by id", (v["id"],))]
    return dict(v), eventi


def _spedizione(c, i):
    sp = c.execute("select * from spedizioni where id=?", (int(i or 0),)).fetchone()
    if not sp:
        raise ValueError("Scegli la spedizione.")
    return sp["id"]


def _arrivo(c, v, eventi, spedizione, chi, qta=None):
    s, arrivata = stato(v, eventi)
    if v["pezzo"]:
        if s in ("arrivato", "approvato"):
            return False
        q = 1
    else:
        q = float(str(qta).replace(",", ".")) if qta not in (None, "") else max(v["qta"] - arrivata, 0)
        if not 0 < q <= 100000:
            return False
    c.execute("insert into eventi(voce,tipo,qta,spedizione,chi,quando) values(?,'arrivo',?,?,?,?)",
              (v["id"], q, spedizione, chi, adesso()))
    return True


def arrivo(voci, spedizione, chi, qta=None):
    """Più voci insieme. Un pezzo già arrivato non si conta due volte (salvo rifacimento dopo non conforme)."""
    chi = _chi(chi)
    with db() as c:
        sp = _spedizione(c, spedizione)
        return sum(_arrivo(c, *_voce(c, i), sp, chi, qta) for i in voci)


def controllo(voce, esito, chi, nota="", difetti=(), azione="", foto="", spedizione=0, qta=None):
    """Con «spedizione» il controllo è contestuale all'entrata: se il pezzo non risulta ancora arrivato,
    arrivo ed esito si registrano insieme (o nessuno dei due)."""
    chi = _chi(chi)
    if esito not in ("ok", "ko"):
        raise ValueError("Esito sconosciuto.")
    if esito == "ko" and azione not in AZIONI_KO:
        raise ValueError("Per un non conforme indica chi lo sistema.")
    if esito == "ko" and not (str(nota).strip() or difetti):
        raise ValueError("Per un non conforme segna il difetto o scrivi una nota.")
    nome = ""
    with db() as c:
        v, eventi = _voce(c, voce)
        # registrazione rimasta in coda: se intanto un collega ha scritto su questo pezzo, non la si sovrappone
        dopo = [e for e in eventi if not e["annullato"] and e["quando"] > adesso() and e["chi"] != chi]
        if getattr(_momento, "fa", 0) > 60 and dopo:
            raise ValueError(f"nel frattempo {dopo[-1]['chi']} ha registrato su questo pezzo: ricontrollalo.")
        s, arrivata = stato(v, eventi)
        da_arrivare = s not in ("arrivato", "approvato") if v["pezzo"] else arrivata < v["qta"]
        if spedizione and da_arrivare:
            _arrivo(c, v, eventi, _spedizione(c, spedizione), chi, qta)
        elif s == "atteso":
            raise ValueError("Registra prima l'arrivo di questo pezzo.")
        if foto:
            dati = base64.b64decode(foto, validate=True)
            if not dati.startswith(b"\xff\xd8\xff") or len(dati) > 6_000_000:
                raise ValueError("La foto non è un'immagine valida.")
            (DATI / "foto").mkdir(exist_ok=True)
            nome = f"{v['id']}-{datetime.now():%Y%m%d-%H%M%S%f}.jpg"
            (DATI / "foto" / nome).write_bytes(dati)
        c.execute("insert into eventi(voce,tipo,azione,difetti,nota,foto,chi,quando) values(?,?,?,?,?,?,?,?)",
                  (v["id"], esito, azione if esito == "ko" else "", ", ".join(map(str, difetti))[:200],
                   str(nota).strip()[:300], nome, chi, adesso()))


def annulla(voce, chi):
    chi = _chi(chi)
    with db() as c:
        r = c.execute("select id from eventi where voce=? and annullato is null order by id desc limit 1", (int(voce),)).fetchone()
        if not r:
            raise ValueError("Non c'è niente da annullare.")
        c.execute("update eventi set annullato=? where id=?", (f"{chi} {adesso()}", r["id"]))
