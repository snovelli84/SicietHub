"""Genera dist/index.html: pagina unica, tutto incorporato (dati, grafici, esportazione Excel).
Nessun servizio esterno: si apre anche con doppio clic (file://) o da una cartella di rete."""
import base64, importlib.util, json, os, re, sys
from collections import defaultdict
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
from pipeline import icem  # noqa: E402
_spec = importlib.util.spec_from_file_location("veste", RADICE.parent / "design/aziende.py")
VESTE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VESTE)


def _mese(d):
    return d[:7]


def _aggiornato_al(inp):
    for f in sorted(inp.glob("*")):
        m = re.search(r"(\d{2})_(\d{2})_(\d{2})", f.name)
        if m:
            return date(2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)))
    mt = max((f.stat().st_mtime for f in inp.glob("*") if f.is_file()), default=None)
    return date.fromtimestamp(mt) if mt else date.today()


def serie_mensile(commesse, oggi, mesi_default):
    """Passato: fatturato registrato sugli ordini per mese (data consegna/ordine della riga).
    Futuro: residuo delle commesse aperte distribuito in parti uguali dal mese corrente
    al mese dell'ultima consegna prevista (altrimenti 'mesi_default' mesi) - È UNA STIMA."""
    passato = defaultdict(float)
    mese_oggi = oggi.strftime("%Y-%m")
    for c in commesse:
        for d, v in c.get("fatt_righe", []):
            if d and _mese(d) <= mese_oggi:
                passato[_mese(d)] += v
    futuro = defaultdict(float)
    for c in commesse:
        if c["stato"] != "Aperta" or not c["residuo"] or c["residuo"] <= 0:
            continue
        y, m = oggi.year, oggi.month
        n = mesi_default
        u = c.get("ultima_attivita")
        if u and _mese(u) > mese_oggi:
            n = max(1, (int(u[:4]) - y) * 12 + int(u[5:7]) - m + 1)
        for i in range(n):
            mm = (m - 1 + i)
            futuro[f"{y + mm // 12}-{mm % 12 + 1:02d}"] += c["residuo"] / n
    return dict(passato={k: round(v, 2) for k, v in sorted(passato.items())},
                futuro={k: round(v, 2) for k, v in sorted(futuro.items())}, mese_oggi=mese_oggi)


ITER = 600_000


def cifra(testo, password, comprimi=False):
    import gzip
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    chiave = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(password.encode())
    dati = testo.encode("utf-8")
    if comprimi:
        dati = gzip.compress(dati, 6)
    ct = AESGCM(chiave).encrypt(iv, dati, None)
    b = lambda x: base64.b64encode(x).decode()
    return dict(salt=b(salt), iv=b(iv), iter=ITER, dati=b(ct), compresso=bool(comprimi))


def _versione(avanza=True):
    """Numero di versione: major.minor da config/versione.json, build incrementale a ogni generazione."""
    from datetime import datetime
    f = RADICE / "config/versione.json"
    v = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"major": 1, "minor": 0, "build": 0}
    v["build"] += avanza
    if avanza:
        f.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8")
    return f"{v['major']}.{v['minor']}.{v['build']} · generata il {datetime.now().strftime('%d/%m/%Y %H:%M')}"


def main(pubblica=True, azienda="siciet"):
    di_icem = azienda == "icem"
    cartella_dati = RADICE / "data/icem" if di_icem else RADICE / "data"
    uscita = RADICE / "dist/icem" if di_icem else RADICE / "dist"
    cfg = json.load(open(RADICE / "config/soglie.json", encoding="utf-8"))
    if di_icem:
        cfg, pubblica = icem.configura(cfg), False
    d = json.load(open(cartella_dati / "commesse.json", encoding="utf-8"))
    rec = json.load(open(cartella_dati / "riconciliazione.json", encoding="utf-8"))
    sql = d.get("modalita") == "sql"
    if sql:      # dati estratti direttamente da Mago (sql_aggiorna.py)
        agg = date.fromisoformat(d["estratto_il"][:10])
        rec_sint = dict(modalita="sql", verifiche=rec["verifiche"], estratto_il=d["estratto_il"], freschezza=rec.get("freschezza"))
    else:
        agg = _aggiornato_al(RADICE / "input")
        rec_sint = dict(
            prospetti_ok=sum(1 for x in rec["prospetti"] if x["ok"]), prospetti_tot=len(rec["prospetti"]),
            prospetti_diff=[x for x in rec["prospetti"] if not x["ok"]],
            ordini_diff=rec["ordini"]["differenze"], ordini_senza_importi=len(rec["ordini"]["avvisi"]),
            ordini_totali=rec["ordini"]["n_totali"], v6=rec["v6"],
            capi_senza_prospetto=rec.get("capi_senza_prospetto", []), responsabili=rec.get("responsabili"))
    oggi = agg
    commesse = d["commesse"]
    dati = dict(aggiornato_al=agg.strftime("%d/%m/%Y"), oggi=oggi.isoformat(), soglie=cfg, commesse=commesse,
                riconciliazione=rec_sint, escluse={k: len(v) for k, v in d.get("escluse", {}).items()},
                fatturato_tipologie=d.get("fatturato_tipologie"))
    ver = _versione(avanza=not di_icem)
    dati["versione"] = ver
    ov = {k: v for k, v in json.load(open(RADICE / "config/override.json", encoding="utf-8")).items() if not k.startswith("_")}
    dati["override"] = {} if di_icem else ov
    sorgenti = None if sql else json.load(open(RADICE / "data/sorgenti.json", encoding="utf-8"))
    from datetime import datetime as _dt
    payload = dict(dati=dati, sorgenti=sorgenti, generato=_dt.now().isoformat(timespec="seconds"))
    web = RADICE / "web"
    html = (web / "template.html").read_text(encoding="utf-8")
    js = lambda f: (web / "lib" / f).read_text(encoding="utf-8").replace("</script", "<\\/script")
    logo = web / "logo"
    svg = (logo / "scritta.svg").read_text(encoding="utf-8").replace(' role="img" aria-label="Commesse"', ' aria-hidden="true" focusable="false"')
    fav = base64.b64encode((logo / "favicon-32.png").read_bytes()).decode()
    if di_icem:
        html = icem.vesti(html, RADICE.parent / "design")
    html = (html.replace("__LOGO_MARK__", (logo / "mark_120.b64").read_text().strip())
            .replace("__LOGO_SVG_GATE__", svg.replace('id="g"', 'id="gg"').replace("url(#g)", "url(#gg)"))
            .replace("__LOGO_SVG__", svg).replace("__FAVICON__", fav))

    def pagina(blocco):
        return (html.replace("__VERSIONE__", ver).replace("/*CHART*/", js("chart.umd.js")).replace("/*XLSX*/", js("xlsx.mini.min.js"))
                .replace("/*MOTORE*/", (web / "js" / "motore.js").read_text(encoding="utf-8").replace("</script", "<\\/script"))
                .replace("/*DATI*/", blocco.replace("</", "<\\/")))
    raw = json.dumps(payload, ensure_ascii=False)
    # il selettore SICIET / ICEM sta solo nella pagina locale, non in quella pubblicata
    out = VESTE.vesti_commesse(pagina("const DATI_CHIARI = " + raw + ";"), azienda)
    uscita.mkdir(parents=True, exist_ok=True)
    (uscita / "index.html").write_text(out, encoding="utf-8")
    print(f"{uscita.relative_to(RADICE)}/index.html generato ({len(out)//1024} KB), dati aggiornati al {dati['aggiornato_al']}")
    # Versione per il sito pubblico: dati cifrati (AES-256-GCM, chiave da password con PBKDF2)
    pw = os.environ.get("SICIET_DASHBOARD_PASSWORD") or (
        (RADICE / "config/password.txt").read_text(encoding="utf-8").strip() if (RADICE / "config/password.txt").exists() else "")
    cartella = cfg.get("pubblicazione", {}).get("cartella")
    if not pubblica:
        print("Versione pubblica non generata (usa --pubblica per generarla).")
    elif pw and cartella:
        dest = (RADICE / cartella).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "index.html").write_text(pagina("const DATI_CIFRATI = " + json.dumps(cifra(raw, pw, comprimi=True)) + ";"), encoding="utf-8")
        (dest / "lib").mkdir(exist_ok=True)
        for f in ("pdf.min.mjs", "pdf.worker.min.mjs"):
            (dest / "lib" / f).write_bytes((web / "lib" / f).read_bytes())
        print(f"Versione protetta da password scritta in {dest / 'index.html'}")
    elif cartella:
        print("Password non impostata (config/password.txt o SICIET_DASHBOARD_PASSWORD): versione pubblica NON generata.")


if __name__ == "__main__":
    main()
