"""Archivio SQLite di SICIET Telefonia: una riga per linea e per periodo di fatturazione, più l'elenco assegnatari.

I PDF si importano una volta sola (chiave operatore + documento): reimportare lo stesso file non duplica niente."""
import json
import sqlite3
from pathlib import Path

from . import lettura

DATI = Path(__file__).resolve().parent.parent / "data"

SCHEMA = """
create table if not exists documenti(operatore text, documento text, periodo_dal text, periodo_al text, emessa text, totale real, file text,
  importato_il text default current_timestamp, primary key(operatore, documento));
create table if not exists linee(operatore text, documento text, numero text, tipo text, piano text, costo real, sconti real,
  chiamate integer, secondi integer, sms integer, dati_mb integer, traffico_extra real, attivata text,
  primary key(operatore, documento, numero));
create table if not exists assegnatari(numero text primary key, assegnatario text, breve text, note text, fonte text, societa text, operatore text);
create table if not exists interni2(esterno text primary key, interno text, assegnatario text);
"""


def apri(percorso=None):
    DATI.mkdir(exist_ok=True)
    c = sqlite3.connect(str(percorso or DATI / "telefonia.db"))
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    for col in ("societa", "operatore"):                              # archivi creati prima di queste colonne
        if col not in {r[1] for r in c.execute("pragma table_info(assegnatari)")}:
            c.execute(f"alter table assegnatari add column {col} text")
    return c


def importa_documento(c, percorso):
    """-> 'nuovo' | 'gia presente'. Solleva ValueError se non è un PDF riconosciuto."""
    d = lettura.leggi(percorso)
    if c.execute("select 1 from documenti where operatore=? and documento=?", (d["operatore"], d["documento"])).fetchone():
        return "gia presente"
    c.execute("insert into documenti(operatore,documento,periodo_dal,periodo_al,emessa,totale,file) values(?,?,?,?,?,?,?)",
              (d["operatore"], d["documento"], d["periodo_dal"], d["periodo_al"], d.get("emessa"), d["totale"], Path(percorso).name))
    for x in d["linee"]:
        c.execute("insert or replace into linee values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (d["operatore"], d["documento"], x["numero"], x["tipo"], x["piano"], x["costo"], x["sconti"], x["chiamate"], x["secondi"],
                   x["sms"], x["dati_mb"], x["traffico_extra"], x.get("attivata")))
    c.commit()
    return "nuovo"


def importa_elenco(c, percorso):
    e = lettura.leggi_elenco(percorso)
    for n, v in e["cellulari"].items():
        c.execute("insert into assegnatari(numero,assegnatario,breve,fonte,societa,operatore) values(?,?,?,?,?,?) "
                  "on conflict(numero) do update set assegnatario=case when assegnatari.fonte!='manuale' then excluded.assegnatario else assegnatari.assegnatario end, "
                  "breve=excluded.breve, societa=excluded.societa, operatore=excluded.operatore, "
                  "fonte=case when assegnatari.fonte!='manuale' then excluded.fonte else assegnatari.fonte end",
                  (n, v["assegnatario"], v["breve"], Path(percorso).name, v["societa"], v["operatore"]))
    for esterno, v in e["interni"].items():
        c.execute("insert or replace into interni2 values(?,?,?)", (esterno, v["interno"], v["assegnatario"]))
    c.commit()
    return len(e["cellulari"]), len(e["interni"])


def importa_cartella(c, cartella):
    esito = {"nuovi": 0, "gia_presenti": 0, "scartati": []}
    for f in sorted(Path(cartella).glob("*.pdf")):
        try:
            esito["nuovi" if importa_documento(c, f) == "nuovo" else "gia_presenti"] += 1
        except Exception as e:                     # un PDF diverso (fattura di altro tipo) non blocca gli altri
            esito["scartati"].append(f"{f.name}: {e}")
    return esito


# ---------------------------------------------------------------------------------------------- analisi
def _mesi(dal, al):
    from datetime import date
    a, b = date.fromisoformat(dal), date.fromisoformat(al)
    return max(1, round(((b - a).days + 1) / 30.4))


def schede(c):
    """Una scheda per numero (SIM/dati/fisso) con costo e traffico dell'ultimo periodo e di tutto lo storico caricato."""
    docs = c.execute("select * from documenti order by periodo_dal").fetchall()
    ass = {r["numero"]: r for r in c.execute("select * from assegnatari")}
    for r in c.execute("select * from interni2"):                       # i fissi si abbinano alla persona con il numero esterno dell'interno
        ass.setdefault(r["esterno"], {"assegnatario": r["assegnatario"], "breve": r["interno"]})
    per_num = {}
    for r in c.execute("select l.*, d.periodo_dal, d.periodo_al from linee l join documenti d using(operatore, documento) order by d.periodo_dal"):
        per_num.setdefault((r["operatore"], r["numero"]), []).append(r)
    ultimo = {op: max((d for d in docs if d["operatore"] == op), key=lambda d: d["periodo_dal"], default=None) for op in ("vodafone", "iliad")}
    out = []
    for (op, num), L in per_num.items():
        u = L[-1]
        attiva = ultimo[op] is not None and u["documento"] == ultimo[op]["documento"]
        mesi = sum(_mesi(r["periodo_dal"], r["periodo_al"]) for r in L)
        a = ass.get(num)
        out.append({
            "operatore": op, "numero": num, "tipo": u["tipo"], "piano": u["piano"], "attiva": attiva,
            "assegnatario": a["assegnatario"] if a else None, "breve": (a["breve"] if a else "") or "",
            "costo_ultimo": u["costo"], "periodo_ultimo": [u["periodo_dal"], u["periodo_al"]],
            "minuti_ultimo": round((u["secondi"] or 0) / 60), "chiamate_ultimo": u["chiamate"], "sms_ultimo": u["sms"], "dati_mb_ultimo": u["dati_mb"],
            "costo_totale": round(sum(r["costo"] or 0 for r in L), 2), "mesi": mesi,
            "periodi": len(L),
            "ferma": op == "vodafone" and u["tipo"] != "fisso" and attiva and (u["chiamate"] or 0) == 0 and (u["sms"] or 0) == 0 and (u["dati_mb"] or 0) == 0,
            "storico": [{"dal": r["periodo_dal"], "al": r["periodo_al"], "costo": r["costo"], "minuti": round((r["secondi"] or 0) / 60), "chiamate": r["chiamate"], "sms": r["sms"], "dati_mb": r["dati_mb"]} for r in L],
        })
    out.sort(key=lambda s: (s["operatore"], s["tipo"], s["numero"]))
    return out


def controlli(c):
    """Le anomalie da guardare: SIM pagate senza assegnatario, SIM ferme, numeri dell'elenco che nessuna fattura riporta."""
    S = schede(c)
    attive = [s for s in S if s["attiva"]]
    senza = [s for s in attive if not s["assegnatario"]]
    ferme = [s for s in attive if s["ferma"]]
    fatturati = {s["numero"] for s in S}
    orfani = [dict(r) for r in c.execute("select * from assegnatari") if r["numero"] not in fatturati]
    for r in orfani:                                       # spiegati dall'elenco: altra società o altro operatore (la fattura sta in Mago, non qui)
        r["spiegato"] = "ICEM (fattura nella contabilità ICEM)" if r.get("societa") == "ICEM" else ("TIM (fatture TIM in Mago)" if r.get("operatore") == "tim" else "")
    return {"senza_assegnatario": senza, "ferme": ferme, "in_elenco_non_fatturati": orfani}


def importa_nomi(c, coppie, fonte):
    """Nomi da una fonte secondaria (es. il portale Iliad): servono solo per i numeri che l'elenco ufficiale non ha; gli altri restano com'erano,
    il nome del portale va in nota. Non tocca mai le assegnazioni manuali."""
    for numero, nome in coppie:
        n = lettura._solo_cifre(numero)
        c.execute("insert into assegnatari(numero,assegnatario,breve,note,fonte,societa,operatore) values(?,?,?,?,?,?,?) "
                  "on conflict(numero) do update set note=case when assegnatari.fonte='manuale' then assegnatari.note else 'nel portale: '||excluded.assegnatario end",
                  (n, nome.strip(), "", "", fonte, "SICIET", "iliad"))
    c.commit()


def assegna(c, numero, nome, chi=""):
    """Assegna (o toglie, con nome vuoto) un numero a una persona: resta «manuale» e gli elenchi importati non lo sovrascrivono."""
    n = lettura._solo_cifre(numero)
    nome = (nome or "").strip()
    if not nome:
        c.execute("delete from assegnatari where numero=?", (n,))
    else:
        c.execute("insert into assegnatari(numero,assegnatario,breve,note,fonte) values(?,?,?,?,?) "
                  "on conflict(numero) do update set assegnatario=excluded.assegnatario, note=excluded.note, fonte='manuale'",
                  (n, nome, "", f"assegnato da {chi}" if chi else "", "manuale"))
    c.commit()


def nomi_noti(c):
    return sorted({r[0] for r in c.execute("select assegnatario from assegnatari")} | {r[0] for r in c.execute("select assegnatario from interni2")})


def riepilogo_costi(c):
    """Costo per documento (bimestre/mese) con la somma delle linee e la parte non attribuita a un numero."""
    out = []
    for d in c.execute("select * from documenti order by periodo_dal desc, operatore"):
        s = c.execute("select coalesce(sum(costo),0), count(*) from linee where operatore=? and documento=?", (d["operatore"], d["documento"])).fetchone()
        out.append({"operatore": d["operatore"], "documento": d["documento"], "dal": d["periodo_dal"], "al": d["periodo_al"], "totale_fattura": d["totale"],
                    "somma_linee": round(s[0], 2), "linee": s[1]})
    return out


def persone(c):
    """Per ogni assegnatario: i suoi numeri e, periodo per periodo, costo, minuti, chiamate, SMS e dati (Vodafone).
    Le fatture Vodafone sono bimestrali: i valori sono del periodo di fatturazione, non del singolo mese."""
    per = {}
    for s in schede(c):
        if s["tipo"] == "fisso" or not s["assegnatario"]:
            continue
        p = per.setdefault(s["assegnatario"], {"nome": s["assegnatario"], "numeri": [], "periodi": {}})
        p["numeri"].append({"numero": s["numero"], "operatore": s["operatore"], "piano": s["piano"], "attiva": s["attiva"]})
        for r in s["storico"]:
            if s["operatore"] != "vodafone":
                continue
            q = p["periodi"].setdefault(r["dal"], {"dal": r["dal"], "costo": 0.0, "minuti": 0, "chiamate": 0, "sms": 0, "dati_mb": 0})
            q["costo"] += r["costo"] or 0
            q["minuti"] += r["minuti"]; q["chiamate"] += r["chiamate"] or 0; q["sms"] += r["sms"] or 0; q["dati_mb"] += r["dati_mb"] or 0
    out = []
    for p in per.values():
        ps = sorted(p["periodi"].values(), key=lambda x: x["dal"])
        cost_iliad = sum(s["costo_totale"] for s in schede(c) if s["assegnatario"] == p["nome"] and s["operatore"] == "iliad")
        p["periodi"] = ps
        p["costo_totale"] = round(sum(x["costo"] for x in ps) + cost_iliad, 2)
        out.append(p)
    return sorted(out, key=lambda p: p["nome"].lower())
