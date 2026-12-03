"""Le due aziende sugli stessi servizi: SICIET all'indirizzo di sempre, ICEM sotto /icem/.
vesti() adatta una pagina del kit (testata, titolo, loghi) e aggiunge il selettore SICIET / ICEM."""

STILE = """<style>
.azienda{display:inline-flex;border:1px solid var(--line);border-radius:999px;overflow:hidden;font-size:.9rem}
.azienda a{padding:.25rem .85rem;text-decoration:none;color:var(--muted);font-weight:600}
.azienda a[aria-current="true"]{background:var(--brand);color:#fff}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .azienda a[aria-current="true"]{color:#0d1a2b}}
body.icem{--brand:#0F70B7}
body.icem header{border-bottom:3px solid #E30613}
body.icem .lockup .rule{background:#E30613}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) body.icem{--brand:#6db3e8;--logo-plate:#ffffff}}
</style>"""


def selettore(azienda):
    voce = lambda cod, url: f'<a href="{url}" aria-current="{"true" if cod == azienda else "false"}">{cod.upper()}</a>'
    return f'<nav class="azienda" aria-label="Azienda">{voce("siciet", "/")}{voce("icem", "/icem/")}</nav>'


def separa(percorso):
    """'/icem/api/x' -> ('icem', '/api/x'); '/api/x' -> ('siciet', '/api/x')."""
    if percorso == "/icem" or percorso.startswith("/icem/"):
        return "icem", percorso[5:] or "/"
    return "siciet", percorso


def vesti_commesse(html, azienda):
    """La pagina di SICIET Commesse ha il proprio stile: si aggiunge solo il selettore accanto al titolo."""
    stile = STILE.replace("body.icem{--brand:#0F70B7}", "body.icem{--brand:#0F70B7}\nheader nav.azienda{align-self:center;padding:0;margin:0;gap:0;max-width:none;overflow:hidden}")
    html = html.replace("</head>", stile + "</head>", 1)
    html = html.replace('<div class="agg">Dati aggiornati', selettore(azienda) + '<div class="agg">Dati aggiornati', 1)
    if azienda != "icem":
        return html
    avviso = ('<div style="background:var(--att-bg,#fdf0d5);color:var(--att,#9a5b00);padding:.45rem 1rem;font-size:.9rem">'
              '⚠︎ <strong>ICEM, prima versione:</strong> importi letti da Mago e non ancora confrontati con i Prospetti Margine Economico.</div>')
    return html.replace("<body>", '<body class="icem">' + avviso, 1)


def vesti(html, azienda):
    html = html.replace("</head>", STILE + "</head>", 1).replace('<span class="agg"', selettore(azienda) + '<span class="agg"', 1)
    if azienda != "icem":
        return html
    for a in ("'/api/", '"/api/', "`/api/"):
        html = html.replace(a, a[0] + "/icem/api/")
    html = html.replace('class="scritta" alt="" src="/design/logo/', 'class="scritta" alt="" src="/design/logo/icem/')
    html = html.replace('src="/design/logo/mark.png"', 'src="/design/logo/icem-mark.png"')
    html = html.replace("capo della commessa (dati di SICIET Commesse)", "capo della commessa (dati di ICEM Commesse)")
    html = html.replace("SICIET HR", "ICEM HR").replace("SICIET Pagamenti", "ICEM Pagamenti")
    return html.replace("<body>", '<body class="icem">', 1)
