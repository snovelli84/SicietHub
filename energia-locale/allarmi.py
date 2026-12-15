"""Avvisi mail sugli allarmi del telecontrollo (PCWin): stazione 001-TLC Giannutri, «Guasto Trasmissione».
Il Sofrel/PCWin non riesce a spedire posta (SMTP AUTH e TLS legacy bloccati in Microsoft 365): legge il Mac mini il giornale
degli allarmi (BD/AAAA/M/JOURNAUX.mdb, sola lettura su una copia) e manda lui le mail dal relay M365.
- allarme aperto da almeno SOGLIA_MIN minuti -> mail «guasto»; ogni PROMEMORIA_ORE ore ancora aperto -> promemoria;
- allarme rientrato dopo che era stato avvisato -> mail «risolto» con la durata; episodi più brevi della soglia: niente mail.
Parte da cartella condivisa montata da sola; stato in data/allarmi_stato.json; registro in data/allarmi_registro.jsonl."""
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent / "design"))
import posta                                                     # noqa: E402

BD = Path("/Volumes/BD")
URL_SMB = "smb://telecontrollo@192.168.1.19/BD"                  # password nel Portachiavi
STAZIONE, INFO = 262271, 198490
NOME_STAZIONE = "001-TLC Giannutri"
DESTINATARI = ["giuseppe.pennisi@siciet.it", "simone.novelli@siciet.it"]
SOGLIA_MIN = 5
PROMEMORIA_ORE = 6
STATO = QUI / "data" / "allarmi_stato.json"
REGISTRO = QUI / "data" / "allarmi_registro.jsonl"
FMT = "%Y-%m-%d %H:%M:%S"


def monta():
    if BD.is_dir() and any(BD.iterdir()):
        return True
    subprocess.run(["osascript", "-e", f'mount volume "{URL_SMB}"'], capture_output=True, timeout=60)
    return BD.is_dir()


def _mesi(adesso):
    primo = adesso.replace(day=1)
    prec = primo - timedelta(days=1)
    return [(prec.year, prec.month), (adesso.year, adesso.month)]


def leggi_giornali(adesso):
    """-> (eventi [(info, datetime, tipo)], chiamate). Eventi in ORDINE DI SCRITTURA (mese, CLE_ALARME), non di orario: l'orologio del PC
    di telecontrollo è stato corretto il 14/12 e le righe più recenti hanno orari più vecchi di altre scritte prima."""
    from access_parser import AccessParser
    eventi, chiamate = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for ordine, (a, m) in enumerate(_mesi(adesso)):
            f = BD / str(a) / str(m) / "JOURNAUX.mdb"
            if not f.is_file():
                continue
            c = Path(tmp) / f"J{a}{m}.mdb"
            shutil.copyfile(f, c)
            db = AccessParser(str(c))
            d = db.parse_table("JOURNAL_ALARME")
            for i in range(len(d.get("DATE_ALARME", []))):
                if d["STATION_ALARME"][i] == STAZIONE:
                    eventi.append((ordine, int(d["CLE_ALARME"][i]), int(d["INFO_ALARME"][i]),
                                   datetime.strptime(d["DATE_ALARME"][i], FMT), int(d["TYPE_ALARME"][i])))
            d = db.parse_table("JOURNAL_APPEL")
            for i in range(len(d.get("DEBUT_APPEL", []))):
                if d["STATION_APPEL"][i] == STAZIONE:
                    chiamate.append((datetime.strptime(d["DEBUT_APPEL"][i], FMT), datetime.strptime(d["FIN_APPEL"][i], FMT),
                                     int(d["RESULTAT_APPEL"][i])))
    return [(inf, t, tipo) for _, _, inf, t, tipo in sorted(eventi)], sorted(chiamate)


def episodi(eventi):
    """-> [{info, inizio, fine|None}] accoppiando «scatta» (1) e «rientra» (2) per ciascuna informazione, in ordine di scrittura."""
    out, aperti = [], {}
    for inf, t, tipo in eventi:
        if tipo == 1 and inf not in aperti:
            aperti[inf] = t
        elif tipo == 2 and inf in aperti:
            out.append(dict(info=inf, inizio=aperti.pop(inf), fine=t))
    out += [dict(info=inf, inizio=t, fine=None) for inf, t in aperti.items()]
    return out


def durata(a, b):
    m = int((b - a).total_seconds() // 60)
    g, resto = divmod(m, 1440)
    h, mi = divmod(resto, 60)
    return " ".join(x for x in (f"{g} giorni" if g else "", f"{h} ore" if h else "", f"{mi} minuti" if mi or not (g or h) else "") if x)


def configurazione():
    """data/allarmi_config.json (modificabile): {"<codice info>": {"nome": ..., "soglia_min": ...}}; si completa man mano che si scoprono gli allarmi."""
    f = QUI / "data" / "allarmi_config.json"
    base = {str(INFO): dict(nome="Guasto Trasmissione", soglia_min=SOGLIA_MIN)}
    if f.exists():
        base.update(json.loads(f.read_text(encoding="utf-8")))
    return base


def nome_info(inf):
    return configurazione().get(str(inf), {}).get("nome") or f"Allarme n. {inf} (nome da definire)"


def soglia(inf):
    return float(configurazione().get(str(inf), {}).get("soglia_min", SOGLIA_MIN))


def _chiamate_vicine(chiamate, inizio, fine):
    return [c for c in chiamate if inizio - timedelta(minutes=3) <= c[0] <= (fine or datetime.max)]


def testo(tipo, ep, adesso, chiamate):
    """Testo standard, come le colonne di PCWin: Stazione, Informazione, Stato (Allarme / Regolare)."""
    ini, fine = ep["inizio"], ep["fine"]
    vis = ep.get("visto") or ini
    nome = nome_info(ep["info"])
    stato = "Regolare" if tipo == "risolto" else "Allarme"
    oggetto = f"{NOME_STAZIONE} - {nome} - {stato}"
    quando = fine if tipo == "risolto" else ini
    righe = [f"Stazione: {NOME_STAZIONE}", f"Informazione: {nome}", f"Stato: {stato}", f"Data e ora: {quando:%d/%m/%Y %H:%M:%S}"]
    if tipo == "risolto" and fine:
        righe.append(f"Durata: {durata(ini, fine)} (dal {ini:%d/%m/%Y %H:%M:%S})")
    elif tipo == "promemoria":
        righe.append(f"Ancora in allarme da almeno {durata(vis, adesso)} (promemoria)")
    else:
        righe.append(f"In allarme da circa {durata(vis, adesso)}")
    cc = _chiamate_vicine(chiamate, ini, fine)
    falliti = [c for c in cc if c[2] != -127]
    if ep["info"] == INFO and falliti and tipo != "risolto":
        righe.append(f"Chiamate senza risposta: {len(falliti)}, ultima alle {max(c[0] for c in falliti):%H:%M:%S}")
    corpo = "\n".join(righe) + "\n\nMessaggio automatico (SICIET Telecontrollo): giornale degli allarmi di PCWin, orari del telecontrollo."
    return oggetto, corpo


def _stato():
    if STATO.exists():
        return json.loads(STATO.read_text(encoding="utf-8"))
    return None


def _log(**kw):
    with REGISTRO.open("a", encoding="utf-8") as f:
        f.write(json.dumps(dict(quando=datetime.now().isoformat(timespec="seconds"), **kw), ensure_ascii=False) + "\n")


def invia(tipo, ep, adesso, chiamate, destinatari):
    oggetto, corpo = testo(tipo, ep, adesso, chiamate)
    ok, esito = posta.invia("telecontrollo", destinatari, oggetto, corpo)
    _log(tipo=tipo, info=ep["info"], inizio=ep["inizio"].strftime(FMT), ok=ok, esito=esito, a=destinatari)
    return ok


def giro(adesso=None, destinatari=None, secco=False):
    adesso = adesso or datetime.now()
    destinatari = destinatari or DESTINATARI
    if not monta():
        raise RuntimeError("cartella BD non raggiungibile")
    eventi, chiamate = leggi_giornali(adesso)
    eps = episodi(eventi)
    st = _stato()
    primo_giro = st is None
    st = st or {"episodi": {}}
    inviati = []
    for ep in eps:
        k = ep["inizio"].strftime(FMT) if ep["info"] == INFO else f'{ep["info"]}|{ep["inizio"]:%Y-%m-%d %H:%M:%S}'
        e = st["episodi"].setdefault(k, {})
        if primo_giro and ep["fine"] is not None:               # storico: non si manda nulla per il passato
            e["ignorato"] = True
            continue
        if e.get("ignorato"):
            continue
        if ep["fine"] is None:
            e.setdefault("visto", adesso.strftime(FMT))
            ep["visto"] = datetime.strptime(e["visto"], FMT)
            if ep["inizio"] <= adesso:                          # orario del PC plausibile: vale se più vecchio
                ep["visto"] = min(ep["visto"], ep["inizio"])
            eta = (adesso - ep["visto"]) / timedelta(minutes=1)
            if eta >= soglia(ep["info"]) and not e.get("guasto"):
                if not secco and invia("guasto", ep, adesso, chiamate, destinatari):
                    e["guasto"] = adesso.strftime(FMT); e["promemoria"] = adesso.strftime(FMT)
                inviati.append(("guasto", k))
            elif e.get("promemoria") and adesso - datetime.strptime(e["promemoria"], FMT) >= timedelta(hours=PROMEMORIA_ORE):
                if not secco and invia("promemoria", ep, adesso, chiamate, destinatari):
                    e["promemoria"] = adesso.strftime(FMT)
                inviati.append(("promemoria", k))
        else:
            eta = 0
            if e.get("guasto") and not e.get("risolto"):
                if not secco and invia("risolto", ep, adesso, chiamate, destinatari):
                    e["risolto"] = adesso.strftime(FMT)
                inviati.append(("risolto", k))
            elif not e.get("guasto") and (ep["fine"] - ep["inizio"]) / timedelta(minutes=1) >= soglia(ep["info"]) and not e.get("risolto"):
                # episodio lungo finito tra due giri (es. giro saltato): una sola mail «risolto»
                if not secco and invia("risolto", ep, adesso, chiamate, destinatari):
                    e["risolto"] = adesso.strftime(FMT)
                inviati.append(("risolto", k))
            else:
                e.setdefault("breve", True)
    st["ultimo_giro"] = adesso.strftime(FMT)
    st["aperti"] = [f'{e["info"]}: {e["inizio"]:%Y-%m-%d %H:%M:%S}' for e in eps if e["fine"] is None]
    if not secco:
        STATO.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    return dict(episodi=len(eps), aperti=st["aperti"], inviati=inviati, primo_giro=primo_giro)


if __name__ == "__main__":
    try:
        if "--prova" in sys.argv:
            # mail di prova SOLO a Simone, costruita con l'episodio vero del 06/12/2026 (non tocca lo stato)
            ev, ch = leggi_giornali(datetime(2026, 12, 14, 12, 0)) if monta() else ([], [])
            ep = next(e for e in episodi(ev) if e["inizio"] == datetime(2026, 12, 6, 10, 16, 5))
            for tipo in ("guasto", "risolto"):
                print(tipo, invia(tipo, ep, datetime(2026, 12, 6, 10, 21, 5), ch, ["simone.novelli@siciet.it"]))
        else:
            print(json.dumps(giro(secco="--secco" in sys.argv), ensure_ascii=False, default=str))
    except Exception as e:                                       # noqa: BLE001
        _log(errore=f"{type(e).__name__}: {e}")
        print("ERRORE", type(e).__name__, e)
        sys.exit(1)
