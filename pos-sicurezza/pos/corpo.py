"""Corpo del POS (capitoli 1-14) generato dal Word vero del modello «cliente» (Nuovo Pignone, quello di S2060): si sostituiscono i dati della commessa,
la tabella delle fasi (2.2), il capitolo 4 e le tabelle dei rischi per fase (cap. 8) costruite dalla libreria. Il resto del testo resta quello dei colleghi."""
import re
from datetime import date
from html import escape

from . import archivi
from .word import (_leggi, _scrivi, cella_con_testo, data_it, pulisci_id, riempi_tabella, sostituisci_in_paragrafo, titolo_nome)

# valori del modello (S2060) da sostituire; dal più lungo al più corto
M_B = dict(committente="NUOVO PIGNONE SRL (GRUPPO BAKER HUGHES)", ubicazione="Via Felice Matteucci 2, 50100, Firenze (FI)", com_ind="Via Felice Matteucci 2- 50127 Firenze",
           com_tel="055 423211", com_cf="06176750484", aff_cover="ING.FERRARI S.P.A", app_nome="ING FERRARI SPA",
           app_ind="Via Mons. Giuseppe Pistoni n. 40, 41123 Modena (MO)", app_tel="059 8831211", app_cf="01457800363", ingresso="14/12/2026",
           lavori="FORNITURA E POSA IMPIANTO ILLUMINAZIONE ESTERNA", data="15/12/2026", capo="Acciai Andrea", tel_capo="3289639781")
DOC1, DOC2 = "POS_S-2060 ING.FERRARI REALIZZAZIONE", "IMPIANTO ELETTRICO_ Rev 00"


def _aggiorna_campi(parti):
    """Chiede a Word di aggiornare indice e numeri di pagina all'apertura (le tabelle cambiano la lunghezza del documento)."""
    st = parti["word/settings.xml"].decode("utf-8")
    if "updateFields" not in st:
        m = re.search(r"<w:(hdrShapeDefaults|footnotePr|endnotePr|compat|docVars|rsids|mathPr|themeFontLang|clrSchemeMapping)[ >/]", st)   # posizione prevista dallo schema
        st = st[:m.start()] + '<w:updateFields w:val="true"/>' + st[m.start():] if m else st.replace("</w:settings>", '<w:updateFields w:val="true"/></w:settings>')
    parti["word/settings.xml"] = st.encode("utf-8")


def _paragrafi(xml):
    return [(m.start(), m.end(), "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", m.group(0)))) for m in re.finditer(r"<w:p[ >].*?</w:p>", xml, re.S)]


def _tabella_da(xml, pos):
    """(inizio, fine) della tabella che contiene la posizione pos (considera le tabelle annidate)."""
    s = xml.rfind("<w:tbl>", 0, pos)
    d = 0
    for m in re.finditer(r"<w:tbl>|</w:tbl>", xml[s:]):
        d += 1 if m.group() == "<w:tbl>" else -1
        if d == 0:
            return s, s + m.end()
    raise ValueError("tabella non chiusa")


def _sost(xml, vecchio, nuovo):
    if not vecchio or vecchio == nuovo:
        return xml
    return re.sub(r"<w:p[ >].*?</w:p>", lambda m: sostituisci_in_paragrafo(m.group(0), vecchio, nuovo)[0], xml, flags=re.S)


def _rischi_scheda(scheda, blocchi):
    """Righe della tabella di una scheda di fase: [attività, rischio + P x D, misure impresa, misure lavoratori]."""
    righe = []
    esclusi = set(scheda.get("rischi_esclusi") or [])
    for bid in scheda.get("blocchi", []):
        b = blocchi.get(bid)
        if not b:
            continue
        primo = True
        for k, r in enumerate(b["rischi"]):
            if f"{bid}:{k}" in esclusi:
                continue
            righe.append([b["nome"] + "." if primo else "", f'{r["rischio"]}.\nP x D = {r["P"]} x {r["D"]} = {r["valore"]}',
                          "\n".join(r["misure_impresa"]), "\n".join(r["misure_lavoratori"])])
            primo = False
    return righe


def _tabella_fase(modello_tbl, scheda, blocchi):
    righe = re.findall(r"<w:tr[ >].*?</w:tr>", modello_tbl, re.S)
    testa = re.match(r"<w:tbl>.*?(?=<w:tr[ >])", modello_tbl, re.S).group(0)
    titolo = pulisci_id(righe[0])
    celle = re.findall(r"<w:tc>.*?</w:tc>", titolo, re.S)
    nuova = cella_con_testo(celle[0], f'{scheda.get("fase", "")}\n{scheda.get("titolo", "")}'.strip())
    # titolo in grassetto come nel modello (cella_con_testo copia il carattere del primo run)
    titolo = titolo[:titolo.index(celle[0])] + nuova + titolo[titolo.index(celle[0]) + len(celle[0]):]
    corpo = []
    for vals in _rischi_scheda(scheda, blocchi):
        modello = pulisci_id(righe[2])
        cc = re.findall(r"<w:tc>.*?</w:tc>", modello, re.S)
        testa_r = re.match(r"<w:tr[^>]*>(?:<w:trPr>.*?</w:trPr>)?", modello, re.S).group(0)
        corpo.append(testa_r + "".join(cella_con_testo(c, vals[i]) for i, c in enumerate(cc)) + "</w:tr>")
    return testa + titolo + pulisci_id(righe[1]) + "".join(corpo) + "</w:tbl>"


def corpo_b(dati, lavoratori=None):
    """Word del corpo del POS, modello «cliente» (Nuovo Pignone). Ritorna (bytes, avvisi)."""
    avvisi = []
    parti = _leggi("Corpo_B.docx")
    xml = parti["word/document.xml"].decode("utf-8")
    c = dati["cantiere"]
    com, app = c.get("committente", {}), c.get("appaltatrice", {})
    blocchi = {b["id"]: b for b in archivi.leggi("libreria.json")["blocchi"]}
    documento = c.get("documento") or ""
    rev = c.get("revisione") or ""
    doc_testo = documento if re.search(r"rev\.?\s*\d+\s*$", documento, re.I) or not rev else f"{documento}_ {rev}"
    # 1) tabella fasi (2.2) e rischi per fase (cap. 8) prima delle sostituzioni di testo, per non toccare i punti di ancoraggio
    p = xml.index("Fasi di lavoro")
    s, e = _tabella_da(xml, p)
    righe = [[l.get("n", ""), l.get("descrizione", ""), l.get("note", "")] for l in dati.get("lavorazioni", [])]
    xml = xml[:s] + riempi_tabella(xml[s:e], righe, 1) + xml[e:]
    i1 = xml.index("FASE 1 e 3")
    s, e = _tabella_da(xml, i1)
    modello_tbl = xml[s:e]
    h = xml.index("9. PROCEDURE COMPLEMENTARI E DI DETTAGLIO, RICHIESTE", e)
    fine = xml.rfind("<w:p ", 0, h)
    schede = [x for x in dati.get("schede", []) if x.get("blocchi")]
    if not schede:
        avvisi.append("Nessuna scheda di fase con rischi: le tabelle del capitolo 8 restano vuote.")
    vuoto = '<w:p><w:pPr><w:spacing w:after="0"/></w:pPr></w:p>'
    nuove = vuoto.join(_tabella_fase(modello_tbl, x, blocchi) for x in schede)
    xml = xml[:s] + nuove + vuoto + xml[fine:]
    # 2) capitolo 4
    par = _paragrafi(xml)
    ia = next(k for k, t in enumerate(par) if t[2].startswith("4. DESCRIZIONE DELL"))
    ib = next(k for k, t in enumerate(par) if k > ia and t[2].startswith("5. ELENCO DEI PONTEGGI"))
    corpi = [k for k in range(ia + 2, ib) if par[k][2].strip()]
    cap4 = dati.get("capitolo4") or {}
    if (cap4.get("intro") or cap4.get("testo")) and len(corpi) > 2:
        mod_corpo, mod_tit = xml[par[corpi[1]][0]:par[corpi[1]][1]], xml[par[next(k for k in corpi if par[k][2].startswith("Presidi"))][0]:par[next(k for k in corpi if par[k][2].startswith("Presidi"))][1]]
        mod_intro = xml[par[corpi[0]][0]:par[corpi[0]][1]]
        blocchi_t = [cap4.get("intro", "")] + [b.strip() for b in (cap4.get("testo") or "").split("\n\n") if b.strip()]
        new = []
        for k, t in enumerate(blocchi_t):
            modello = mod_intro if k == 0 else mod_tit if (len(t) < 60 and not t.endswith(".")) else mod_corpo
            new.append(pulisci_id(_testo_par(modello, t)))
            if k and modello is mod_corpo:
                new.append(vuoto)
        xml = xml[:par[corpi[0]][0]] + "".join(new) + xml[par[corpi[-1]][1]:]
    elif not (cap4.get("intro") or cap4.get("testo")):
        avvisi.append("Capitolo 4 non compilato: resta il testo del modello.")
    # 3) dati della commessa
    sost = [(M_B["committente"], com.get("nome", "")), (M_B["ubicazione"], c.get("ubicazione", "")), (M_B["com_ind"], com.get("indirizzo", "")), (M_B["com_tel"], com.get("tel", "")),
            (M_B["com_cf"], com.get("cf", "")), (M_B["aff_cover"], app.get("nome", "")), (M_B["app_nome"], app.get("nome", "")), (M_B["app_ind"], app.get("indirizzo", "")),
            (M_B["app_tel"], app.get("tel", "")), (M_B["app_cf"], app.get("cf", "")), (M_B["ingresso"], data_it(c.get("data_inizio"))), (M_B["lavori"], c.get("lavori", "")),
            (M_B["data"], data_it(c.get("data") or date.today().isoformat())), (M_B["capo"], titolo_nome(c.get("capocantiere", ""))), (M_B["tel_capo"], c.get("tel_capocantiere", "")),
            ]
    # titolo del documento: il modello lo spezza su due paragrafi (come nella copertina dei colleghi); si divide a una parola entro 36 caratteri
    prima = doc_testo[:37].rsplit(" ", 1)[0] if len(doc_testo) > 36 else doc_testo
    resto = doc_testo[len(prima):].strip()
    xml = _sost(xml, DOC2, "@@RESTO@@")
    xml = _sost(xml, DOC1, prima)
    xml = _sost(xml, "@@RESTO@@", resto)
    for vecchio, nuovo in sorted(sost, key=lambda x: -len(x[0])):
        if vecchio and not nuovo:
            avvisi.append(f"Dato mancante nel POS (resta quello del modello): {vecchio}")
            continue
        xml = _sost(xml, vecchio, nuovo)
    parti["word/document.xml"] = xml.encode("utf-8")
    _aggiorna_campi(parti)
    return _scrivi(parti), avvisi


def _testo_par(par, testo):
    """Paragrafo con lo stesso aspetto di `par` ma con un altro testo (una sola riga)."""
    ppr = re.search(r"<w:pPr>.*?</w:pPr>", par, re.S)
    rpr = re.search(r"<w:r[ >].*?(<w:rPr>.*?</w:rPr>)", par, re.S)
    return f'<w:p>{ppr.group(0) if ppr else ""}<w:r>{rpr.group(1) if rpr else ""}<w:t xml:space="preserve">{escape(testo, quote=False)}</w:t></w:r></w:p>'


# ---------- modello Siciet standard (fotovoltaico, SEAM, RAI…): Word di S1864 -------------------------------------------------------------------------

from .word import W_T  # noqa: E402


def _imposta(par, etichetta, nuovo):
    """Scrive `nuovo` dopo l'etichetta («Ubicazione:») del paragrafo, tenendo carattere e allineamento; il vecchio valore sparisce (anche se spezzato in più run)."""
    nodi = list(W_T.finditer(par))
    testo = "".join(m.group(2) for m in nodi)
    k = testo.find(etichetta) if etichetta else 0
    if k < 0:
        return par
    i = k + len(etichetta)
    out, pos, messo = [], 0, False
    for m in nodi:
        a, b = pos, pos + len(m.group(2))
        pos = b
        s = m.group(2)
        if b <= i:
            if b == i and m is nodi[-1] and not messo:                  # niente dopo l'etichetta: si aggiunge in coda
                s, messo = s + " " + escape(nuovo, quote=False), True
                out.append((m.start(), m.end(), _tag(m) + s + m.group(3)))
            continue
        pre = s[:max(0, i - a)]
        resto = s[max(0, i - a):]
        spazi = re.match(r"\s*", resto).group(0)
        s2 = pre + (spazi + escape(nuovo, quote=False) if not messo else "")
        messo = True
        out.append((m.start(), m.end(), _tag(m) + s2 + m.group(3)))
    res, ultimo = [], 0
    for s0, e0, rep in out:
        res.append(par[ultimo:s0]); res.append(rep); ultimo = e0
    res.append(par[ultimo:])
    return "".join(res)


def _tag(m):
    return m.group(1) if 'xml:space="preserve"' in m.group(1) else m.group(1).replace("<w:t>", '<w:t xml:space="preserve">')


def _intervallo(xml, da, a, ultimo=True):
    """(inizio, fine) tra due paragrafi che iniziano con i testi dati; si usa l'ultima occorrenza dell'intestazione `da` (la prima è nell'indice)."""
    par = _paragrafi(xml)
    ia = [k for k, t in enumerate(par) if t[2].strip().startswith(da)]
    ia = ia[-1] if ultimo else ia[0]
    ib = next(k for k, t in enumerate(par) if k > ia and t[2].strip().startswith(a))
    return par[ia][0], par[ib][0]


def _applica(xml, s, e, voci):
    """voci = [(etichetta, valore o None)] nell'ordine in cui compaiono i paragrafi etichettati dell'intervallo; None = non toccare."""
    tratto = xml[s:e]
    it = iter(voci)
    cur = [next(it, None)]

    def f(m):
        if cur[0] is None:
            return m.group(0)
        etich, val = cur[0]
        testo = "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", m.group(0)))
        if etich not in testo:
            return m.group(0)
        cur[0] = next(it, None)
        return m.group(0) if val is None else _imposta(m.group(0), etich, val)
    nuovo = re.sub(r"<w:p[ >].*?</w:p>", f, tratto, flags=re.S)
    return xml[:s] + nuovo + xml[e:]


def corpo_a(dati, lavoratori=None):
    """Word del corpo del POS, modello Siciet standard (Word di S1864). Ritorna (bytes, avvisi)."""
    avvisi = []
    parti = _leggi("Corpo_A.docx")
    xml = parti["word/document.xml"].decode("utf-8")
    c = dati["cantiere"]
    com, app = c.get("committente", {}), c.get("appaltatrice", {})
    blocchi = {b["id"]: b for b in archivi.leggi("libreria.json")["blocchi"]}
    documento = c.get("documento") or ""
    rev = c.get("revisione") or ""
    doc_testo = documento if re.search(r"rev\.?\s*\d+\s*$", documento, re.I) or not rev else f"{documento}_ {rev}"
    data = data_it(c.get("data") or date.today().isoformat())
    ing = data_it(c.get("data_inizio"))
    capo = titolo_nome(c.get("capocantiere", ""))
    ubic = c.get("ubicazione", "")
    # 1) tabella delle fasi (2.2) e riga introduttiva
    p = xml.index("FASI/ SOTTOFASI")
    s, e = _tabella_da(xml, p)
    righe = [[l.get("n", ""), l.get("descrizione", ""), l.get("note", "")] for l in dati.get("lavorazioni", [])]
    xml = xml[:s] + riempi_tabella(xml[s:e], righe, 1) + xml[e:]
    par = _paragrafi(xml)
    ia = [k for k, t in enumerate(par) if t[2].strip().startswith("2.2. SPECIFICA")][-1]
    k = next(k for k in range(ia + 2, ia + 8) if par[k][2].strip() and not par[k][2].startswith("Allegato"))
    xml = xml[:par[k][0]] + _imposta(xml[par[k][0]:par[k][1]], "", c.get("oggetto", "") or c.get("lavori", "")) + xml[par[k][1]:]
    # 2) schede di fase (12.1)
    i1 = xml.index("FASE 1 e 3", xml.rindex("12.1 SCHEDE PER FASI"))
    s, e = _tabella_da(xml, i1)
    modello_tbl = xml[s:e]
    fine = xml.rfind("<w:p ", 0, xml.rindex("13. FORMALIZZAZIONE"))
    schede = [x for x in dati.get("schede", []) if x.get("blocchi")]
    if not schede:
        avvisi.append("Nessuna scheda di fase con rischi: le tabelle del capitolo 12.1 restano vuote.")
    vuoto = '<w:p><w:pPr><w:spacing w:after="0"/></w:pPr></w:p>'
    xml = xml[:s] + vuoto.join(_tabella_fase(modello_tbl, x, blocchi) for x in schede) + vuoto + xml[fine:]
    # 3) capitolo 4: primo paragrafo, durata, note
    att = dati.get("attivita") or {}
    cap4 = dati.get("capitolo4") or {}
    intro = cap4.get("intro") or ("Si prevede che presso il cantiere in oggetto, per la realizzazione delle opere di cui al presente piano, saranno presenti un massimo di "
                                  f'{att.get("addetti") or "…"} addetti dell’azienda, con turno di lavoro {att.get("turni") or "…"}.')
    par = _paragrafi(xml)
    ia = [k for k, t in enumerate(par) if t[2].startswith("4. DESCRIZIONE DELL")][-1]
    ib = next(k for k, t in enumerate(par) if k > ia and t[2].startswith("5. ELENCO DEI PONTEGGI"))
    idx = {key: next((k for k in range(ia, ib) if par[k][2].startswith(key)), None) for key in ("Si prevede", "Il tempo necessario", "La copertura")}
    nuovo = {idx["Si prevede"]: intro, idx["Il tempo necessario"]: att.get("durata", ""), idx["La copertura"]: att.get("note", "")}
    for k in sorted((k for k in nuovo if k is not None), reverse=True):
        a_, b_ = par[k][0], par[k][1]
        xml = xml[:a_] + (_imposta(xml[a_:b_], "", nuovo[k]) if nuovo[k] else "") + xml[b_:]
    # 4) scheda descrittiva (cap. 1) e figure
    s, e = _intervallo(xml, "COMMITTENTE E RESPONSABILE", "2. DATI IDENTIFICATIVI")
    xml = _applica(xml, s, e, [("Denominazione:", com.get("nome", "")), ("Nella persona di:", c.get("committente_persona", "")),
                               ("Responsabile del procedimento:", c.get("responsabile_procedimento", "")), ("Partita I.V.A.:", ""),
                               ("Codice Fiscale:", com.get("cf", "")), ("Indirizzo:", com.get("indirizzo", "")), ("Telefono:", com.get("tel", "")),
                               ("Nominativo:", c.get("direttore_lavori", "")), ("Codice Fiscale:", ""), ("Indirizzo:", ""), ("Telefono:", ""), ("Email:", ""),
                               ("Nominativi:", c.get("coordinatore_esecuzione", "")), ("Indirizzo:", ""), ("Cod fisc:", ""), ("Partita IVA:", ""),
                               ("Indirizzo mail:", ""), ("Telefono:", "")])
    s, e = _intervallo(xml, "2.7. DIRETTORE TECNICO", "2.8. NUMERO")
    xml = _applica(xml, s, e, [("Incarico:", None), ("Nominativo:", capo), ("Indirizzo:", None), ("Telefono:", c.get("tel_capocantiere", ""))])
    # 5) copertina e righe dell'indice
    par = _paragrafi(xml)
    ind = next(k for k, t in enumerate(par) if t[2].strip() == "INDICE")
    s, e = 0, par[ind][0]
    xml = _applica(xml, s, e, [("COMMITTENTE:", com.get("nome", "")), ("Ubicazione:", ubic), ("Oggetto:", c.get("oggetto", "")), ("Impresa appalt/esec:", None),
                               ("Ingresso ns. impresa:", ing), ("Impresa subap/esec:", None), ("Lavori da eseguire:", c.get("lavori", "")), ("Documento:", doc_testo),
                               ("Data:", data), ("Tel. capo cantiere:", c.get("tel_capocantiere", "")), ("Tel. sede legale:", None)])
    par = _paragrafi(xml)
    ind = next(k for k, t in enumerate(par) if t[2].strip() == "INDICE")
    toc = [k for k in range(ind, ind + 14) if par[k][2].startswith(("Documento:", "ELETTRICI", "Data:", "Tel. capo cantiere"))]
    for k in reversed(toc):                                              # righe dell'indice generate dalla copertina: si allineano (Word le rigenera comunque)
        a_, b_ = par[k][0], par[k][1]
        t = par[k][2]
        riga = xml[a_:b_]
        if t.startswith("Documento:"):
            riga = _imposta(riga, "Documento:", doc_testo)
        elif t.startswith("Data:"):
            riga = _imposta(riga, "Data:", data)
        elif t.startswith("Tel. capo cantiere"):
            riga = _imposta(riga, "Tel. capo cantiere:", c.get("tel_capocantiere", ""))
        else:
            riga = re.sub(r"(<w:t(?: [^>]*)?>)[^<]*(</w:t>)", r"\1\2", riga)
        xml = xml[:a_] + riga + xml[b_:]
    xml = _sost(xml, "07/01/2025", data)                                 # data di firma
    parti["word/document.xml"] = xml.encode("utf-8")
    _aggiorna_campi(parti)
    return _scrivi(parti), avvisi
