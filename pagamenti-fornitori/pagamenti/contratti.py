"""Contratti di subappalto e affidamento (sola lettura): registro Excel + cartelle sul disco esterno.

Fonti: `Registro contratti.xls` (anno, progressivo, commessa, azienda, n. ordine, tipo, data, copia firmata) e le cartelle per anno
(«04-25_ ALBANESI SRL S1878», «09_26 SICIET to MONTESI»…) con i file. L'abbinamento al fornitore è per nome (Mago non ha il codice del
contratto). Nulla viene scritto sul disco; se non è collegato si risponde «non disponibile»."""
import json
import re
import time
import unicodedata
from datetime import date
from pathlib import Path

from pagamenti import aziende

RADICE = Path(__file__).resolve().parent.parent
CFG = json.loads((RADICE / "config/predefinite.json").read_text(encoding="utf-8"))["subappalto"].get("contratti", {})
CARTELLA = Path(CFG.get("cartella", ""))
_cache = {"t": 0, "dati": None}
SCARTA = {"thumbs.db"}
STOP = {"SRL", "SRLS", "SPA", "SAS", "SNC", "SOC", "SOCIETA", "COOPERATIVA", "DI", "DEI", "DEL", "DELLA", "UNIPERSONALE", "SEMPLIFICATA", "SEMPLIFICAT", "A", "RL", "E", "LA", "IL"}


GENERICHE = {"IMPIANTI", "IMPIANTO", "COSTRUZIONI", "SERVIZI", "GROUP", "ITALIA", "SOLUTION", "SOLUTIONS", "ENERGIA", "SISTEMI", "MONTAGGI", "TECNOLOGIE", "EDILIZIA", "SERVICE"}


def normalizza(nome):
    s = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().upper()
    s = re.sub(r"[.\-’'`]", "", s)
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    return [t for t in s.split() if t not in STOP]


def _varianti_nome(nome):
    """Il nome intero, senza il titolare dopo «di» («S-IMPIANTI di Scrima Salvatore») e ogni parte separata da « - » («IDRO TERMICA… - ITM S.R.L.»)."""
    nome = nome or ""
    out = [nome, re.split(r"\s+di\s+", nome, maxsplit=1, flags=re.I)[0]]
    out += [p.strip() for p in nome.split(" - ") if p.strip()]
    return out


def _stesso(a, b):
    x, y = normalizza(a), normalizza(b)
    if not x or not y:
        return False
    sx, sy = set(x), set(y)
    if sx == sy:
        return True
    piccolo, grande, gl = (sx, sy, y) if len(sx) <= len(sy) else (sy, sx, x)
    pl = x if len(sx) <= len(sy) else y
    if not (piccolo <= grande and pl[0] == gl[0]):
        return False
    return len(piccolo) > 1 or (grande - piccolo) <= GENERICHE      # «MONTESI» = «MONTESI IMPIANTI», ma «ALBANESI SRL» ≠ «ALBANESI ALVARO»


def stesso_fornitore(a, b):
    """Il nome del registro e quello di Mago indicano la stessa impresa? (parole significative, stessa prima parola; anche col titolare o un alias)"""
    return any(_stesso(x, y) for x in _varianti_nome(a) for y in _varianti_nome(b))


def _prog(p):
    p = str(p).strip().upper().replace(".0", "") if not isinstance(p, float) else str(int(p))
    m = re.fullmatch(r"0*(\d+)(?:\.([A-Z]))?", p)
    return f"{int(m[1]):02d}" + (f".{m[2]}" if m and m[2] else "") if m else p


def _chiave(anno, prog):
    return f"{prog}/{anno}"


def _registro():
    import xlrd
    f = CARTELLA / CFG.get("registro", "Registro contratti.xls")
    if not f.is_file():
        return {}
    s = xlrd.open_workbook(f).sheet_by_index(0)
    out = {}
    for r in range(1, s.nrows):
        v = [s.cell_value(r, c) for c in range(11)]
        anno = str(v[0]).replace(".0", "").strip()
        if not re.fullmatch(r"\d{2}", anno) or not str(v[1]).strip():
            continue                                   # righe vuote o rimasugli (es. «13 | 0072»)
        data = None
        if isinstance(v[6], float) and v[6] > 40000:
            data = xlrd.xldate_as_datetime(v[6], 0).date().isoformat()
        prog = _prog(v[1])
        out[_chiave(anno, prog)] = dict(id=_chiave(anno, prog), anno=int("20" + anno), commessa=str(v[2]).strip(), azienda=str(v[3]).strip(), ordine=str(v[4]).strip(),
                                        tipo=str(v[5]).strip(), data=data, compilatore=str(v[7]).strip(), note=str(v[8]).strip(),
                                        firmata_registro=str(v[9]).strip().upper() == "OK", in_commessa=str(v[10]).strip().upper() == "OK")
    return out


def _cartelle():
    """{chiave: dict(cartella, file[])} dalle cartelle per anno."""
    out = {}
    for anno in sorted(p for p in CARTELLA.iterdir() if p.is_dir() and re.fullmatch(r"20\d{2}", p.name)):
        for c in anno.iterdir():
            if not c.is_dir():
                continue
            m = re.match(r"^(\d{1,2}(?:\.[A-Za-z])?)\s*[-_ ]\s*(\d{2})(?!\d)", c.name)
            if not m:
                continue
            chiave = _chiave(m[2], _prog(m[1]))
            file = []
            for f in sorted(c.rglob("*")):
                if f.is_file() and f.name.lower() not in SCARTA and not f.name.startswith("~") and f.suffix.lower() not in (".lnk", ".txt"):
                    n = f.name.lower()
                    firmato = "firmato" in n or n.endswith(".p7m") or "signed" in n
                    bozza = "bozza" in n
                    file.append(dict(path=str(f.relative_to(CARTELLA)), nome=f.name, estensione=f.suffix.lower(), firmato=firmato, bozza=bozza, byte=f.stat().st_size,
                                     modificato=date.fromtimestamp(f.stat().st_mtime).isoformat()))
            out[chiave] = dict(cartella=c.name, file=file)
    return out


def _migliore(file):
    """Il file da aprire: firmato (PDF/P7M) > PDF > altri; le bozze per ultime."""
    def punti(f):
        return (f["firmato"] and f["estensione"] in (".pdf", ".p7m"), f["estensione"] == ".pdf" and not f["bozza"], f["estensione"] in (".pdf", ".p7m"), not f["bozza"], f["modificato"])
    return max(file, key=punti) if file else None


def carica(max_eta=60):
    """-> dict(disponibile, contratti[], non_registrati[]); in cache per 60 secondi."""
    if _cache["dati"] and time.time() - _cache["t"] < max_eta:
        return _cache["dati"]
    try:
        if not CARTELLA.is_dir():
            return dict(disponibile=False, contratti=[], motivo="disco dei contratti non collegato")
        reg, car = _registro(), _cartelle()
    except OSError as e:                                  # disco scollegato o accesso negato da macOS
        return dict(disponibile=False, contratti=[], motivo=f"disco dei contratti non leggibile ({e.strerror})")
    contratti = []
    for k in sorted(set(reg) | set(car), key=lambda k: (k.split("/")[1], k.split("/")[0])):
        r = reg.get(k)
        c = car.get(k)
        file = c["file"] if c else []
        best = _migliore(file)
        firmato = bool(best and best["firmato"]) or bool(r and r["firmata_registro"])
        stato = "firmato" if firmato else "bozza" if file else "senza_file"
        nome_cart = c["cartella"] if c else ""
        azienda = (r or {}).get("azienda") or re.sub(r"^\d+(?:\.[A-Za-z])?\s*[-_ ]\s*\d{2}\s*[_ ]*(?:SICIET to|ICEM to)?\s*", "", nome_cart, flags=re.I)
        azienda = re.sub(r"\s+S\d{4}$", "", azienda).strip(" _()")
        contratti.append(dict(id=k, anno=(r or {}).get("anno") or 2000 + int(k.split("/")[1]), commessa=(r or {}).get("commessa", ""), azienda=azienda,
                              ordine=(r or {}).get("ordine", ""), tipo=(r or {}).get("tipo", ""), data=(r or {}).get("data"), compilatore=(r or {}).get("compilatore", ""),
                              note=(r or {}).get("note", ""), in_registro=bool(r), cartella=nome_cart, stato=stato,
                              file=[dict(f, principale=(f is best)) for f in file]))
    dati = dict(disponibile=True, contratti=contratti)
    _cache.update(t=time.time(), dati=dati)
    return dati


def per_fornitore(nome_fornitore, dati=None):
    dati = dati or carica()
    return [c for c in dati.get("contratti", []) if c["azienda"] and stesso_fornitore(c["azienda"], nome_fornitore)]


def percorso_file(rel):
    """Percorso assoluto di un file di contratto, solo se sta davvero sotto la cartella dei contratti."""
    f = (CARTELLA / rel).resolve()
    return f if CARTELLA.resolve() in f.parents and f.is_file() else None


def _num_ordine(s):
    m = re.search(r"(\d{2})\s*[/_-]\s*0*(\d{1,5})", s or "")
    return f"{m[1]}/{int(m[2]):05d}" if m else None


def pdf_ordini():
    """{numero ordine «25/00947»: percorso relativo} dai PDF in `Ordini fornitori/`."""
    out = {}
    try:
        for f in (CARTELLA / "Ordini fornitori").iterdir():
            n = _num_ordine(f.stem)
            if n and f.is_file() and f.suffix.lower() == ".pdf":
                out[n] = str(f.relative_to(CARTELLA))
    except OSError:
        pass
    return out


def abbina_ordini(ordini, contratti):
    """Per ogni ordine di Mago del fornitore: contratto indicato nel registro (n. ordine), oppure probabile (stessa commessa), oppure nessuno.
    -> (ordini con 'contratto', contratti il cui ordine non risulta tra quelli fatturati)."""
    pdf = pdf_ordini()
    per_ordine = {}
    for c in contratti:
        n = _num_ordine(c.get("ordine"))
        if n:
            per_ordine.setdefault(n, []).append(c)
    agg = {}
    for o in ordini:                                   # un ordine = una riga, con tutte le sue commesse (le righe senza commessa non contano)
        x = agg.setdefault(o["numero"], dict(numero=o["numero"], commesse=[], fatturato=0.0, fatture=0, primo=o["primo"], ultimo=o["ultimo"]))
        if o["commessa"] and o["commessa"] not in x["commesse"]:
            x["commesse"].append(o["commessa"])
        x["fatturato"] = round(x["fatturato"] + (o["fatturato"] or 0), 2)
        x["fatture"] = max(x["fatture"], o["fatture"])
        x["primo"], x["ultimo"] = min(x["primo"] or "9", o["primo"] or "9"), max(x["ultimo"] or "", o["ultimo"] or "")
    ordini = sorted(agg.values(), key=lambda x: x["ultimo"] or "", reverse=True)
    base = lambda c: re.sub(r"V\d+$", "", c or "")     # S1825V02 = variante di S1825
    visti, out = set(), []
    for o in ordini:
        n = _num_ordine(o["numero"]) or o["numero"]
        esatti = per_ordine.get(n)
        basi = {base(c) for c in o["commesse"]}
        comm = [c for c in contratti if c["commessa"] and base(c["commessa"]) in basi and c["stato"] != "senza_file"]
        if esatti:
            visti.add(n)
            ab = dict(tipo="indicato", contratti=[c["id"] for c in esatti])
        elif comm:
            ab = dict(tipo="probabile", contratti=[c["id"] for c in comm])
        else:
            ab = dict(tipo="nessuno", contratti=[])
        out.append(dict(o, contratto=ab, pdf=pdf.get(n)))
    senza = [c["id"] for c in contratti if _num_ordine(c.get("ordine")) and _num_ordine(c["ordine"]) not in visti]
    return out, senza


def valido(c, oggi=None, mesi=None):
    """Contratto firmato e non scaduto. Il registro non ha una data di fine: vale se firmato e datato (o dell'anno) entro `validita_mesi` (24)."""
    if c["stato"] != "firmato":
        return False
    mesi = mesi or CFG.get("validita_mesi", 24)
    oggi = oggi or date.today()
    d = date.fromisoformat(c["data"]) if c.get("data") else date(c["anno"], 12, 31)
    limite = date(oggi.year - mesi // 12, oggi.month, 1) if mesi % 12 == 0 else None
    if limite is None:
        m = oggi.year * 12 + oggi.month - 1 - mesi
        limite = date(m // 12, m % 12 + 1, 1)
    return d >= limite


def fornitori_con_contratto(anagrafica, dati=None, oggi=None):
    """{piva: dict(nome, contratti[id])} per i fornitori di Mago con almeno un contratto valido, + contratti validi senza un fornitore univoco in Mago."""
    dati = dati or carica()
    out, orfani = {}, []
    for c in dati.get("contratti", []):
        if not c["azienda"] or not valido(c, oggi):
            continue
        trovati = {p: n for p, n in anagrafica if stesso_fornitore(c["azienda"], n)}
        if len(trovati) != 1:
            orfani.append(dict(id=c["id"], azienda=c["azienda"], candidati=len(trovati)))
            continue
        piva, nome = next(iter(trovati.items()))
        out.setdefault(piva, dict(nome=nome, contratti=[]))["contratti"].append(c["id"])
    return out, orfani


def contratto_fattura(f, contratti):
    """Il contratto a cui si riferisce la fattura `f` (di un fornitore con questi `contratti`): per numero d'ordine citato nelle righe (indicato),
    altrimenti per commessa (probabile). -> dict(tipo, contratti[], ordini[])."""
    ordini = [o["numero"] for o in f.get("ordini") or []]
    num = {_num_ordine(n) for n in ordini}
    esatti = [c for c in contratti if _num_ordine(c.get("ordine")) in num and _num_ordine(c.get("ordine"))]
    if esatti:
        return dict(tipo="indicato", contratti=esatti, ordini=ordini)
    codici = set()
    for q in f.get("commesse") or []:
        codici.add(q["commessa"])
        codici.update(q.get("varianti") or [])
    basi = {re.sub(r"V\d+$", "", c) for c in codici if c}
    prob = [c for c in contratti if c["commessa"] and re.sub(r"V\d+$", "", c["commessa"]) in basi and c["stato"] != "senza_file"]
    return dict(tipo="probabile" if prob else "nessuno", contratti=prob, ordini=ordini)
