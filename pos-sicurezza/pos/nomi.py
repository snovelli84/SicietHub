"""Abbinamento dei nomi tra le fonti (Apertura: «LAPO BONI UVA», Quartaevo: «BONI UVA LAPO»)."""
import re
import unicodedata


def parole(s):
    return re.sub(r"[^A-Z ]", "", unicodedata.normalize("NFKD", (s or "").upper()).encode("ascii", "ignore").decode()).split()


def chiave(s):
    return " ".join(sorted(parole(s)))


def stessa(a, b):
    ka, kb = set(parole(a)), set(parole(b))
    return bool(ka and kb) and (ka == kb or (len(ka & kb) >= 2 and (ka <= kb or kb <= ka)))
