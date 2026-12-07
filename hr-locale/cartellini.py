"""Lettura del PDF «Cartellini» di Sfera (Cotini): una pagina per dipendente. Il testo si estrae con PDFKit (pdftesto.swift)."""
import re
import subprocess
import tempfile
from pathlib import Path

GIORNO = re.compile(r"^(Lu|Ma|Me|Gi|Ve|Sa|Do) (\d\d)/(\d\d)/(\d{4})(.*)$")
ORA = re.compile(r"\b\d{1,3}:\d\d\b")


def minuti(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def testo_pdf(contenuto):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(contenuto)
        f.flush()
        r = subprocess.run(["/usr/bin/swift", str(Path(__file__).with_name("pdftesto.swift")), f.name],
                           capture_output=True, text=True, timeout=180)
    if r.returncode:
        raise ValueError("Non riesco a leggere il PDF.")
    return r.stdout


def leggi(testo):
    """-> dict(mese 'AAAA-MM', stampato_il 'AAAA-MM-GG', persone=[...])"""
    persone, mesi, stampa = [], set(), ""
    for pag in re.split(r"^--- pagina \d+$", testo, flags=re.M)[1:]:
        badge = re.search(r"Badge : 0*(\d+)", pag)
        cognome = re.search(r"Dipendente : (.*)", pag)
        nome = re.search(r"^(.*?) Codice Dip", pag, re.M)
        if not (badge and cognome):
            continue
        # il luogo di timbratura è nell'intestazione («S.I.C.I.E.T. Massa»); senza indicazione è Albinia
        sede = "Massa" if re.search(r"^S\.I\.C\.I\.E\.T\.? +Massa", pag, re.M | re.I) else "Albinia"
        s = re.search(r"Data di Stampa : (\d\d)/(\d\d)/(\d{4})", pag)
        if s:
            stampa = f"{s[3]}-{s[2]}-{s[1]}"
        # in alcune pagine il testo unisce due giorni sulla stessa riga
        pag = re.sub(r"(?<=\S)[ \t]+(?=(?:Lu|Ma|Me|Gi|Ve|Sa|Do) \d\d/\d\d/\d{4}|Totale )", "\n", pag)
        giorni, corrente = {}, None
        for riga in (x.strip() for x in pag.split("\n")):
            if riga.startswith("Totale Ore"):
                corrente = None
            g = GIORNO.match(riga)
            if g:
                corrente = f"{g[4]}-{g[3]}-{g[2]}"
                mesi.add(corrente[:7])
                giorni[corrente] = dict(g=g[1], righe=[g[5].strip()])
            elif corrente and riga:
                giorni[corrente]["righe"].append(riga)
        for v in giorni.values():
            timbrature, ore, note = [], 0, []
            for r in v.pop("righe"):
                t, parole = ORA.findall(r), ORA.sub("", r).strip()
                if parole and re.search(r"[A-Za-zÀ-ú]{3}", parole) and not parole.startswith(("Data di", "Giorni", "Bilancio", "Recupero")):
                    note.append(parole)
                # la riga dei totali del giorno è «lavorate ordinarie»: la prima non è mai minore della seconda
                if len(t) >= 2 and minuti(t[0]) >= minuti(t[1]) and not parole:
                    ore = minuti(t[0])
                # sabato, domenica e festivi: il totale è un valore da solo (tutte ore straordinarie)
                elif (len(t) == 1 and not parole and timbrature and len(timbrature) % 2 == 0
                      and (v["g"] in ("Sa", "Do") or note)):
                    ore = minuti(t[0])
                else:
                    timbrature += t
            v.update(sede=sede, timbrature=timbrature, minuti=ore, nota=" ".join(note))
        tot = re.search(r"Totale Ore Straordinarie :\s+(\d{1,3}:\d\d)", pag)
        persone.append(dict(badge=badge[1], cognome=cognome[1].strip(), nome=nome[1].strip() if nome else "",
                            giorni=giorni, sede=sede, stampato_il=stampa, totale_stampato=minuti(tot[1]) if tot else None))
    if not persone or len(mesi) != 1:
        raise ValueError("Non sembra una stampa «Cartellini» di Sfera di un solo mese.")
    return dict(mese=mesi.pop(), stampato_il=stampa, persone=persone)
