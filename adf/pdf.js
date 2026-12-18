"use strict";
/* SICIET ADF – PDF del rapporto di lavoro, costruito sul telefono (nessuna libreria, funziona anche senza rete).
   Un solo PDF: rapporto con firma, poi le foto con data e posizione. Testo Helvetica, foto JPEG. */
const PDFLIB = (() => {
  const H = 842, L = 595;
  // larghezze Helvetica (AFM) dei caratteri 32..126, in millesimi di corpo
  const W = [278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,
    667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,
    556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584];
  const WIN = { "€": 0x80, "‚": 0x82, "„": 0x84, "…": 0x85, "‘": 0x91, "’": 0x92, "“": 0x93, "”": 0x94, "•": 0x95, "–": 0x96, "—": 0x97, "\u00a0": 0x20 };
  const byte = ch => { if(WIN[ch] != null) return WIN[ch]; const c = ch.codePointAt(0); return c < 256 && c >= 32 ? c : 63; };
  const larg = (s, pt, b) => { let t = 0; for(const ch of s){ const c = ch.codePointAt(0); t += c >= 32 && c <= 126 ? W[c - 32] : 556; } return t * pt / 1000 * (b ? 1.07 : 1); };
  const esc = s => { let o = ""; for(const ch of s){ const c = String.fromCharCode(byte(ch)); o += c === "(" || c === ")" || c === "\\" ? "\\" + c : c; } return o; };
  const col = c => c.map(v => (v / 255).toFixed(3)).join(" ");
  const n2 = v => v.toFixed(2);

  /* spezza il testo in righe che stanno nella larghezza data */
  function righe(testo, maxL, pt, b){
    const out = [];
    for(const par of String(testo ?? "").replace(/\r/g, "").split("\n")){
      let riga = "";
      for(let parola of par.split(/\s+/).filter(Boolean)){
        while(larg(parola, pt, b) > maxL){            // parola più lunga della riga: si spezza
          let k = parola.length; while(k > 1 && larg(parola.slice(0, k), pt, b) > maxL) k--;
          if(riga){ out.push(riga); riga = ""; }
          out.push(parola.slice(0, k)); parola = parola.slice(k);
        }
        const prova = riga ? riga + " " + parola : parola;
        if(larg(prova, pt, b) <= maxL) riga = prova; else { out.push(riga); riga = parola; }
      }
      out.push(riga);
    }
    return out;
  }

  class Doc {
    constructor(){ this.pagine = []; this.imgs = []; this.nuova(); }
    nuova(){ this.p = { ops: [], xo: new Set(), an: [] }; this.pagine.push(this.p); return this.p; }
    testo(x, y, s, pt = 10, b = false, c = [0, 0, 0]){ this.p.ops.push(`BT ${col(c)} rg /F${1 + (+b)} ${pt} Tf ${n2(x)} ${n2(H - y)} Td (${esc(s)}) Tj ET`); }
    rett(x, y, w, h, riempi, bordo, sp = .6){
      let op = "q ";
      if(riempi) op += `${col(riempi)} rg `; if(bordo) op += `${col(bordo)} RG ${sp} w `;
      op += `${n2(x)} ${n2(H - y - h)} ${n2(w)} ${n2(h)} re ${riempi && bordo ? "B" : riempi ? "f" : "S"} Q`;
      this.p.ops.push(op);
    }
    linea(x1, y1, x2, y2, c = [190, 190, 190], sp = .6){ this.p.ops.push(`q ${col(c)} RG ${sp} w ${n2(x1)} ${n2(H - y1)} m ${n2(x2)} ${n2(H - y2)} l S Q`); }
    img(m, x, y, w, h){
      let i = this.imgs.indexOf(m); if(i < 0) i = this.imgs.push(m) - 1;
      this.p.xo.add(i); this.p.ops.push(`q ${n2(w)} 0 0 ${n2(h)} ${n2(x)} ${n2(H - y - h)} cm /Im${i} Do Q`);
    }
    link(x, y, w, h, url){ this.p.an.push([x, H - y - h, x + w, H - y, url]); }

    build(titolo){
      const parti = []; let lung = 0; const offs = [];
      const bin = s => { const u = new Uint8Array(s.length); for(let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i) & 255; return u; };
      const scrivi = x => { const u = typeof x === "string" ? bin(x) : x; parti.push(u); lung += u.length; };
      const oggetto = (num, corpo) => { offs[num] = lung; scrivi(`${num} 0 obj\n`); for(const c of corpo) scrivi(c); scrivi("\nendobj\n"); };
      const ni = this.imgs.length; let prossimo = 8 + ni; const idPag = [];
      for(const p of this.pagine){ idPag.push({ c: prossimo, p: prossimo + 1, a: p.an.map((_, k) => prossimo + 2 + k) }); prossimo += 2 + p.an.length; }
      scrivi("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n");
      oggetto(1, ["<</Type/Catalog/Pages 2 0 R>>"]);
      oggetto(2, [`<</Type/Pages/Count ${this.pagine.length}/Kids[${idPag.map(x => x.p + " 0 R").join(" ")}]>>`]);
      oggetto(3, ["<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]);
      oggetto(4, ["<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold/Encoding/WinAnsiEncoding>>"]);
      oggetto(6, ["<</Type/Font/Subtype/Type1/BaseFont/Times-Roman/Encoding/WinAnsiEncoding>>"]);
      oggetto(7, ["<</Type/Font/Subtype/Type1/BaseFont/Times-Bold/Encoding/WinAnsiEncoding>>"]);
      oggetto(5, [`<</Title (${esc(titolo)})/Producer (SICIET ADF)>>`]);
      this.imgs.forEach((m, i) => oggetto(8 + i, [`<</Type/XObject/Subtype/Image/Width ${m.w}/Height ${m.h}/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode/Length ${m.dati.length}>>\nstream\n`, m.dati, "\nendstream"]));
      this.pagine.forEach((p, k) => {
        const id = idPag[k], cont = bin(p.ops.join("\n"));
        oggetto(id.c, [`<</Length ${cont.length}>>\nstream\n`, cont, "\nendstream"]);
        const xo = [...p.xo].map(i => `/Im${i} ${8 + i} 0 R`).join(" ");
        oggetto(id.p, [`<</Type/Page/Parent 2 0 R/MediaBox[0 0 ${L} ${H}]/Resources<</Font<</F1 3 0 R/F2 4 0 R/F3 6 0 R/F4 7 0 R>>/XObject<<${xo}>>>>/Contents ${id.c} 0 R` + (id.a.length ? `/Annots[${id.a.map(a => a + " 0 R").join(" ")}]` : "") + ">>"]);
        p.an.forEach((a, j) => oggetto(id.a[j], [`<</Type/Annot/Subtype/Link/Border[0 0 0]/Rect[${a.slice(0, 4).map(n2).join(" ")}]/A<</S/URI/URI (${esc(a[4])})>>>>`]));
      });
      const xref = lung;
      scrivi(`xref\n0 ${prossimo}\n0000000000 65535 f \n`);
      for(let i = 1; i < prossimo; i++) scrivi(String(offs[i]).padStart(10, "0") + " 00000 n \n");
      scrivi(`trailer\n<</Size ${prossimo}/Root 1 0 R/Info 5 0 R>>\nstartxref\n${xref}\n%%EOF\n`);
      return new Blob(parti, { type: "application/pdf" });
    }
  }

  /* immagine qualsiasi -> JPEG (RGB, sfondo bianco) con il lato lungo ridotto a max px */
  async function jpeg(sorgente, max = 1400, q = .78, timbro = null){
    let bmp;
    if(typeof sorgente === "string"){ bmp = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = sorgente; }); }
    else if(window.createImageBitmap){ try { bmp = await createImageBitmap(sorgente); } catch {} }
    if(!bmp){ const u = URL.createObjectURL(sorgente); try { bmp = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = u; }); } finally { URL.revokeObjectURL(u); } }
    const iw = bmp.width, ih = bmp.height, k = Math.min(1, max / Math.max(iw, ih));
    const c = document.createElement("canvas"); c.width = Math.max(1, Math.round(iw * k)); c.height = Math.max(1, Math.round(ih * k));
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(bmp, 0, 0, c.width, c.height);
    if(timbro && timbro.length){                              // coordinate e data scritte sulla foto, in basso a destra
      const pt = Math.max(14, Math.round(c.width * .036)); g.font = `bold ${pt}px Arial, Helvetica, sans-serif`; g.textAlign = "right"; g.textBaseline = "alphabetic";
      g.shadowColor = "rgba(0,0,0,.85)"; g.shadowBlur = pt * .25; g.fillStyle = "#fff";
      timbro.slice().reverse().forEach((t, i) => g.fillText(t, c.width - pt * .6, c.height - pt * .6 - i * pt * 1.2));
    }
    const b = await new Promise(ok => c.toBlob(ok, "image/jpeg", q));
    if(!b) throw new Error("immagine non leggibile");
    return { dati: new Uint8Array(await b.arrayBuffer()), w: c.width, h: c.height };
  }

  return { Doc, jpeg, righe, larg, H, L };
})();

/* ---------- il rapporto: Mod. 7.5.3.7 «Relazione di lavoro» di Acquedotto del Fiora + foto ---------- */
const NERO = [0, 0, 0], GRIGIO = [90, 90, 90], BLU = [20, 70, 160];
const dataIt = s => s ? String(s).slice(0, 10).split("-").reverse().join("/") : "";
const imgDa = src => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
const virg = v => String(v).replace(".", ",");

/* O = intervento (ODL), d = dati del modulo, foto = [{blob, nome, lat, lon, quando}], chi = nome utente. Ritorna {blob, nome}. */
async function costruisciPdf(O, d, foto, chi){
  const { Doc, jpeg, righe, larg, H, L } = PDFLIB;
  const doc = new Doc(), M = 34, W = L - 2 * M;
  const T = (x, y, s, pt = 9, f = 0, c = NERO) => doc.testo(x, y, s, pt, f, c);          // f: 0 Helvetica, 1 Helvetica bold, 2 Times, 3 Times bold
  const scatola = (x, y, w, h, bordo = NERO) => doc.rett(x, y, w, h, null, bordo, .6);
  const centro = (s, x, w, y, pt, f) => T(x + (w - larg(s, pt, f % 2) * (f > 1 ? .93 : 1)) / 2, y, s, pt, f);
  const logoPng = async (k, w) => { const m = await jpeg(LOGHI[k], 600, .92); return [m, w, w * m.h / m.w]; };
  const operatori = [d.caposquadra, d.secondo_tecnico].filter(Boolean).join(" - ");
  const nop = d.n_operatori || ([d.caposquadra, d.secondo_tecnico].filter(Boolean).length || "");
  const campo = (x, y, w, val, pt = 9.5) => { doc.linea(x, y + 3, x + w, y + 3, NERO, .5); if(val) T(x + 2, y, String(val), pt, 0); };

  /* ----- testata ----- */
  const [la, lw, lh] = await logoPng("adf", 70);
  let y = M;
  scatola(M, y, W, 54); doc.linea(M + 100, y, M + 100, y + 54); doc.linea(M + W - 108, y, M + W - 108, y + 54); doc.linea(M + 100, y + 18, M + W - 108, y + 18);
  doc.img(la, M + 16, y + (54 - lh) / 2, lw, lh);
  centro("MODULISTICA SISTEMA DI GESTIONE AZIENDALE", M + 100, W - 208, y + 13, 9.5, 3);
  centro("RELAZIONE DI LAVORO", M + 100, W - 208, y + 33, 12, 3); centro("(da compilare a cura dell'assegnatario)", M + 100, W - 208, y + 47, 9, 2);
  centro("Mod. 7.5.3.7", M + W - 108, 108, y + 15, 11, 3); centro("Rev. 2.0", M + W - 108, 108, y + 29, 8.5, 2); centro("31.08.2016", M + W - 108, 108, y + 41, 8.5, 2);
  y += 74;

  /* ----- descrizione guasto ----- */
  T(M, y, "Descrizione Guasto", 11, 3); doc.linea(M, y + 2, M + 98, y + 2, NERO, .8);
  T(M + W - 128, y, "n°", 10, 3); campo(M + W - 112, y, 112, O.odl, 10);
  y += 18; T(M, y, "Operatore", 8.5, 2); T(M + 190, y, "Tel.", 8.5, 2); T(M + 290, y, "Team Leader", 8.5, 2); T(M + 440, y, "Tel.", 8.5, 2);
  y += 16; T(M + 180, y, "Cod. Imp.to", 8.5, 2); T(M + 300, y, "Loc.", 8.5, 2); campo(M + 322, y, W - 322, O.comune);
  y += 16; T(M, y, "ODA", 8.5, 2); campo(M + 24, y, 110, O.oda); T(M + 150, y, "Impianto", 8.5, 2); campo(M + 188, y, W - 188, O.impianto);
  y += 16; T(M, y, "Descrizione:", 8.5, 2);
  const desc = righe(O.intervento || "", W - 62, 9.5).slice(0, 3);
  scatola(M + 56, y - 10, W - 56, 36, [150, 150, 150]); desc.forEach((r, i) => T(M + 60, y + i * 11, r, 9.5));
  y += 46;

  /* ----- relazione di lavoro ----- */
  T(M, y, "Relazione di lavoro", 11, 3); doc.linea(M, y + 2, M + 105, y + 2, NERO, .8);
  y += 20; T(M, y, "Eseguito da", 8.5, 2);
  const [ls, sw, sh] = await logoPng("siciet", 46); doc.img(ls, M + 62, y - 12, sw, sh);
  T(M + 150, y, "in data", 8.5, 2); campo(M + 180, y, 68, dataIt(d.data)); T(M + 262, y, "Ora inizio", 8.5, 2); campo(M + 300, y, 60, d.ora_inizio); T(M + 392, y, "Ora fine", 8.5, 2); campo(M + 424, y, W - 424, d.ora_fine);
  y += 18; T(M, y, "N.", 8.5, 2); campo(M + 14, y, 24, nop); T(M + 62, y, "operatori", 8.5, 2); campo(M + 94, y, 250, operatori); T(M + 356, y, "Mezzo utilizzato", 8.5, 2); campo(M + 418, y, W - 418, d.mezzo);
  y += 18;

  /* ----- tabella: descrizione dell'intervento ----- */
  const cA = 58, cU = 40, cQ = 40, cD = W - cA - cU - cQ, hT = 16, hD = 236;
  scatola(M, y, W, hT + hD); doc.linea(M, y + hT, M + W, y + hT);
  doc.linea(M + cA, y, M + cA, y + hT + hD); doc.linea(M + cA + cD, y, M + cA + cD, y + hT + hD); doc.linea(M + cA + cD + cU, y, M + cA + cD + cU, y + hT + hD);
  centro("Art.", M, cA, y + 11.5, 9, 3); centro("Descrizione intervento", M + cA, cD, y + 11.5, 9, 3); centro("U.M.", M + cA + cD, cU, y + 11.5, 9, 3); centro("Q.tà", M + cA + cD + cU, cQ, y + 11.5, 9, 3);
  for(let k = 1; k * 17 < hD; k++){ const yy = y + hT + k * 17; doc.linea(M, yy, M + cA, yy, [150, 150, 150], .4); doc.linea(M + cA + cD, yy, M + W, yy, [150, 150, 150], .4); }
  const testo = String(d.attivita || "").trim() + (String(d.materiali || "").trim() ? "\n\nMateriali: " + String(d.materiali).trim() : "");
  let pt = 10, rr = righe(testo, cD - 10, pt);
  for(const p of [9.5, 9, 8.5, 8]){ if(rr.length * (pt + 2.2) <= hD - 8) break; pt = p; rr = righe(testo, cD - 10, pt); }
  const cap = Math.floor((hD - 8) / (pt + 2.2)), resto = rr.length > cap ? rr.slice(cap - 1) : [];
  (resto.length ? rr.slice(0, cap - 1).concat(["… (segue nella pagina successiva)"]) : rr).forEach((r, i) => T(M + cA + 5, y + hT + 12 + i * (pt + 2.2), r, pt));
  y += hT + hD + 12;

  /* ----- macchine e note ----- */
  centro("ATTENZIONE – da compilare in ogni sua parte se vi è ritiro o sostituzione delle macchine per riparazione in officina", M, W, y - 2, 6.5, 2);
  const col = [70, 60, 64, 108, 120, W - 422]; let xs = [M]; col.forEach(c => xs.push(xs[xs.length - 1] + c));
  scatola(M, y + 2, W, 16 + 2 * 26); doc.linea(M, y + 18, M + W, y + 18); doc.linea(M, y + 44, M + W, y + 44);
  xs.slice(1, -1).forEach(x => doc.linea(x, y + 2, x, y + 70));
  ["Macchina", "DDT", "Matr.AdF", "Marca", "Modello", "Peso Kg/Kw/DN/mt"].forEach((t, i) => centro(t, xs[i], col[i], y + 13.5, 8.5, 3));
  centro("Scorta da", xs[0], col[0], y + 28, 6.5, 2); centro("Installare", xs[0], col[0], y + 36, 6.5, 2); centro("Guasta da", xs[0], col[0], y + 54, 6.5, 2); centro("riparare", xs[0], col[0], y + 62, 6.5, 2);
  y += 84; T(M + 2, y, "note:", 8.5, 2);
  const note = righe(d.note || "", W - 40, 9);
  scatola(M + 34, y - 10, W - 34, 30, [150, 150, 150]); note.slice(0, 2).forEach((r, i) => T(M + 38, y + i * 11, r, 9));
  y += 38;

  /* ----- esito e firme ----- */
  T(M, y, "Esito Intervento", 11, 3); doc.linea(M, y + 3, M + W, y + 3, [120, 120, 120], .6);
  y += 22;
  [["Guasto risolto", "GUASTO RISOLTO", M + 70], ["Necessita ulteriore intervento", "NECESSITA ULTERIORE INTERVENTO", M + 185], ["Rimane da rimontare la macchina", "RIMANE DA RIMONTARE LA MACCHINA", M + 370]].forEach(([k, t, x]) => {
    scatola(x, y - 9, 11, 11); if(d.esito === k){ doc.linea(x + 2, y - 7, x + 9, y, NERO, 1.2); doc.linea(x + 9, y - 7, x + 2, y, NERO, 1.2); }
    T(x + 16, y, t, 7, 2);
  });
  y += 26; T(M, y, "X Ditta", 9.5, 2); T(M + 270, y, "X AdF", 9.5, 2);
  let hf = 0;
  if(d.firma){ try { const m = await jpeg(d.firma, 700, .9); hf = Math.min(46, 150 * m.h / m.w); doc.img(m, M + 52, y - 14, 150 * Math.min(1, hf / (150 * m.h / m.w)), hf); } catch {} }
  const ny = y + Math.max(hf, 28) - 8;
  campo(M + 52, ny, 160, d.firmatario || operatori, 9.5); T(M + 52, ny + 10, "COGNOME NOME LEGGIBILE", 5.5, 2); T(M + 220, ny + 10, "FIRMA", 5.5, 2);
  campo(M + 310, ny, 130, ""); T(M + 310, ny + 10, "COGNOME NOME LEGGIBILE", 5.5, 2); T(M + 460, ny + 10, "FIRMA", 5.5, 2);
  y = ny + 30;
  centro("(se non presente l'operatore AdF spuntare la casella e compilare il rigo seguente)", M, W, y, 7.5, 2); scatola(M + W / 2 - 6, y + 4, 12, 12);
  y += 40; T(M, y, "Comunicato esito int a Team Leader o Rep. EEMM", 8, 3); doc.linea(M + 235, y + 2, M + 360, y + 2); T(M + 380, y, "Data", 8, 3); doc.linea(M + 400, y + 2, M + 455, y + 2); T(M + 470, y, "Ora", 8, 3); doc.linea(M + 485, y + 2, M + 525, y + 2);

  /* ----- se la descrizione non stava ----- */
  if(resto.length){
    doc.nuova(); T(M, M + 14, `Relazione di lavoro – ODL ${O.odl} – descrizione dell'intervento (continua)`, 10.5, 1);
    let yy = M + 40; const r2 = righe(resto.join(" ").replace(/\s+/g, " "), W, 10);
    for(const r of r2){ if(yy > H - 50){ doc.nuova(); yy = M + 20; } T(M, yy, r, 10); yy += 13; }
  }

  /* ----- foto: una per pagina, con coordinate e data scritte sulla foto ----- */
  const imm = foto.filter(f => f.blob && f.blob.type !== "application/pdf"), allegati = foto.filter(f => f.blob && f.blob.type === "application/pdf");
  let n = 0;
  for(const f of imm){
    n++; doc.nuova();
    T(M, M + 12, `Foto dell'intervento – ODL ${O.odl} – ${O.comune || ""} ${O.impianto || ""} (${n}/${imm.length})`, 10, 1);
    const la = f.lat != null ? f.lat : d.lat, lo = f.lon != null ? f.lon : d.lon, q = f.quando ? new Date(f.quando) : null;
    const MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
    const timbro = [];
    if(la != null) timbro.push(`${virg(la)}, ${virg(lo)}`);
    if(q) timbro.push(`${q.getDate()} ${MESI[q.getMonth()]} ${q.getFullYear()} ${q.toLocaleTimeString("it-IT")}`);
    try {
      const m = await jpeg(f.blob, 1600, .8, timbro), ax = W, ay = H - M - 34 - 30, r = Math.min(ax / m.w, ay / m.h), w = m.w * r, h = m.h * r;
      doc.img(m, M + (W - w) / 2, M + 24, w, h);
      if(la != null) doc.link(M + (W - w) / 2, M + 24 + h - 40, w, 40, `https://www.google.com/maps?q=${la},${lo}`);
    } catch { T(M, M + 60, "Foto non leggibile", 10, 0, GRIGIO); }
  }
  if(allegati.length){ doc.nuova(); T(M, M + 14, "Altri allegati", 10.5, 1); T(M, M + 34, "File PDF allegati al rapporto, da caricare a parte: " + allegati.map(a => a.nome).join(", "), 9.5, 0); }

  const nome = `Relazione di lavoro ODL ${O.odl} ${O.comune || ""} ${dataIt(d.data).replace(/\//g, "-")}`.replace(/[^\w .\-àèéìòùÀÈÉÌÒÙ]/g, "").replace(/\s+/g, " ").trim() + ".pdf";
  return { blob: doc.build(`Relazione di lavoro ODL ${O.odl}`), nome };
}
