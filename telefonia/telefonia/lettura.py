"""Lettura dei PDF di Vodafone (fattura non fiscale bimestrale) e di Iliad (riepilogo mensile) e dell'elenco telefoni (Excel).

Tutto in sola lettura dei file: nessun dato lascia il Mac mini. Le cifre sono quelle del documento, senza ricalcoli."""
import logging
import re
from datetime import date, datetime
from pathlib import Path

logging.getLogger("pypdf").setLevel(logging.ERROR)


def _testo(percorso):
    from pypdf import PdfReader
    r = PdfReader(str(percorso))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def _eur(s):
    """'1.286,00' (Vodafone) o '11.99' (Iliad) -> float."""
    s = s.strip().replace("€", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return float(s)


def _durata(s):
    h, m, sec = (int(x) for x in s.split(":"))
    return h * 3600 + m * 60 + sec


def _num_it(s):
    return int(s.replace(".", ""))


def _data_it(s, anno_breve=False):
    if anno_breve:
        return datetime.strptime(s, "%d-%m-%y").date().isoformat()
    return datetime.strptime(s, "%d/%m/%Y").date().isoformat()


MESI = {m: i + 1 for i, m in enumerate("gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split())}


def _data_estesa(s):
    g, m, a = s.split()
    return date(int(a), MESI[m.lower()], int(g)).isoformat()


# ---------------------------------------------------------------------------------------------- Vodafone
def leggi_vodafone(percorso):
    """-> {'operatore','documento','periodo_dal','periodo_al','totale','linee':[...]}.
    Una linea = una SIM (ricaricabile o dati) o un numero di rete fissa, con costo, sconti e traffico del bimestre."""
    t = _testo(percorso)
    if "Vodafone" not in t[:600]:
        raise ValueError("Non sembra una fattura Vodafone.")
    m = re.search(r"Periodo fatturazione\s+(\d+ \w+ \d{4})\s*-\s*(\d+ \w+ \d{4})", t)
    dal, al = _data_estesa(m.group(1)), _data_estesa(m.group(2))
    doc = re.search(r"Fattura non fiscale (\w+) del (\d+ \w+ \d{4})", t)
    tot = re.search(r"Importo totale\s*€\s*([\d.,]+)", t)
    out = {"operatore": "vodafone", "documento": doc.group(1) if doc else "", "emessa": _data_estesa(doc.group(2)) if doc else "",
           "periodo_dal": dal, "periodo_al": al, "totale": _eur(tot.group(1)) if tot else None, "linee": []}
    parti = re.split(r"Riepilogo costi numero (SIM [a-z ]+|di rete fissa):\s*(\d+)", t)
    for i in range(1, len(parti) - 2, 3):
        tipo_txt, numero, b = parti[i], parti[i + 1], parti[i + 2]
        b = re.sub(r"Nr\. Fattura non fiscale \w+\s*VOD\S+\s*", " ", b)
        b = re.sub(r"\n\d{1,3}\n", "\n", b)
        piano = re.search(r"Piano tariffario ([^\n]+)", b)
        costo = re.search(r"Totale costi (?:SIM|numero di rete fissa)\s+(-?[\d.]+,\d{2})", b)
        sconti = re.search(r"Totale Sconti\s+(-?[\d.]+,\d{2})", b)
        ch = re.search(r"Totale Chiamate(?: da\s+Rete Fissa)?\s+(\d+)\s+(\d+:\d{2}:\d{2})", b)
        sms = re.search(r"Totale SMS e MMS\s+(\d+)", b)
        net = re.search(r"Totale Internet su\s+rete mobile\s+([\d.]+)\s+(\d+)", b)
        extra = re.search(r"Totale traffico (?:non incluso|a pagamento)[^\n]*?(-?[\d.]+,\d{2})\s*$", b, re.M)
        riga = {
            "numero": numero if tipo_txt.startswith("SIM") else _fisso(numero, b),
            "tipo": "fisso" if tipo_txt.startswith("di rete") else ("dati" if "dati" in tipo_txt else "sim"),
            "piano": (piano.group(1).strip() if piano else ""),
            "costo": _eur(costo.group(1)) if costo else None,
            "sconti": _eur(sconti.group(1)) if sconti else 0.0,
            "chiamate": int(ch.group(1)) if ch else 0,
            "secondi": _durata(ch.group(2)) if ch else 0,
            "sms": int(sms.group(1)) if sms else 0,
            "dati_mb": _num_it(net.group(1)) if net else 0,
            "traffico_extra": _eur(extra.group(1)) if extra else 0.0,
        }
        gia = next((x for x in out["linee"] if x["numero"] == riga["numero"]), None)
        if gia is None:
            out["linee"].append(riga)
        else:                                   # il riepilogo di una SIM può continuare nella pagina dopo: si completano i campi mancanti
            for k, v in riga.items():
                if gia.get(k) in (None, 0, 0.0, "") and v not in (None, 0, 0.0, ""):
                    gia[k] = v
    return out


def _fisso(numero, blocco):
    return numero


# ---------------------------------------------------------------------------------------------- Iliad
def leggi_iliad(percorso):
    """Riepilogo mensile Iliad: per ogni SIM piano, canone e data di attivazione (il traffico non c'è nel documento)."""
    t = _testo(percorso)
    if "Iliad" not in t[:300]:
        raise ValueError("Non sembra un riepilogo Iliad.")
    p = re.search(r"Periodo da (\d\d/\d\d/\d{4}) \S+ al (\d\d/\d\d/\d{4})", t)
    n = re.search(r"Documento N° (\d+)", t)
    tot = re.search(r"\nTotale (-?[\d.]+) €", t)
    out = {"operatore": "iliad", "documento": n.group(1) if n else "", "periodo_dal": _data_it(p.group(1)), "periodo_al": _data_it(p.group(2)),
           "totale": float(tot.group(1)) if tot else None, "linee": []}
    out["emessa"] = _data_it(re.search(r"Data emissione (\d\d/\d\d/\d{4})", t).group(1))
    for m in re.finditer(r"(?:\+?39)?(3\d{9}) - ([^\n]+)\n\[Attivato il (\d\d/\d\d/\d{4})\]\n([\d.]+)€", t):
        out["linee"].append({"numero": m.group(1), "tipo": "dati" if "Dati" in m.group(2) else "sim", "piano": m.group(2).strip(), "costo": float(m.group(4)),
                             "sconti": 0.0, "chiamate": 0, "secondi": 0, "sms": 0, "dati_mb": 0, "traffico_extra": 0.0, "attivata": _data_it(m.group(3))})
    return out


def leggi(percorso):
    t = _testo(percorso)[:600]
    if "Iliad" in t:
        return leggi_iliad(percorso)
    return leggi_vodafone(percorso)


# ---------------------------------------------------------------------------------------------- elenco telefoni
def _solo_cifre(x):
    d = re.sub(r"\D", "", str(x or ""))
    return d[2:] if len(d) == 12 and d.startswith("39") else d


def leggi_elenco(percorso):
    """Numero -> assegnatario, società (SICIET/ICEM, dalle intestazioni del foglio) e operatore (dal foglio con la colonna «vodafone/tim/iliad»)."""
    import openpyxl
    wb = openpyxl.load_workbook(str(percorso), data_only=True)
    ws = wb[wb.sheetnames[0]]
    cel, interni, societa = {}, {}, "SICIET"
    for r in ws.iter_rows(values_only=True):
        r = list(r) + [None] * 14
        if r[0] and str(r[0]).strip().upper() in ("SICIET", "ICEM") and not any(r[1:5]):
            societa = str(r[0]).strip().upper()
        if r[0] and str(r[0]).strip().lower().startswith("ill.pubb"):          # da qui in poi sono le vecchie assegnazioni («ex-…»): non valgono
            break
        if r[1] and re.fullmatch(r"3\d{9}", _solo_cifre(r[2])) and _solo_cifre(r[2]) not in cel:
            cel[_solo_cifre(r[2])] = {"assegnatario": str(r[1]).strip(), "breve": str(r[3] or "").strip(), "societa": societa, "operatore": ""}
        elif r[0] and re.fullmatch(r"3\d{9}", _solo_cifre(r[1])) and not r[2] and _solo_cifre(r[1]) not in cel:      # righe senza posizione (SIM Iliad, SIM dati)
            cel[_solo_cifre(r[1])] = {"assegnatario": str(r[0]).strip(), "breve": "", "societa": societa, "operatore": ""}
        if r[5] and r[6] and re.fullmatch(r"\d{4}", str(r[7] or "").strip()) and r[8]:      # Pos., Assegnatario, Nr. Interno, Nr. Esterno (il fisso)
            for ext in re.split(r"[\n;/]", str(r[8])):                                    # un interno può avere più numeri esterni (es. il fax)
                if re.fullmatch(r"0\d{8,10}", _solo_cifre(ext)):
                    interni[_solo_cifre(ext)] = {"assegnatario": str(r[6]).strip(), "interno": str(r[7]).strip()}
    for nome in wb.sheetnames:                                   # il foglio con «numero | vodafone/tim/iliad»
        for r in wb[nome].iter_rows(values_only=True):
            r = list(r) + [None] * 6
            n = _solo_cifre(r[2])
            if re.fullmatch(r"3\d{9}", n) and str(r[3] or "").strip().lower() in ("vodafone", "tim", "iliad", "wind") and n in cel:
                cel[n]["operatore"] = str(r[3]).strip().lower()
    return {"cellulari": cel, "interni": interni}
