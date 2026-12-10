"""Genera le scritte SVG dei servizi SICIET (Oxanium ExtraBold, sfumatura blu → verde) come tracciati vettoriali.
Uso:  python genera_scritte.py oxanium.ttf     (il font è la variabile Oxanium di Google Fonts, licenza OFL)
Le scritte finiscono in logo/<nome>.svg; si usano con il marchio nel «lockup» di siciet.css."""
import sys
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

SERVIZI = {"commesse": "COMMESSE", "cashflow": "CASHFLOW", "pagamenti": "PAGAMENTI", "energia": "ENERGIA",
           "costi-generali": "COSTI GENERALI", "timbrature": "TIMBRATURE", "icem": "ICEM",
           "pdr": "PDR 125", "hr": "HR", "interventi": "INTERVENTI FIORA", "spedizioni": "SPEDIZIONI",
           "apertura": "APERTURA", "lisl": "LISL", "aria": "ARIA", "adf": "ADF"}
SPAZIO_LETTERE = 0.1525     # in frazione dell'altezza delle maiuscole (tolto il vuoto già nel font)

def scritta(font, testo):
    gs, cmap = font.getGlyphSet(), font.getBestCmap()
    h = font["OS/2"].sCapHeight
    k = 100.0 / h
    x, parti = 0.0, []
    for ch in testo:
        if ch == " ":
            x += 0.45 * 100 + 0.0
            continue
        nome = cmap[ord(ch)]
        pen = SVGPathPen(gs, ntos=lambda v: f"{v:.1f}")
        gs[nome].draw(TransformPen(pen, (k, 0, 0, -k, x, 100.0)))
        parti.append(pen.getCommands())
        x += gs[nome].width * k + SPAZIO_LETTERE * 100
    larghezza = x - SPAZIO_LETTERE * 100
    return larghezza, " ".join(parti)

def main():
    font = instantiateVariableFont(TTFont(sys.argv[1]), {"wght": 800})
    out = Path(__file__).resolve().parent / "logo"
    for nome, testo in SERVIZI.items():
        w, d = scritta(font, testo)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} 100" role="img" aria-label="{testo.title()}">'
               '<defs><linearGradient id="g" x1="0" x2="1" y1="0" y2="0"><stop offset="0.0" stop-color="#1472B8"/>'
               '<stop offset="0.5" stop-color="#3C8F8C"/><stop offset="1.0" stop-color="#82BA3A"/></linearGradient></defs>'
               f'<path fill="url(#g)" d="{d}"/></svg>')
        (out / f"{nome}.svg").write_text(svg, encoding="utf-8")
        print(nome, f"{w:.0f}x100")
        if nome != "icem":          # le stesse scritte per ICEM, nel blu del suo marchio
            (out / "icem" / f"{nome}.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} 100" role="img" aria-label="{testo.title()}">'
                f'<path fill="#0F70B7" d="{d}"/></svg>', encoding="utf-8")

main()
