"""ICEM: stesse regole di SICIET con le differenze di config/soglie_icem.json. Dati in data/icem, pagina in dist/icem.
Non si pubblica mai sul sito."""
import json
from pathlib import Path

R = Path(__file__).resolve().parent.parent


def configura(cfg):
    """cfg di SICIET -> cfg di ICEM (le voci «sql» si fondono, le altre si sostituiscono)."""
    diff = json.loads((R / "config/soglie_icem.json").read_text(encoding="utf-8"))
    out = {**cfg, **{k: v for k, v in diff.items() if not k.startswith("_") and k != "sql"}}
    out["sql"] = {**cfg["sql"], **diff.get("sql", {})}
    return out


def nomi_capi(conn, righe):
    """In ICEM il responsabile della commessa è un codice dipendente: si traduce nel nome."""
    cur = conn.cursor()
    cur.execute("SELECT Employee, MAX(Name) FROM IM_WorkingReportsDetails GROUP BY Employee")
    nomi = {str(e).strip(): (n or "").strip().upper() for e, n in cur.fetchall()}
    cur.close()
    return [(j, nomi.get((m or "").strip(), (m or "").strip())) for j, m in righe]


def vesti(html, design):
    """La pagina del modello con marchio e nome ICEM (si applica al modello, prima di inserire i dati)."""
    import base64
    mark = base64.b64encode((design / "logo/icem-mark.png").read_bytes()).decode()
    svg = (design / "logo/icem/commesse.svg").read_text(encoding="utf-8").replace(' role="img" aria-label="Commesse"', ' aria-hidden="true" focusable="false"')
    html = html.replace("data:image/png;base64,__LOGO_MARK__", "data:image/png;base64," + mark)
    html = html.replace("__LOGO_SVG_GATE__", svg).replace("__LOGO_SVG__", svg)
    return html.replace("SICIET Commesse", "ICEM Commesse").replace("SICIET_", "ICEM_").replace("SM/SL/SF", "IM/IL/IF/IR")
