#!/usr/bin/python3
"""Backup notturno dei dati importanti del progetto SICIET sul disco esterno (volume DATI).

Cosa copia (una cartella per giorno, con collegamenti fisici ai file invariati: un giorno in più costa pochi MB):
  SicietHub/   tutti i servizi con i loro dati e configurazioni locali (senza .venv, .git, log); i database SQLite con copia coerente
  SicietHub.bundle  l'intero repository git
  memorie/     le memorie di Claude per questo progetto
  claude/      impostazioni e conversazioni di Claude (senza cache)
  SICIET_ARIA/ strumenti e guide di ARIA (i backup di ARIA sono in aria/)
  sistema/     launchd dei servizi, crontab
  ../aria/     ultimi 14 backup notturni di ARIA
Conservazione: 14 giornaliere + 8 settimanali (domenica) + 12 mensili (giorno 1). Mai password: stanno nel Portachiavi, non nei file.
Se il disco non c'è o qualcosa fallisce: nessuna scrittura sul disco interno, registro, notifica e mail all'IT.
Uso: backup_siciet.py [--prova]   (--prova: elenca cosa farebbe, non copia)"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HOME = Path.home()
SSD = Path("/Volumes/DATI")
RADICE = SSD / "SICIET-BACKUP"
GIORNI = RADICE / "giornaliere"
HUB = HOME / "SicietHub"
CLAUDE = HOME / ".claude"
MEMORIE = CLAUDE / "projects/-Users-siciet-ai/memory"
ARIA = HOME / "SICIET ARIA"
LOG = HOME / "Library/Logs/siciet-backup/backup.log"
IT = ["simone.novelli@siciet.it"]
TIENI = dict(giornaliere=14, settimanali=8, mensili=12)
ESCLUDI_HUB = [".venv/", ".git/", "__pycache__/", "node_modules/", ".DS_Store", "*.log", "*.db", "*.db-wal", "*.db-shm", "*.sqlite", "*.sqlite-wal", "*.sqlite-shm"]
ESCLUDI_CLAUDE = ["cache/", "plugins/cache/", "shell-snapshots/", "paste-cache/", "telemetry/", "statsig/", "image-cache/", ".DS_Store"]


def scrivi(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    riga = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(riga, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(riga + "\n")


def rsync(src, dst, escludi=(), prec=None, prova=False):
    cmd = ["rsync", "-a", "--delete"] + [a for e in escludi for a in ("--exclude", e)]
    if prec and prec.exists():
        cmd += ["--link-dest", str(prec)]
    dst.mkdir(parents=True, exist_ok=True)
    cmd += [str(src).rstrip("/") + "/", str(dst) + "/"]
    if prova:
        scrivi("prova: " + " ".join(cmd))
        return
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def copia_db(prova=False, dest=None):
    """Ogni database SQLite sotto SicietHub: copia coerente anche con il servizio acceso, poi controllo di integrità."""
    n = 0
    for p in HUB.rglob("*"):
        if p.suffix not in (".db", ".sqlite") or any(x in p.parts for x in (".venv", ".git", "node_modules")):
            continue
        rel = p.relative_to(HUB)
        out = dest / "SicietHub" / rel
        n += 1
        if prova:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=30)
        try:
            dst = sqlite3.connect(out)
            try:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError(f"copia di {rel} non integra")
            finally:
                dst.close()
        finally:
            src.close()
    return n


def potatura():
    giorni = sorted(d for d in GIORNI.iterdir() if d.is_dir() and not d.name.endswith(".parziale") and len(d.name) == 10)
    tieni = set()
    tieni.update(d.name for d in giorni[-TIENI["giornaliere"]:])
    dom = [d for d in giorni if date.fromisoformat(d.name).weekday() == 6]
    tieni.update(d.name for d in dom[-TIENI["settimanali"]:])
    primi = [d for d in giorni if d.name.endswith("-01")]
    tieni.update(d.name for d in primi[-TIENI["mensili"]:])
    tieni.add(giorni[-1].name)
    tolte = 0
    for d in giorni:
        if d.name not in tieni:
            shutil.rmtree(d)
            tolte += 1
    return tolte


def esegui(prova):
    if not (SSD.is_mount() if hasattr(SSD, "is_mount") else os.path.ismount(SSD)):
        raise RuntimeError(f"disco {SSD} non collegato: backup non eseguito")
    if not os.access(SSD, os.W_OK):
        raise RuntimeError(f"disco {SSD} non scrivibile")
    oggi = f"{date.today():%Y-%m-%d}"
    GIORNI.mkdir(parents=True, exist_ok=True)
    prec = next(iter(sorted((d for d in GIORNI.iterdir() if d.is_dir() and len(d.name) == 10 and d.name < oggi), reverse=True)), None)
    dest = GIORNI / (oggi + ".parziale")
    if dest.exists() and not prova:
        shutil.rmtree(dest)
    scrivi(f"inizio backup {oggi} (precedente: {prec.name if prec else 'nessuno'})")
    rsync(HUB, dest / "SicietHub", ESCLUDI_HUB, prec / "SicietHub" if prec else None, prova)
    n = copia_db(prova, dest)
    scrivi(f"database copiati: {n}")
    if not prova:
        subprocess.run(["git", "-C", str(HUB), "bundle", "create", str(dest / "SicietHub.bundle"), "--all"], check=True, capture_output=True)
    if MEMORIE.exists():
        rsync(MEMORIE, dest / "memorie", (), prec / "memorie" if prec else None, prova)
    if CLAUDE.exists():
        rsync(CLAUDE, dest / "claude", ESCLUDI_CLAUDE, prec / "claude" if prec else None, prova)
    if ARIA.exists():
        rsync(ARIA, dest / "SICIET_ARIA", ["Backup/", ".DS_Store"], prec / "SICIET_ARIA" if prec else None, prova)
        copie = sorted((ARIA / "Backup").glob("aria-*.tar.gz"))
        if copie and not prova:
            (RADICE / "aria").mkdir(parents=True, exist_ok=True)
            for c in copie[-14:]:
                if not (RADICE / "aria" / c.name).exists():
                    shutil.copy2(c, RADICE / "aria" / c.name)
            for vecchio in sorted((RADICE / "aria").glob("aria-*.tar.gz"))[:-14]:
                vecchio.unlink()
    if not prova:
        sis = dest / "sistema"
        sis.mkdir(parents=True, exist_ok=True)
        for p in (HOME / "Library/LaunchAgents").glob("*siciet*.plist"):
            shutil.copy2(p, sis / p.name)
        ct = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        (sis / "crontab.txt").write_text(ct.stdout if ct.returncode == 0 else "(nessun crontab)\n", encoding="utf-8")
    if prova:
        scrivi("prova terminata: nessun file copiato")
        return
    if (GIORNI / oggi).exists():
        shutil.rmtree(GIORNI / oggi)
    dest.rename(GIORNI / oggi)
    tolte = potatura()
    byte = sum(f.stat().st_size for f in (GIORNI / oggi).rglob("*") if f.is_file())
    stato = dict(ultimo_ok=datetime.now().isoformat(timespec="seconds"), cartella=oggi, dimensione_mb=round(byte / 1e6, 1), database=n, potate=tolte)
    (RADICE / "stato.json").write_text(json.dumps(stato, indent=1), encoding="utf-8")
    scrivi(f"backup completato: {stato['dimensione_mb']} MB (apparenti), potate {tolte} vecchie")


def avvisa(errore):
    scrivi(f"ERRORE: {errore}")
    try:
        subprocess.run(["osascript", "-e", f'display notification "{str(errore)[:120]}" with title "Backup SICIET non riuscito"'], timeout=10)
    except Exception:  # noqa: BLE001
        pass
    try:
        sys.path.insert(0, str(HUB / "design"))
        import posta
        ok, esito = posta.invia("backup", IT, "Backup SICIET non riuscito",
                                f"Il backup notturno del {date.today():%d/%m/%Y} non è andato a buon fine.\n\nMotivo: {errore}\n\nRegistro: {LOG}\n")
        scrivi(f"mail all'IT: {esito}")
    except Exception as e:  # noqa: BLE001
        scrivi(f"mail non inviata: {e}")


if __name__ == "__main__":
    try:
        esegui("--prova" in sys.argv)
    except subprocess.CalledProcessError as e:
        avvisa(f"{e.cmd[0]}: {(e.stderr or '')[-200:] if isinstance(e.stderr, str) else e}")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        avvisa(f"{type(e).__name__}: {e}")
        sys.exit(1)
