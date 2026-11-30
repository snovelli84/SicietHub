"""Genera i loghi di SICIET Commesse nello stile di SICIET ShareDocs: marchio SICIET, filetto verticale e nome in
Oxanium ExtraBold con sfumatura blu -> verde (#1472B8 -> #3C8F8C -> #82BA3A).
Uso:  python3 tools/crea_logo.py OXANIUM_800.ttf      (font statico a peso 800, ricavato da Oxanium[wght].ttf di Google Fonts)
Richiede: pip install pillow fonttools.  Scrive in web/logo/."""
import base64, io, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

R = Path(__file__).resolve().parent.parent / "web/logo"
TESTO, SIGLA = "COMMESSE", "SC"
STOPS = [(0.0, (0x14, 0x72, 0xB8)), (0.5, (0x3C, 0x8F, 0x8C)), (1.0, (0x82, 0xBA, 0x3A))]
SPAZIO = 0.105            # spaziatura tra le lettere, in em (come ShareDocs: 2 px su 19 px)


def colore(t):
    for (a, ca), (b, cb) in zip(STOPS, STOPS[1:]):
        if t <= b:
            u = (t - a) / (b - a)
            return tuple(round(ca[i] + (cb[i] - ca[i]) * u) for i in range(3))
    return STOPS[-1][1]


def sfumatura(w, h, verticale=False):
    im = Image.new("RGBA", (w, h))
    px = im.load()
    for x in range(w):
        for y in range(h):
            px[x, y] = colore((y / max(h - 1, 1)) if verticale else (x / max(w - 1, 1))) + (255,)
    return im


def testo_sfumato(font_path, testo, corpo, spazio=SPAZIO):
    f = ImageFont.truetype(str(font_path), corpo)
    larg = [f.getlength(c) for c in testo]
    w = int(sum(larg) + spazio * corpo * (len(testo) - 1)) + 4
    asc, desc = f.getmetrics()
    mask = Image.new("L", (w, asc + desc + 4), 0)
    d = ImageDraw.Draw(mask)
    x = 2
    for c, l in zip(testo, larg):
        d.text((x, 2), c, font=f, fill=255); x += l + spazio * corpo
    box = mask.getbbox()
    mask = mask.crop(box)
    out = sfumatura(mask.width, mask.height)
    out.putalpha(mask)
    return out


def percorso_svg(font_path, testo, altezza):
    """Scritta in contorni (nessun font richiesto): restituisce (d, larghezza) con altezza delle maiuscole = altezza."""
    f = TTFont(font_path); gs = f.getGlyphSet(); cmap = f.getBestCmap(); upm = f["head"].unitsPerEm
    cap = f["OS/2"].sCapHeight or 0.7 * upm
    k = altezza / cap
    x, parti = 0.0, []
    for c in testo:
        g = gs[cmap[ord(c)]]
        pen = SVGPathPen(gs, ntos=lambda v: f"{v:.1f}")
        g.draw(TransformPen(pen, (k, 0, 0, -k, x, altezza)))
        parti.append(pen.getCommands())
        x += g.width * k + SPAZIO * upm * k
    return " ".join(parti), x - SPAZIO * upm * k


def incolla(base, im, xy):
    base.alpha_composite(im, xy)


def main(font):
    marchio = Image.open(R / "siciet-mark.png").convert("RGBA")
    # ---- lockup orizzontale: marchio | filetto | nome
    H = 170
    mk = marchio.resize((round(marchio.width * H / marchio.height), H), Image.LANCZOS)
    nome = testo_sfumato(font, TESTO, 120)
    nome = nome.resize((round(nome.width * 100 / nome.height), 100), Image.LANCZOS)
    gap = 40
    W = mk.width + gap + 6 + gap + nome.width
    lk = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    incolla(lk, mk, (0, 0))
    filo = sfumatura(6, 120, verticale=True)
    incolla(lk, filo, (mk.width + gap, (H - 120) // 2))
    incolla(lk, nome, (mk.width + gap + 6 + gap, (H - nome.height) // 2))
    lk.save(R / "lockup.png")
    # ---- logo in pila (marchio sopra, nome sotto), fondo bianco
    LW, LH = 800, 480
    lg = Image.new("RGBA", (LW, LH), (255, 255, 255, 255))
    m2 = marchio.resize((560, round(marchio.height * 560 / marchio.width)), Image.LANCZOS)
    n2 = testo_sfumato(font, TESTO, 150); n2 = n2.resize((min(LW - 20, n2.width), round(n2.height * min(LW - 20, n2.width) / n2.width)), Image.LANCZOS)
    incolla(lg, m2, ((LW - m2.width) // 2, 10)); incolla(lg, n2, ((LW - n2.width) // 2, 10 + m2.height + 28))
    lg.convert("RGB").save(R / "logo.png")
    # ---- icone con monogramma «SC»
    def icona(px, margine):
        base = Image.new("RGB", (px, px), (255, 255, 255))
        mono = testo_sfumato(font, SIGLA, 600)
        lato = px * (1 - 2 * margine)
        s = min(lato / mono.width, lato * 0.62 / mono.height)
        mono = mono.resize((round(mono.width * s), round(mono.height * s)), Image.LANCZOS)
        a = base.convert("RGBA"); a.alpha_composite(mono, ((px - mono.width) // 2, (px - mono.height) // 2))
        return a.convert("RGB")
    icona(512, .19).save(R / "icon-512.png"); icona(192, .19).save(R / "icon-192.png")
    icona(512, .30).save(R / "icon-maskable-512.png"); icona(180, .19).save(R / "apple-touch-icon.png"); icona(32, .08).save(R / "favicon-32.png")
    # ---- SVG autonomo (marchio incorporato, nome in contorni): per la testata della dashboard
    d, w = percorso_svg(font, TESTO, 100)
    buf = io.BytesIO(); marchio.resize((round(marchio.width * 120 / marchio.height), 120), Image.LANCZOS).save(buf, "PNG", optimize=True)
    mk64 = base64.b64encode(buf.getvalue()).decode()
    (R / "mark_120.b64").write_text(mk64)
    grad = '<linearGradient id="g" x1="0" x2="1" y1="0" y2="0">' + "".join(f'<stop offset="{o}" stop-color="#{c[0]:02X}{c[1]:02X}{c[2]:02X}"/>' for o, c in STOPS) + "</linearGradient>"
    (R / "scritta.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} 100" role="img" aria-label="Commesse"><defs>{grad}</defs><path fill="url(#g)" d="{d}"/></svg>')
    print("scritta", round(w), "x 100; marchio base64", len(mk64), "caratteri")


if __name__ == "__main__":
    main(sys.argv[1])
