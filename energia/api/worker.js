/*
 * SICIET ENERGIA – SERVIZIO DI ARCHIVIO DEI DATI ENERGETICI
 * ---------------------------------------------------------
 * La pagina hub.siciet.it/energia manda a questo servizio i dati inseriti mese
 * per mese (elettricità, gas, carburanti, fotovoltaico, km dei mezzi, valori
 * della scheda di monitoraggio) e li rilegge da qualsiasi dispositivo, così
 * tutti vedono la dashboard aggiornata. Vedi energia/README.md.
 *
 * È un Cloudflare Worker: il file si incolla così com'è nell'editor di Cloudflare.
 * I dati stanno in un database D1 collegato al worker con il nome DB; la tabella
 * viene creata da sola al primo uso.
 *
 * Impostazioni:
 *   DB         (associazione D1, obbligatoria) database dei dati energetici
 *   PASSWORD   (segreto, obbligatorio) password da dare a chi inserisce o consulta i dati:
 *              senza password corretta non si legge e non si scrive nulla
 *   ORIGIN     (facoltativo) sito autorizzato a chiamare il servizio, es. https://hub.siciet.it
 *
 * Richieste (tutte con intestazione X-Password):
 *   GET   /ping            verifica servizio e password
 *   GET   /dati?da=n       voci modificate dopo il momento n (0 = tutte) → { voci, ora }
 *   POST  /dati            { voci: [{ tipo, chiave, dati }], operatore }: salva o aggiorna le
 *                          voci; dati = null elimina la voce
 *
 * Una voce è { tipo, chiave, dati, operatore, quando }. I tipi sono:
 *   mensile   riga di consumo di un vettore (chiave anno|mese|vettore)
 *   el, gas   dettaglio della bolletta (chiave anno|mese)
 *   fv        fotovoltaico del mese, impianto 20 kW (chiave anno|mese)
 *   fv30      produzione del mese dell'impianto 30 kW (chiave anno|mese)
 *   acqua     fattura dell'acqua (chiave: numero fattura)
 *   carbtx    transazioni delle carte carburante di un mese per fonte (chiave anno|mese|fonte)
 *   km        km del mese per benzina, gasolio ed elettrico (chiave anno|mese)
 *   scheda    valore dell'indicatore nella scheda di monitoraggio (chiave posizione|anno)
 *   base      dati fissi (siti, flotta, note…) caricati con l'importazione del file
 * Se due dispositivi salvano la stessa voce vale l'ultima arrivata.
 *
 * Letture inviate da chi non ha la password (pagina /letture/, senza accesso ai dati):
 *   GET   /invio/ultime?tipo=  (senza password) ultima lettura nota di quel tipo, solo come indicazione
 *   POST  /invio           (senza password) { tipo: fv | gas | acqua, nome, data, valori, nota, conferma }
 *                          salva la lettura come «nuova» in una tabella a parte, senza toccare i dati.
 *                          Risponde solo ok oppure avvisi; non restituisce nessun dato.
 *   GET   /invii?stato=    (con password) elenco delle letture ricevute (nuova | accettata | rifiutata)
 *   POST  /invii/modifica  (con password) { id, data, nota, valori }: corregge una lettura ancora «nuova»
 *   POST  /invii/esito     (con password) { id, stato: accettata | rifiutata }
 * Le letture ricevute diventano dati solo quando qualcuno le accetta dalla pagina SICIET Energia.
 */

const MB = 1024 * 1024;
const TIPI = ["mensile", "el", "gas", "fv", "fv30", "acqua", "carbtx", "km", "scheda", "base"];
const MAX_VOCI = 600;       // voci per richiesta
const MAX_DATI = 1.5 * MB;  // dimensione di una voce

class Errore extends Error {
  constructor(status, msg){ super(msg); this.status = status; }
}

function cors(env){
  return {
    "Access-Control-Allow-Origin": env.ORIGIN || "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "X-Password, Content-Type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin"
  };
}
function json(env, status, obj){
  return new Response(JSON.stringify(obj), {
    status,
    headers: Object.assign({ "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" }, cors(env))
  });
}

// Confronto a tempo costante, per non far indovinare la password un carattere alla volta.
function uguale(a, b){
  a = String(a || ""); b = String(b || "");
  let diff = a.length ^ b.length;
  for(let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0 && b.length > 0;
}

function testo(v, max){
  if(v === undefined || v === null) return "";
  if(typeof v !== "string" && typeof v !== "number") throw new Errore(400, "Dati non validi.");
  v = String(v).replace(/[\u0000-\u001f]/g, " ").trim();
  if(v.length > (max || 300)) throw new Errore(400, "Testo troppo lungo.");
  return v;
}
async function corpo(request, max){
  const t = await request.text();
  if(t.length > max) throw new Errore(413, "Richiesta troppo grande.");
  try{ return JSON.parse(t); }catch(_){ throw new Errore(400, "Dati non validi."); }
}

let tabellePronte = false;
async function tabelle(db){
  if(tabellePronte) return;
  await db.batch([
    db.prepare("CREATE TABLE IF NOT EXISTS invii (id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, nome TEXT NOT NULL, data TEXT NOT NULL, valori TEXT NOT NULL, nota TEXT NOT NULL DEFAULT '', avvisi TEXT NOT NULL DEFAULT '', stato TEXT NOT NULL DEFAULT 'nuova', ip TEXT NOT NULL DEFAULT '', quando TEXT NOT NULL, esito_quando TEXT NOT NULL DEFAULT '', esito_da TEXT NOT NULL DEFAULT '')"),
    db.prepare("CREATE INDEX IF NOT EXISTS invii_stato ON invii (stato, id)"),
    db.prepare("CREATE TABLE IF NOT EXISTS voci (tipo TEXT NOT NULL, chiave TEXT NOT NULL, dati TEXT NOT NULL, eliminata INTEGER NOT NULL DEFAULT 0, operatore TEXT NOT NULL DEFAULT '', quando TEXT NOT NULL, agg INTEGER NOT NULL, PRIMARY KEY (tipo, chiave))"),
    db.prepare("CREATE INDEX IF NOT EXISTS voci_agg ON voci (agg)")
  ]);
  tabellePronte = true;
}

function voce(v){
  if(!v || typeof v !== "object") throw new Errore(400, "Voce non valida.");
  if(TIPI.indexOf(v.tipo) < 0) throw new Errore(400, "Tipo di voce sconosciuto.");
  const chiave = testo(v.chiave, 200);
  if(!chiave) throw new Errore(400, "Voce senza chiave.");
  if(v.dati === null || v.dati === undefined) return { tipo: v.tipo, chiave, dati: "null", eliminata: 1 };
  if(typeof v.dati !== "object") throw new Errore(400, "Dati della voce non validi.");
  const dati = JSON.stringify(v.dati);
  if(dati.length > MAX_DATI) throw new Errore(413, "Voce troppo grande.");
  return { tipo: v.tipo, chiave, dati, eliminata: 0 };
}

/* ---------- letture inviate da chi non ha la password ---------- */
const MAX_INVII_ORA = 15;      // per indirizzo
const MAX_INVII_NUOVI = 400;   // letture in attesa
const LIM_FV = { i20: { prod: 6000, imm: 4000, prel: 9000, pprel: 500 }, i30: { prod: 9000, imm: 9000, prel: 500, pprel: 500 } };
const LIM_SUB = 6000, LIM_GAS = 1500, LIM_ACQUA = 1000;
const FASCE = [0, 1, 2];

function numero(v, max, nome){
  if(typeof v !== "number" || !isFinite(v) || v < 0 || v > max) throw new Errore(400, "Valore non valido: " + nome + ".");
  return Math.round(v * 1000) / 1000;
}
function validaInvio(d){
  const tipo = d.tipo;
  if(["fv", "gas", "acqua"].indexOf(tipo) < 0) throw new Errore(400, "Tipo di lettura non valido.");
  const nome = testo(d.nome, 60).replace(/\s+/g, " ");
  if(nome.length < 3) throw new Errore(400, "Scrivi il tuo nome e cognome.");
  const data = testo(d.data, 10);
  if(!/^\d{4}-\d\d-\d\d$/.test(data) || isNaN(Date.parse(data + "T00:00:00Z"))) throw new Errore(400, "Data non valida.");
  const g = (Date.parse(data + "T00:00:00Z") - Date.now()) / 864e5;
  if(g > 1) throw new Errore(400, "La data non può essere nel futuro.");
  if(g < -45) throw new Errore(400, "La data è troppo vecchia (oltre 45 giorni).");
  const nota = testo(d.nota, 200);
  const v = d.valori;
  if(!v || typeof v !== "object") throw new Errore(400, "Mancano i valori della lettura.");
  const valori = {};
  if(tipo === "fv"){
    let n = 0;
    ["i20", "i30"].forEach(imp => {
      if(!v[imp]) return;
      const o = {};
      ["prod", "pprel", "imm", "prel"].forEach(gr => {
        const a = v[imp][gr];
        if(a == null) return;
        if(!Array.isArray(a) || a.length !== 3) throw new Errore(400, "Servono tutte e tre le fasce (F1, F2, F3).");
        o[gr] = a.map((x, i) => numero(x, 99999999, imp + " " + gr + " A" + (i + 1)));
        n++;
      });
      if(Object.keys(o).length) valori[imp] = o;
    });
    if(v.sub){
      const sub = {};
      ["uffici", "off1", "off2"].forEach(k => { if(v.sub[k] != null){ sub[k] = numero(v.sub[k], 99999999, k); n++; } });
      if(Object.keys(sub).length) valori.sub = sub;
    }
    if(!n) throw new Errore(400, "Inserisci almeno una lettura.");
    // mese a cui si riferiscono i valori (lettura del «periodo precedente» del contatore)
    let per = v.periodo;
    if(per == null){
      const d0 = new Date(data + "T00:00:00Z");
      per = new Date(Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth() - 1, 1)).toISOString().slice(0, 7);
    }
    if(typeof per !== "string" || !/^\d{4}-(0[1-9]|1[0-2])$/.test(per)) throw new Errore(400, "Mese di riferimento non valido.");
    const oggi = new Date(), cur = oggi.getUTCFullYear() * 12 + oggi.getUTCMonth(), pm = Number(per.slice(0, 4)) * 12 + Number(per.slice(5, 7)) - 1;
    if(pm > cur) throw new Errore(400, "Il mese di riferimento non può essere nel futuro.");
    if(pm < cur - 4) throw new Errore(400, "Il mese di riferimento è troppo vecchio.");
    valori.periodo = per;
  }else{
    valori.lettura = numero(v.lettura, 99999999, "lettura");
    if(!(valori.lettura > 0)) throw new Errore(400, "Inserisci la lettura del contatore.");
  }
  return { tipo, nome, data, nota, valori };
}
// ultimo valore noto per confronto: dalle letture già ricevute (non rifiutate) e da quelle già nei dati
async function ultimoNoto(db, tipo){
  let best = null;
  try{
    if(tipo === "fv"){
      // le letture dell'elettricità sono del «periodo precedente» (valori a fine mese): si confrontano per mese di riferimento
      const r = await db.prepare("SELECT data, valori FROM invii WHERE tipo = 'fv' AND stato != 'rifiutata' ORDER BY id DESC LIMIT 30").all();
      r.results.forEach(x => {
        const val = JSON.parse(x.valori), per = val.periodo || x.data.slice(0, 7);
        if(!best || per > best.periodo) best = { data: x.data, esatta: true, periodo: per, valori: val };
      });
      const x = await db.prepare("SELECT dati FROM voci WHERE tipo = 'base' AND chiave = 'letture_fv' AND eliminata = 0").all();
      if(x.results.length){
        const arr = (JSON.parse(x.results[0].dati) || {}).v || [];
        const u = arr.slice().sort((a, b) => a.anno * 12 + a.mese - b.anno * 12 - b.mese).pop();
        if(u){
          const per = u.anno + "-" + String(u.mese).padStart(2, "0"), val = {};
          ["i20", "i30"].forEach(imp => { if(u[imp]){ val[imp] = {}; ["prod", "pprel", "imm", "prel"].forEach(gr => { if(u[imp][gr] && u[imp][gr].a) val[imp][gr] = u[imp][gr].a; }); } });
          if(u.sub) val.sub = u.sub;
          if(!best || per >= best.periodo) best = { data: u.data || per + "-01", esatta: !!u.data, periodo: per, valori: val };
        }
      }
    }else{
      const r = await db.prepare("SELECT data, valori FROM invii WHERE tipo = ?1 AND stato != 'rifiutata' ORDER BY data DESC, id DESC LIMIT 1").bind(tipo).all();
      if(r.results.length) best = { data: r.results[0].data, valori: JSON.parse(r.results[0].valori) };
      const chiave = tipo === "acqua" ? "acqua_letture" : "gas_letture";
      const x = await db.prepare("SELECT dati FROM voci WHERE tipo = 'base' AND chiave = ?1 AND eliminata = 0").bind(chiave).all();
      if(x.results.length){
        const arr = (JSON.parse(x.results[0].dati) || {}).v || [];
        const u = arr.slice().sort((a, b) => a.data.localeCompare(b.data)).pop();
        if(u && (!best || u.data >= best.data)) best = { data: u.data, valori: { lettura: u.lettura } };
      }
    }
  }catch(_){ /* il confronto è solo un aiuto: se i dati non si leggono si va avanti */ }
  return best;
}
// ultima lettura nota di ciascun contatore interno (può essere in un mese diverso dall'ultima lettura dei contatori principali)
async function ultimiSub(db){
  const chiavi = ["uffici", "off1", "off2"], cand = [], mm = (a, m) => a + "-" + String(m).padStart(2, "0");
  try{
    const r = await db.prepare("SELECT data, valori FROM invii WHERE tipo = 'fv' AND stato != 'rifiutata' ORDER BY id DESC LIMIT 60").all();
    r.results.forEach(x => {
      const val = JSON.parse(x.valori), per = val.periodo || x.data.slice(0, 7);
      if(val.sub) chiavi.forEach(k => { if(typeof val.sub[k] === "number") cand.push({ k, valore: val.sub[k], data: x.data, esatta: true, periodo: per }); });
    });
    const x = await db.prepare("SELECT dati FROM voci WHERE tipo = 'base' AND chiave = 'letture_fv' AND eliminata = 0").all();
    if(x.results.length) ((JSON.parse(x.results[0].dati) || {}).v || []).forEach(u => {
      if(u.sub) chiavi.forEach(k => { if(typeof u.sub[k] === "number") cand.push({ k, valore: u.sub[k], data: u.data || mm(u.anno, u.mese) + "-01", esatta: !!u.data, periodo: mm(u.anno, u.mese) }); });
    });
  }catch(_){ /* solo un aiuto */ }
  const out = {};
  chiavi.forEach(k => {
    const c = cand.filter(z => z.k === k).sort((a, b) => a.periodo.localeCompare(b.periodo) || a.data.localeCompare(b.data)).pop();
    if(c) out[k] = { valore: c.valore, data: c.data, esatta: c.esatta, periodo: c.periodo };
  });
  return out;
}
const somma = a => a.reduce((x, y) => x + y, 0);
/* coerenza tra i contatori di uno stesso impianto, sui consumi del periodo (lettura nuova meno ultima nota):
   l'energia immessa non può superare quella prodotta e il prelievo del contatore di produzione non può superare
   quello del contatore di immissione. Si tollera un piccolo scarto (arrotondamenti dei contatori). */
const TOL_ASS = 10, TOL_REL = 0.005;
const eccede = (a, b) => a - b > Math.max(TOL_ASS, Math.max(a, b) * TOL_REL);
function incoerenze(inv, prec){
  const err = [];
  if(inv.tipo !== "fv" || !prec) return err;
  const v = inv.valori, p = prec.valori;
  const delta = (imp, gr) => (v[imp] && v[imp][gr] && p[imp] && p[imp][gr]) ? somma(v[imp][gr]) - somma(p[imp][gr]) : null;
  ["i20", "i30"].forEach(imp => {
    const nome = imp === "i20" ? "Impianto 20 kW" : "Impianto 30 kW";
    const prod = delta(imp, "prod"), imm = delta(imp, "imm"), pp = delta(imp, "pprel"), pl = delta(imp, "prel");
    if(prod != null && imm != null && prod >= 0 && imm >= 0 && eccede(imm, prod))
      err.push(nome + ": l'energia immessa in rete (contatore di immissione) risulta maggiore dell'energia prodotta (contatore di produzione). Ricontrolla le letture dei due contatori.");
    if(pp != null && pl != null && pp >= 0 && pl >= 0 && eccede(pp, pl))
      err.push(nome + ": il prelievo del contatore di produzione risulta maggiore del prelievo del contatore di immissione. Ricontrolla le letture dei due contatori.");
  });
  return err;
}
function avvisiInvio(inv, prec){
  const av = [];
  if(!prec) return av;
  const v = inv.valori, p = prec.valori;
  if(inv.tipo === "fv"){
    ["i20", "i30"].forEach(imp => ["prod", "pprel", "imm", "prel"].forEach(gr => {
      if(!(v[imp] && v[imp][gr] && p[imp] && p[imp][gr])) return;
      const d = somma(v[imp][gr]) - somma(p[imp][gr]);
      const nome = (imp === "i20" ? "Impianto 20 kW" : "Impianto 30 kW") + ", " + (gr === "prod" ? "produzione" : gr === "pprel" ? "prelievo del contatore di produzione" : gr === "imm" ? "immissione" : "prelievo del contatore di immissione");
      if(d < 0) av.push(nome + ": la lettura è più bassa dell'ultima ricevuta. Ricontrolla le cifre.");
      else if(d > LIM_FV[imp][gr]) av.push(nome + ": la lettura è molto più alta dell'ultima ricevuta. Ricontrolla le cifre.");
    }));
    const nomi = { uffici: "Contatore uffici", off1: "Contatore officina 1", off2: "Contatore officina 2" };
    if(v.sub && p.sub) Object.keys(v.sub).forEach(k => {
      if(typeof p.sub[k] !== "number") return;
      const d = v.sub[k] - p.sub[k];
      if(d < 0) av.push(nomi[k] + ": la lettura è più bassa dell'ultima ricevuta. Ricontrolla le cifre.");
      else if(d > LIM_SUB) av.push(nomi[k] + ": la lettura è molto più alta dell'ultima ricevuta. Ricontrolla le cifre.");
    });
  }else if(typeof p.lettura === "number"){
    const d = v.lettura - p.lettura, lim = inv.tipo === "gas" ? LIM_GAS : LIM_ACQUA;
    if(d < 0) av.push("La lettura è più bassa dell'ultima ricevuta. Ricontrolla le cifre.");
    else if(d > lim) av.push("La lettura è molto più alta dell'ultima ricevuta. Ricontrolla le cifre (virgola dei decimali?).");
  }
  return av;
}
async function invio(request, env, db){
  const d = await corpo(request, 20 * 1024);
  if(!d || typeof d !== "object") throw new Errore(400, "Dati non validi.");
  if(d.sito) return json(env, 200, { ok: true });          // campo trappola per i programmi automatici
  const inv = validaInvio(d);
  const ip = (request.headers.get("CF-Connecting-IP") || "").slice(0, 64);
  const da = new Date(Date.now() - 3600 * 1000).toISOString();
  const c = await db.prepare("SELECT COUNT(*) AS n FROM invii WHERE ip = ?1 AND quando > ?2").bind(ip, da).all();
  if(c.results[0].n >= MAX_INVII_ORA) throw new Errore(429, "Troppi invii: riprova più tardi.");
  const t = await db.prepare("SELECT COUNT(*) AS n FROM invii WHERE stato = 'nuova'").all();
  if(t.results[0].n >= MAX_INVII_NUOVI) throw new Errore(429, "Ci sono troppe letture in attesa: avvisa chi gestisce i dati.");
  const prec = await ultimoNoto(db, inv.tipo);
  const errori = incoerenze(inv, prec);
  if(errori.length) return json(env, 200, { ok: false, errori });   // non si può inviare: le cifre non sono coerenti
  const avvisi = avvisiInvio(inv, prec);
  if(avvisi.length && d.conferma !== true) return json(env, 200, { ok: false, avvisi });
  await db.prepare("INSERT INTO invii (tipo, nome, data, valori, nota, avvisi, ip, quando) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)")
    .bind(inv.tipo, inv.nome, inv.data, JSON.stringify(inv.valori), inv.nota, avvisi.join(" "), ip, new Date().toISOString()).run();
  return json(env, 200, { ok: true });
}

async function handle(request, env){
  if(request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(env) });
  try{
    if(!env.DB || !env.PASSWORD) throw new Errore(500, "Servizio non configurato: mancano il database (DB) o la password (PASSWORD).");
    const url = new URL(request.url), db = env.DB, m = request.method;
    const p = url.pathname.replace(/^\/+|\/+$/g, "").split("/");
    if(p[0] === "api") p.shift();
    // unica rotta senza password: l'invio di una lettura (finisce in una coda, non nei dati)
    if(p[0] === "invio"){
      await tabelle(db);
      if(m === "GET" && p[1] === "ultime"){
        // ultima lettura nota, solo come indicazione per chi inserisce (valori del contatore, nessun altro dato)
        const tipo = url.searchParams.get("tipo");
        if(["fv", "gas", "acqua"].indexOf(tipo) < 0) throw new Errore(400, "Tipo di lettura non valido.");
        const u = await ultimoNoto(db, tipo);
        const ult = u ? { data: u.data, esatta: u.esatta !== false, periodo: u.periodo || null, valori: u.valori } : null;
        if(ult && tipo === "fv") ult.sub = await ultimiSub(db);
        return json(env, 200, { ok: true, ultima: ult });
      }
      if(m === "GET") return json(env, 200, { ok: true });
      if(m === "POST") return await invio(request, env, db);
      throw new Errore(404, "Richiesta sconosciuta.");
    }
    if(!uguale(request.headers.get("X-Password"), env.PASSWORD)) throw new Errore(401, "Password non corretta.");
    await tabelle(db);

    if(p[0] === "ping" && m === "GET") return json(env, 200, { ok: true });
    if(p[0] === "invii"){
      if(m === "GET"){
        const st = ["nuova", "accettata", "rifiutata"].indexOf(url.searchParams.get("stato")) >= 0 ? url.searchParams.get("stato") : "nuova";
        const r = await db.prepare("SELECT id, tipo, nome, data, valori, nota, avvisi, stato, quando FROM invii WHERE stato = ?1 ORDER BY id DESC LIMIT 200").bind(st).all();
        return json(env, 200, { invii: r.results.map(x => Object.assign({}, x, { valori: JSON.parse(x.valori) })) });
      }
      if(m === "POST" && p[1] === "modifica"){
        // correzione di una lettura ricevuta, prima di accettarla (solo con password)
        const d = await corpo(request, 20 * 1024);
        const id = Number(d && d.id);
        if(!Number.isInteger(id)) throw new Errore(400, "Lettura non valida.");
        const riga = await db.prepare("SELECT tipo, nome, avvisi, stato FROM invii WHERE id = ?1").bind(id).all();
        if(!riga.results.length) throw new Errore(404, "Lettura non trovata.");
        if(riga.results[0].stato !== "nuova") throw new Errore(409, "La lettura è già stata accettata o rifiutata.");
        const inv = validaInvio({ tipo: riga.results[0].tipo, nome: riga.results[0].nome, data: d.data, nota: d.nota, valori: d.valori });
        const avv = ((riga.results[0].avvisi ? riga.results[0].avvisi + " · " : "") + "Modificata da " + (testo(d.operatore, 100) || "operatore") + ".").slice(0, 500);
        await db.prepare("UPDATE invii SET data = ?1, valori = ?2, nota = ?3, avvisi = ?4 WHERE id = ?5").bind(inv.data, JSON.stringify(inv.valori), inv.nota, avv, id).run();
        return json(env, 200, { ok: true, avvisi: avv });
      }
      if(m === "POST" && p[1] === "esito"){
        const d = await corpo(request, 4 * 1024);
        const id = Number(d && d.id), stato = d && d.stato;
        if(!Number.isInteger(id) || ["accettata", "rifiutata"].indexOf(stato) < 0) throw new Errore(400, "Esito non valido.");
        await db.prepare("UPDATE invii SET stato = ?1, esito_quando = ?2, esito_da = ?3 WHERE id = ?4").bind(stato, new Date().toISOString(), testo(d.operatore, 100), id).run();
        return json(env, 200, { ok: true });
      }
      throw new Errore(404, "Richiesta sconosciuta.");
    }
    if(p[0] !== "dati") throw new Errore(404, "Richiesta sconosciuta.");

    if(m === "GET"){
      const da = Number(url.searchParams.get("da")) || 0, ora = Date.now();
      const r = await db.prepare("SELECT tipo, chiave, dati, eliminata, operatore, quando FROM voci WHERE agg >= ?1 ORDER BY agg").bind(da).all();
      // Con da = 0 le voci eliminate non servono: non ci sono voci locali da togliere.
      const voci = r.results.filter(x => da > 0 || !x.eliminata).map(x => ({
        tipo: x.tipo, chiave: x.chiave, dati: x.eliminata ? null : JSON.parse(x.dati), operatore: x.operatore, quando: x.quando
      }));
      return json(env, 200, { voci, ora });
    }

    if(m === "POST"){
      const d = await corpo(request, 8 * MB);
      if(!d || !Array.isArray(d.voci) || !d.voci.length || d.voci.length > MAX_VOCI) throw new Errore(400, "Voci non valide (da 1 a " + MAX_VOCI + " per richiesta).");
      const operatore = testo(d.operatore, 100), quando = new Date().toISOString(), agg = Date.now();
      const lista = d.voci.map(voce);
      await db.batch(lista.map(v =>
        db.prepare(
          "INSERT INTO voci (tipo, chiave, dati, eliminata, operatore, quando, agg) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7) " +
          "ON CONFLICT (tipo, chiave) DO UPDATE SET dati = excluded.dati, eliminata = excluded.eliminata, operatore = excluded.operatore, quando = excluded.quando, agg = excluded.agg"
        ).bind(v.tipo, v.chiave, v.dati, v.eliminata, operatore, quando, agg)
      ));
      return json(env, 200, { ok: true, salvate: lista.length, ora: agg });
    }

    throw new Errore(404, "Richiesta sconosciuta.");
  }catch(e){
    if(e instanceof Errore) return json(env, e.status, { error: e.message });
    return json(env, 500, { error: "Errore del servizio: " + (e && e.message || e) });
  }
}

export default { fetch: handle };
