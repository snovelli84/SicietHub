"""Rapportini di Mago in SOLA LETTURA (connessione e utente di SICIET Pagamenti Fornitori)."""
import sys
from pathlib import Path

PAGAMENTI = Path(__file__).resolve().parent.parent / "pagamenti-fornitori"


def rapportini(mese):
    """-> ({codice: nome} di tutto l'anno, {(codice, 'AAAA-MM-GG'): ore del mese})"""
    if str(PAGAMENTI) not in sys.path:
        sys.path.append(str(PAGAMENTI))
    from pagamenti import mago
    anno, m = int(mese[:4]), int(mese[5:])
    dopo = f"{anno + (m == 12)}-{m % 12 + 1:02d}-01"
    base = "FROM IM_WorkingReportsDetails d JOIN IM_WorkingReports r ON r.WorkingReportId = d.WorkingReportId "
    conn = mago.connetti()
    try:
        c = conn.cursor()
        nomi = {str(e): (n or "").strip() for e, n in c.execute(
            "SELECT d.Employee, MAX(d.Name) " + base + "WHERE r.WorkingReportDate >= ? AND r.WorkingReportDate < ? GROUP BY d.Employee",
            f"{anno - 1}-01-01", f"{anno + 1}-01-01")}
        ore = {(str(e), d.strftime("%Y-%m-%d")): (s or 0) / 3600 for e, d, s in c.execute(
            "SELECT d.Employee, r.WorkingReportDate, SUM(d.OrdinaryHours + d.OvertimeHours + d.TravelHours + d.VacationLeaveHours + d.SickLeaveHours) "
            + base + "WHERE r.WorkingReportDate >= ? AND r.WorkingReportDate < ? GROUP BY d.Employee, r.WorkingReportDate",
            f"{mese}-01", dopo)}
    finally:
        conn.close()
    return nomi, ore
