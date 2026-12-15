"""Costruisce le tabelle dei costi generali dai saldi letti da Mago (funzioni pure, provate senza Mago)."""
from collections import defaultdict

IMPOSTE = "0620"            # classe «Imposte sul reddito»: esclusa dal totale «senza imposte»


def costruisci(letto, anni, periodo, con_imposte, volume, oggi):
    """letto: risultato di mago.leggi; anni: anni a confronto (il primo è quello principale); periodo:
    "default" (anno in corso dal 1/1 a oggi, anni passati interi), "intero" (tutti interi), "stesso" (dal 1/1 allo stesso giorno di ogni anno),
    "custom" (stessi giorni dell'anno, da dal ad al, per ogni anno); volume: {anno: {valore, fonte, ...}}. Importi positivi = costi."""
    def scegli(anno, intero, fino, nel):
        return {"default": fino if anno == oggi.year else intero, "intero": intero, "stesso": fino, "custom": nel}[periodo]
    per_conto = defaultdict(lambda: defaultdict(float))      # conto -> anno -> importo del periodo
    interi = defaultdict(lambda: defaultdict(float))
    mensili = defaultdict(lambda: defaultdict(lambda: [0.0] * 12))   # anno -> imposte? -> mesi
    for conto, anno, mese, intero, fino, nel in letto["saldi"]:
        if conto not in letto["conti"]:
            continue
        per_conto[conto][anno] += scegli(anno, intero, fino, nel)
        interi[conto][anno] += intero
        mensili[anno][conto[:4] == IMPOSTE][mese - 1] += intero
    classi = defaultdict(list)
    for conto in sorted(letto["conti"]):
        if not any(abs(per_conto[conto].get(a, 0)) >= 0.005 or abs(interi[conto].get(a, 0)) >= 0.005 for a in anni):
            continue                                          # conti senza movimenti negli anni scelti non si mostrano
        d, dis, _ = letto["conti"][conto]
        classi[conto[:4]].append(dict(conto=conto, descrizione=d, disabilitato=dis,
                                      valori={a: round(per_conto[conto].get(a, 0), 2) for a in anni},
                                      interi={a: round(interi[conto].get(a, 0), 2) for a in anni}))
    out_classi, tot, tot_int = [], defaultdict(float), defaultdict(float)
    for codice in sorted(classi):
        conti = classi[codice]
        tot_classe = {a: round(sum(c["valori"][a] for c in conti), 2) for a in anni}
        tot_classe_int = {a: round(sum(c["interi"][a] for c in conti), 2) for a in anni}
        imp = codice == IMPOSTE
        out_classi.append(dict(codice=codice, descrizione=letto["classi"].get(codice, codice), imposte=imp, conti=conti, totali=tot_classe, totali_interi=tot_classe_int))
        if con_imposte or not imp:
            for a in anni:
                tot[a] += tot_classe[a]
                tot_int[a] += sum(interi[c["conto"]].get(a, 0) for c in conti)
    incidenza = {}
    for a in anni:
        v = (volume.get(a) or {}).get("valore")
        incidenza[a] = round(tot_int[a] / v * 100, 2) if v else None
    mens = {a: [round(m, 2) for m in mensili[a][False]] for a in anni}      # sempre senza imposte sul reddito: si contabilizzano a fine anno e schiaccerebbero il grafico
    return dict(classi=out_classi, totale={a: round(tot[a], 2) for a in anni}, totale_intero={a: round(tot_int[a], 2) for a in anni},
                incidenza=incidenza, mensile=mens)


def anni_disponibili(letto):
    return sorted({s[1] for s in letto["saldi"]})
