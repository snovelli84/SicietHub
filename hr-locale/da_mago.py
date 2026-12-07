"""Rapportini di Mago SICIET e ICEM in SOLA LETTURA (connessione e utente di SICIET Pagamenti Fornitori)."""
import sys
from pathlib import Path

PAGAMENTI = Path(__file__).resolve().parent.parent / "pagamenti-fornitori"
# stessa istanza SQL; i codici dipendente indicano la stessa persona nei due database (verificato il 03/12/2026)
AZIENDE = (("SICIET", "SICIET_M4.dbo."), ("ICEM", "ICEM_M4.dbo."))


def rapportini(mese):
    """-> ({codice: nome} di tutto l'anno, {(codice, 'AAAA-MM-GG'): ore del mese})"""
    if str(PAGAMENTI) not in sys.path:
        sys.path.append(str(PAGAMENTI))
    from pagamenti import mago
    anno, m = int(mese[:4]), int(mese[5:])
    dopo = f"{anno + (m == 12)}-{m % 12 + 1:02d}-01"
    conn = mago.connetti()
    nomi, ore = {}, {}
    try:
        c = conn.cursor()
        for _, db in AZIENDE:
            base = (f"FROM {db}IM_WorkingReportsDetails d JOIN {db}IM_WorkingReports r "
                    "ON r.WorkingReportId = d.WorkingReportId ")
            for e, n in c.execute("SELECT d.Employee, MAX(d.Name) " + base +
                                  "WHERE r.WorkingReportDate >= ? AND r.WorkingReportDate < ? GROUP BY d.Employee",
                                  f"{anno - 1}-01-01", f"{anno + 1}-01-01").fetchall():
                nomi.setdefault(str(e), (n or "").strip())
            for e, d, s in c.execute(
                    "SELECT d.Employee, r.WorkingReportDate, SUM(d.OrdinaryHours + d.OvertimeHours + d.TravelHours + d.VacationLeaveHours + d.SickLeaveHours) "
                    + base + "WHERE r.WorkingReportDate >= ? AND r.WorkingReportDate < ? GROUP BY d.Employee, r.WorkingReportDate",
                    f"{mese}-01", dopo).fetchall():
                k = (str(e), d.strftime("%Y-%m-%d"))
                ore[k] = ore.get(k, 0) + (s or 0) / 3600
        # il nome giusto è quello dell'anagrafica: le righe dei rapportini possono conservare un refuso
        anagrafica = {}
        for _, db in AZIENDE:
            for e, n in c.execute(f"SELECT Employee, Name FROM {db}IM_Employees").fetchall():
                if (n or "").strip():
                    anagrafica.setdefault(str(e), n.strip())
        nomi = {e: anagrafica.get(e, n) for e, n in nomi.items()}
    finally:
        conn.close()
    return nomi, ore


def dipendenti():
    """-> {codice: [scheda per azienda]} dall'anagrafica dipendenti di Mago (IM_Employees, SOLA LETTURA:
    il permesso copre solo queste colonne)."""
    out = {}
    for azienda, db, r in _per_azienda(
            "SELECT e.Employee, e.Name, e.Qualification, g.Description, e.OrdinaryCost, e.Disabled "
            "FROM {db}IM_Employees e LEFT JOIN {db}IM_EmployeesCtg g ON g.Category = e.EmployeeCtg"):
        out.setdefault(str(r[0]), []).append(dict(
            azienda=azienda, nome=(r[1] or "").strip(), qualifica=(r[2] or "").strip(), categoria=(r[3] or "").strip(),
            costo=round(float(r[4] or 0), 2), disabilitato=str(r[5]) == "1"))      # costo unico: l'ordinario
    return out


def ultimi_rapportini():
    """-> {codice: {azienda: 'AAAA-MM-GG'}}"""
    out = {}
    for azienda, db, r in _per_azienda(
            "SELECT d.Employee, MAX(r.WorkingReportDate) FROM {db}IM_WorkingReportsDetails d "
            "JOIN {db}IM_WorkingReports r ON r.WorkingReportId = d.WorkingReportId GROUP BY d.Employee"):
        out.setdefault(str(r[0]), {})[azienda] = r[1].strftime("%Y-%m-%d")
    return out


def _per_azienda(sql):
    if str(PAGAMENTI) not in sys.path:
        sys.path.append(str(PAGAMENTI))
    from pagamenti import mago
    conn = mago.connetti()
    try:
        return [(azienda, db, r) for azienda, db in AZIENDE for r in conn.cursor().execute(sql.format(db=db)).fetchall()]
    finally:
        conn.close()


def commesse(codici, giorno):
    """Le commesse su cui una persona ha imputato le ore in un giorno (SOLA LETTURA). Ore in Mago = secondi."""
    if not codici:
        return []
    if str(PAGAMENTI) not in sys.path:
        sys.path.append(str(PAGAMENTI))
    from pagamenti import mago
    conn = mago.connetti()
    righe = []
    try:
        for azienda, db in AZIENDE:
            righe += [(azienda, r) for r in conn.cursor().execute(
                "SELECT x.Job, j.Description, SUM(x.OrdinaryHours), SUM(x.OvertimeHours), SUM(x.TravelHours), "
                "SUM(x.VacationLeaveHours + x.SickLeaveHours), x.WorkingReportNo "
                "FROM (SELECT COALESCE(NULLIF(d.Job, ''), r.Job) AS Job, d.OrdinaryHours, d.OvertimeHours, d.TravelHours, "
                f"d.VacationLeaveHours, d.SickLeaveHours, r.WorkingReportNo FROM {db}IM_WorkingReportsDetails d "
                f"JOIN {db}IM_WorkingReports r ON r.WorkingReportId = d.WorkingReportId "
                "WHERE r.WorkingReportDate = ? AND d.Employee IN (" + ",".join("?" * len(codici)) + ")) x "
                f"LEFT JOIN {db}MA_Jobs j ON j.Job = x.Job GROUP BY x.Job, j.Description, x.WorkingReportNo ORDER BY x.Job",
                giorno, *codici).fetchall()]
    finally:
        conn.close()
    h = lambda s: round((s or 0) / 3600, 2)
    return [dict(azienda=a, commessa=(r[0] or "").strip(), descrizione=(r[1] or "").strip(), ordinarie=h(r[2]), straordinarie=h(r[3]),
                 viaggio=h(r[4]), assenza=h(r[5]), rapportino=str(r[6] or "").strip()) for a, r in righe]
