"""Estrae i dati direttamente da Mago4 (SQL Server, sola lettura) e rigenera la dashboard.

Uso:   python3 sql_aggiorna.py              estrae, controlla, rigenera dist/index.html (SICIET) e dist/icem/ (ICEM)
       python3 sql_aggiorna.py --verifica   estrae e stampa SOLO i controlli sui valori noti
Credenziali: variabile SICIET_SQL_PASSWORD oppure Portachiavi di macOS (vedi README)."""
import json, sys
from datetime import datetime
from pathlib import Path

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R))
from pipeline import sorgente_sql, genera, esporta_ia, icem  # noqa: E402


def main(argv, azienda="siciet"):
    di_icem = azienda == "icem"
    dati = R / "data/icem" if di_icem else R / "data"
    cfg = json.load(open(R / "config/soglie.json", encoding="utf-8"))
    sql_cfg = R / "config/sql.json"
    if sql_cfg.exists():                      # impostazioni locali (server, database, utente), non versionate
        cfg["sql"].update(json.load(open(sql_cfg, encoding="utf-8")))
    if di_icem:
        cfg = icem.configura(cfg)
    ov = {} if di_icem else {k: v for k, v in json.load(open(R / "config/override.json", encoding="utf-8")).items() if not k.startswith("_")}
    f_att = R / "config/verifica_sql.local.json"      # valori veri di riferimento: file locale, non versionato
    if di_icem:
        f_att = dati / "nessuna-verifica.json"                # nessun valore di riferimento per ICEM
    attesi = json.load(open(f_att, encoding="utf-8")) if f_att.exists() else {}

    conn = sorgente_sql.connetti(cfg["sql"])
    try:
        raw = sorgente_sql.leggi(conn, cfg)
        if di_icem:
            raw["responsabili"] = icem.nomi_capi(conn, raw["responsabili"])
    finally:
        conn.close()
    commesse, escluse = sorgente_sql.costruisci(raw, cfg, ov)
    fre = sorgente_sql.freschezza(raw, cfg)
    ft = sorgente_sql.fatturato_tipologie(raw, cfg, commesse)
    n_nonall = sum(1 for c in commesse if "riepilogo_non_allineato" in c["anomalie"])
    print(f"Riepilogo ricalcolato il {fre['ricalcolo_il']} ({fre['ritardo_ore']} ore fa): {fre['stato'].upper()}"
          + (f"; documenti più recenti: {', '.join(fre['documenti_dopo_ricalcolo'])}" if fre["documenti_dopo_ricalcolo"] else "")
          + f"; commesse con ore non allineate: {n_nonall}"
          + ("" if fre["lettura_coerente"] else "; ATTENZIONE: il riepilogo è cambiato durante la lettura"))
    ver = sorgente_sql.verifica(commesse, attesi)
    ok = sum(1 for v in ver if v["ok"])
    print(f"{len(commesse)} commesse; controlli sui valori noti: {ok}/{len(ver)} corretti")
    for v in ver:
        print(("  AGG  " if v.get("aggiornato") else "  OK   " if v["ok"] else "  DIFF ") + f"{v['commessa']} {v['voce']:14s} atteso {v['atteso']:>15,.2f}  ottenuto "
              + (f"{v['ottenuto']:>15,.2f}" if v["ottenuto"] is not None else "          (assente)"))
    n_agg = sum(1 for v in ver if v.get("aggiornato"))
    if n_agg:
        print(f"  ({n_agg} valori di commesse aperte cambiati in Mago: riferimento aggiornato automaticamente)")
    if "--verifica" in argv:
        return
    if f_att.exists():
        sorgente_sql.aggiorna_riferimenti(f_att, attesi, ver, datetime.now().isoformat(timespec="seconds"))
    dati.mkdir(parents=True, exist_ok=True)
    adesso = datetime.now()
    json.dump(dict(modalita="sql", estratto_il=adesso.isoformat(timespec="seconds"), commesse=commesse, fatturato_tipologie=ft,
                   fuori_perimetro=[], escluse=escluse, freschezza=fre),
              open(dati / "commesse.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(dict(modalita="sql", estratto_il=adesso.isoformat(timespec="seconds"), verifiche=ver, freschezza=fre),
              open(dati / "riconciliazione.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    genera.main(pubblica="--pubblica" in argv and not di_icem, azienda=azienda)
    cartella = esporta_ia.esporta(commesse, cfg, adesso.isoformat(timespec="seconds"), fre, R / ("dist/icem/ia" if di_icem else "dist/ia"), ft)
    print(f"Dati per ARIA scritti in {cartella}")


def tutte(argv):
    """SICIET e poi ICEM: un problema su ICEM non tocca i dati di SICIET."""
    main(argv)
    if "--verifica" in argv:
        return
    try:
        print("--- ICEM")
        main(argv, "icem")
    except Exception as e:                                      # noqa: BLE001
        print(f"ERRORE ICEM: {type(e).__name__} {str(e)[:200]}")
        sys.exit(1)


if __name__ == "__main__":
    tutte(sys.argv[1:])
