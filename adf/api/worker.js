/*
 * SICIET ADF – SERVIZIO DEI RAPPORTI DAL CAMPO
 * --------------------------------------------
 * La pagina hub.siciet.it/adf è usata dai tecnici sul campo: scelgono l'intervento (ODL),
 * scrivono le attività svolte e allegano le foto. Questo servizio fa da cassetta della posta:
 *  - tiene l'elenco degli ODL aperti e gli utenti, che arrivano dal Mac mini SICIET;
 *  - riceve i rapporti e le foto dei tecnici;
 *  - li consegna al Mac mini, che li importa e poi li fa cancellare di qui.
 * Il Mac mini non apre porte verso internet: è lui che chiama questo servizio.
 *
 * È un Cloudflare Worker: il file si incolla così com'è nell'editor di Cloudflare.
 * I dati stanno in un database D1 collegato al worker con il nome DB; le tabelle
 * si creano da sole al primo uso.
 *
 * Impostazioni:
 *   DB          (associazione D1, obbligatoria)
 *   FIRMA       (segreto, obbligatorio) stringa lunga a caso: firma i gettoni di accesso dei tecnici
 *   CHIAVE_MAC  (segreto, obbligatorio) chiave del Mac mini, la stessa salvata nel suo Portachiavi
 *   ORIGIN      (facoltativo) sito autorizzato a chiamare il servizio, es. https://hub.siciet.it
 *
 * Richieste dei tecnici (gettone nell'intestazione Authorization: Bearer …):
 *   POST /login                     { login, password } → { gettone, nome, commesse, scade }
 *   GET  /odl                       ODL aperti delle sue commesse → { commesse, odl, aggiornato }
 *   POST /rapporti                  { uid, odl_id, … } salva un rapporto (ripetibile: stesso uid = stesso rapporto)
 *   POST /rapporti/<uid>/foto?fid=&nome=   corpo = file (massimo 1,2 MB); ripetibile con lo stesso fid
 * Richieste del Mac mini (intestazione X-Chiave):
 *   PUT  /mac/odl                   { commesse, odl } sostituisce l'elenco degli ODL aperti
 *   PUT  /mac/utenti                { utenti } sostituisce gli utenti
 *   GET  /mac/rapporti              rapporti da importare, con l'elenco delle foto
 *   GET  /mac/foto/<fid>            il file di una foto
 *   POST /mac/ok                    { uids } rapporti importati: si cancellano con le loro foto
 *
 * Richieste di intervento dei clienti (pagina pubblica hub.siciet.it/adf/teatek/, senza accesso):
 *   POST /richiesta                 { uid, commessa, odl, oda, data, fem, comune, impianto, coordinate, descrizione } (massimo 8 l'ora per indirizzo, 60 al giorno in tutto)
 *   GET  /mac/richieste             richieste da importare (intestazione X-Chiave)
 *   POST /mac/richieste/ok          { uids } richieste importate: si cancellano
 *
 * Le password non arrivano mai in chiaro dal Mac mini: arriva solo l'impronta (PBKDF2-SHA256,
 * 100000 giri) con il suo sale. Dopo 8 password sbagliate in 15 minuti l'utente aspetta.
 */

const GIRI = 100000;
const MAX_FOTO = 1_200_000;          // byte per foto
const MAX_TESTO = 4000;
const ESITI = ["Guasto risolto", "Necessita ulteriore intervento", "Rimane da rimontare la macchina"];
const DURATA_GETTONE = 30 * 24 * 3600;   // 30 giorni: il tecnico non deve riscrivere la password ogni giorno
const TENTATIVI = 8, FINESTRA = 15 * 60;
const STATI = ["In corso", "Sospeso", "Completato"];

class Errore extends Error { constructor(status, msg){ super(msg); this.status = status; } }

function cors(env){
  return {
    "Access-Control-Allow-Origin": env.ORIGIN || "*",
    "Access-Control-Allow-Methods": "GET, POST, PUT, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization, Content-Type, X-Chiave",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin"
  };
}
function json(env, status, obj){
  return new Response(JSON.stringify(obj), { status, headers: Object.assign({ "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" }, cors(env)) });
}

// ---------- utilità ----------
const enc = new TextEncoder();
const ora = () => Math.floor(Date.now() / 1000);
function b64u(buf){ let s = ""; for(const b of new Uint8Array(buf)) s += String.fromCharCode(b); return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); }
function daB64u(s){ s = s.replace(/-/g, "+").replace(/_/g, "/"); while(s.length % 4) s += "="; const b = atob(s); return Uint8Array.from(b, c => c.charCodeAt(0)); }
function daHex(h){ const o = new Uint8Array(h.length / 2); for(let i = 0; i < o.length; i++) o[i] = parseInt(h.substr(i * 2, 2), 16); return o; }
function ugualiCostante(a, b){ a = String(a); b = String(b); let d = a.length ^ b.length; for(let i = 0; i < Math.max(a.length, b.length); i++) d |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0); return d === 0; }
async function hmac(chiave, testo){
  const k = await crypto.subtle.importKey("raw", enc.encode(chiave), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return b64u(await crypto.subtle.sign("HMAC", k, enc.encode(testo)));
}
async function impronta(password, saleHex){
  const k = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: daHex(saleHex), iterations: GIRI }, k, 256);
  return [...new Uint8Array(bits)].map(b => b.toString(16).padStart(2, "0")).join("");
}
function testo(v, max = 200){ return String(v ?? "").replace(/\s+/g, " ").trim().slice(0, max); }
function testoLungo(v, max = MAX_TESTO){ return String(v ?? "").trim().slice(0, max); }
function id(v, nome){ v = String(v || ""); if(!/^[\w-]{8,64}$/.test(v)) throw new Errore(400, "identificativo non valido: " + nome); return v; }

// ---------- database ----------
let pronto = false;
async function schema(env){
  if(pronto) return;
  await env.DB.batch([
    env.DB.prepare("CREATE TABLE IF NOT EXISTS utenti (login TEXT PRIMARY KEY, nome TEXT, sale TEXT, hash TEXT, commesse TEXT, attivo INTEGER, versione INTEGER)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS odl (chiave TEXT PRIMARY KEY, commessa TEXT, dati TEXT)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS rapporti (uid TEXT PRIMARY KEY, login TEXT, nome TEXT, dati TEXT, ricevuto INTEGER)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS foto (fid TEXT PRIMARY KEY, uid TEXT, nome TEXT, tipo TEXT, dati TEXT, ricevuto INTEGER)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS tentativi (chiave TEXT, quando INTEGER)"),
    env.DB.prepare("CREATE TABLE IF NOT EXISTS richieste_clienti (uid TEXT PRIMARY KEY, commessa TEXT, dati TEXT, ricevuto INTEGER)")
  ]);
  pronto = true;
}

// ---------- accesso ----------
async function creaGettone(env, u){
  const corpo = b64u(enc.encode(JSON.stringify({ l: u.login, v: u.versione, e: ora() + DURATA_GETTONE })));
  return corpo + "." + await hmac(env.FIRMA, corpo);
}
async function utenteDaGettone(env, req){
  const m = /^Bearer ([\w-]+)\.([\w-]+)$/.exec(req.headers.get("Authorization") || "");
  if(!m || !ugualiCostante(await hmac(env.FIRMA, m[1]), m[2])) throw new Errore(401, "Accesso scaduto: rientra con nome e password.");
  let p; try { p = JSON.parse(new TextDecoder().decode(daB64u(m[1]))); } catch { throw new Errore(401, "Accesso non valido."); }
  if(!p.e || p.e < ora()) throw new Errore(401, "Accesso scaduto: rientra con nome e password.");
  const u = await env.DB.prepare("SELECT * FROM utenti WHERE login=?").bind(p.l).first();
  if(!u || !u.attivo || u.versione !== p.v) throw new Errore(401, "Accesso revocato.");
  return Object.assign(u, { commesseLista: JSON.parse(u.commesse || "[]") });
}
function chiaveMac(env, req){
  if(!env.CHIAVE_MAC || !ugualiCostante(req.headers.get("X-Chiave") || "", env.CHIAVE_MAC)) throw new Errore(401, "Chiave non valida.");
}

async function login(env, req){
  const d = await req.json().catch(() => ({}));
  const nome = testo(d.login, 60).toLowerCase(), pw = String(d.password || "").slice(0, 200);
  const ip = req.headers.get("CF-Connecting-IP") || "";
  const k1 = "u:" + nome, k2 = "i:" + ip, da = ora() - FINESTRA;
  await env.DB.prepare("DELETE FROM tentativi WHERE quando < ?").bind(da).run();
  const n = await env.DB.prepare("SELECT max(n) AS n FROM (SELECT count(*) AS n FROM tentativi WHERE chiave IN (?,?) AND quando >= ? GROUP BY chiave)").bind(k1, k2, da).first();
  if((n && n.n || 0) >= TENTATIVI) throw new Errore(429, "Troppi tentativi: riprova tra qualche minuto.");
  const u = await env.DB.prepare("SELECT * FROM utenti WHERE login=?").bind(nome).first();
  // si calcola l'impronta anche se l'utente non esiste, per non far capire quali nomi esistono
  const h = await impronta(pw, u ? u.sale : "00".repeat(16));
  if(!u || !u.attivo || !ugualiCostante(h, u.hash)){
    await env.DB.batch([env.DB.prepare("INSERT INTO tentativi VALUES (?,?)").bind(k1, ora()), env.DB.prepare("INSERT INTO tentativi VALUES (?,?)").bind(k2, ora())]);
    throw new Errore(401, "Nome o password non corretti.");
  }
  return json(env, 200, { gettone: await creaGettone(env, u), nome: u.nome, commesse: JSON.parse(u.commesse || "[]"), scade: ora() + DURATA_GETTONE });
}

// ---------- tecnici ----------
async function elencoOdl(env, u){
  const righe = (await env.DB.prepare("SELECT commessa, dati FROM odl").all()).results;
  const meta = Object.fromEntries((await env.DB.prepare("SELECT k, v FROM meta").all()).results.map(r => [r.k, r.v]));
  const mie = new Set(u.commesseLista);
  const nomi = JSON.parse(meta.commesse || "[]").filter(c => mie.has(c.codice));
  return { commesse: nomi, odl: righe.filter(r => mie.has(r.commessa)).map(r => JSON.parse(r.dati)), aggiornato: meta.aggiornato || null };
}

async function nuovoRapporto(env, u, req){
  const d = await req.json().catch(() => { throw new Errore(400, "dati non validi"); });
  const uid = id(d.uid, "uid");
  const attivita = testoLungo(d.attivita);
  if(!attivita) throw new Errore(400, "Scrivi le attività svolte.");
  const stato = d.stato ? testo(d.stato, 20) : "";
  if(stato && !STATI.includes(stato)) throw new Errore(400, "Stato non valido.");
  const data = testo(d.data, 10);
  if(!/^\d{4}-\d{2}-\d{2}$/.test(data)) throw new Errore(400, "Data non valida.");
  const odl = await env.DB.prepare("SELECT commessa FROM odl WHERE chiave=?").bind(testo(d.odl_chiave, 80)).first();
  if(!odl || !u.commesseLista.includes(odl.commessa)) throw new Errore(400, "Intervento non disponibile: aggiorna l'elenco.");
  const ore = d.ore === "" || d.ore == null ? null : Number(d.ore);
  if(ore !== null && !(ore >= 0 && ore <= 500)) throw new Errore(400, "Ore non valide.");
  const esito = d.esito ? testo(d.esito, 40) : "";
  if(esito && !ESITI.includes(esito)) throw new Errore(400, "Esito non valido.");
  const orario = v => { v = testo(v, 5); if(v && !/^([01]\d|2[0-3]):[0-5]\d$/.test(v)) throw new Errore(400, "Orario non valido."); return v; };
  const firma = String(d.firma || "");
  if(firma && (!firma.startsWith("data:image/png;base64,") || firma.length > 150000)) throw new Errore(400, "Firma non valida.");
  const num = v => { const n = Number(v); return v === "" || v == null || !isFinite(n) ? null : n; };
  const dati = {
    odl_chiave: testo(d.odl_chiave, 80), data, stato, ore, attivita, caposquadra: testo(d.caposquadra, 60), secondo_tecnico: testo(d.secondo_tecnico, 60),
    materiali: testoLungo(d.materiali, 2000), note: testoLungo(d.note, 2000), inviato: testo(d.inviato, 30),
    esito, ora_inizio: orario(d.ora_inizio), ora_fine: orario(d.ora_fine), mezzo: testo(d.mezzo, 60), n_operatori: num(d.n_operatori),
    misto: d.misto ? 1 : 0, firmatario: testo(d.firmatario, 80), firma, lat: num(d.lat), lon: num(d.lon)
  };
  await env.DB.prepare("INSERT OR IGNORE INTO rapporti (uid, login, nome, dati, ricevuto) VALUES (?,?,?,?,?)").bind(uid, u.login, u.nome, JSON.stringify(dati), ora()).run();
  return json(env, 200, { ok: true });
}

async function nuovaFoto(env, u, req, uid, url){
  uid = id(uid, "uid");
  const fid = id(url.searchParams.get("fid"), "fid");
  const r = await env.DB.prepare("SELECT login FROM rapporti WHERE uid=?").bind(uid).first();
  if(!r || r.login !== u.login) throw new Errore(404, "Rapporto sconosciuto.");
  const buf = await req.arrayBuffer();
  if(!buf.byteLength) throw new Errore(400, "File vuoto.");
  if(buf.byteLength > MAX_FOTO) throw new Errore(413, "Foto troppo grande.");
  const nome = testo(url.searchParams.get("nome"), 100) || "foto.jpg";
  if(!/\.(jpe?g|png|webp|heic|pdf)$/i.test(nome)) throw new Errore(400, "Tipo di file non ammesso.");
  let bin = ""; const v = new Uint8Array(buf); for(let i = 0; i < v.length; i += 8192) bin += String.fromCharCode.apply(null, v.subarray(i, i + 8192));
  await env.DB.prepare("INSERT OR IGNORE INTO foto (fid, uid, nome, tipo, dati, ricevuto) VALUES (?,?,?,?,?,?)").bind(fid, uid, nome, req.headers.get("Content-Type") || "", btoa(bin), ora()).run();
  return json(env, 200, { ok: true });
}

// ---------- Mac mini ----------
async function sostituisciOdl(env, req){
  const d = await req.json();
  if(!Array.isArray(d.odl) || d.odl.length > 3000) throw new Errore(400, "elenco non valido");
  const ist = [env.DB.prepare("DELETE FROM odl")];
  for(const o of d.odl){
    const chiave = testo(o.chiave, 80), commessa = testo(o.commessa, 20);
    if(!chiave || !commessa) continue;
    ist.push(env.DB.prepare("INSERT OR REPLACE INTO odl (chiave, commessa, dati) VALUES (?,?,?)").bind(chiave, commessa, JSON.stringify({
      chiave, commessa, odl: testo(o.odl, 20), oda: testo(o.oda, 20), comune: testo(o.comune), impianto: testo(o.impianto), intervento: testo(o.intervento, 400),
      priorita: testo(o.priorita, 20), stato: testo(o.stato, 20), caposquadra: testo(o.caposquadra, 60), secondo_tecnico: testo(o.secondo_tecnico, 60), entro: testo(o.entro, 10),
      coordinate: testo(o.coordinate, 40), misto: o.misto ? 1 : 0, scadenza: testo(o.scadenza, 16), livello: testo(o.livello, 12)
    })));
  }
  ist.push(env.DB.prepare("INSERT OR REPLACE INTO meta (k, v) VALUES ('commesse', ?)").bind(JSON.stringify((d.commesse || []).map(c => ({ codice: testo(c.codice, 20), nome: testo(c.nome) })))));
  ist.push(env.DB.prepare("INSERT OR REPLACE INTO meta (k, v) VALUES ('aggiornato', ?)").bind(new Date().toISOString()));
  for(let i = 0; i < ist.length; i += 90) await env.DB.batch(ist.slice(i, i + 90));
  return json(env, 200, { odl: d.odl.length });
}

async function sostituisciUtenti(env, req){
  const d = await req.json();
  if(!Array.isArray(d.utenti) || d.utenti.length > 90) throw new Errore(400, "elenco non valido");
  const ist = [env.DB.prepare("DELETE FROM utenti WHERE login NOT IN (" + (d.utenti.map(() => "?").join(",") || "''") + ")").bind(...d.utenti.map(u => testo(u.login, 60).toLowerCase()))];
  for(const u of d.utenti){
    const login = testo(u.login, 60).toLowerCase();
    if(!/^[\w.-]{2,60}$/.test(login) || !/^[0-9a-f]{32}$/.test(u.sale || "") || !/^[0-9a-f]{64}$/.test(u.hash || "")) throw new Errore(400, "utente non valido: " + login);
    ist.push(env.DB.prepare("INSERT OR REPLACE INTO utenti (login, nome, sale, hash, commesse, attivo, versione) VALUES (?,?,?,?,?,?,?)")
      .bind(login, testo(u.nome, 80), u.sale, u.hash, JSON.stringify((u.commesse || []).map(c => testo(c, 20))), u.attivo ? 1 : 0, Number(u.versione) || 1));
  }
  await env.DB.batch(ist);
  return json(env, 200, { utenti: d.utenti.length });
}

async function rapportiDaImportare(env){
  const rr = (await env.DB.prepare("SELECT uid, login, nome, dati, ricevuto FROM rapporti ORDER BY ricevuto LIMIT 50").all()).results;
  const out = [];
  for(const r of rr){
    const foto = (await env.DB.prepare("SELECT fid, nome, tipo FROM foto WHERE uid=? ORDER BY ricevuto").bind(r.uid).all()).results;
    out.push({ uid: r.uid, login: r.login, nome: r.nome, ricevuto: r.ricevuto, rapporto: JSON.parse(r.dati), foto });
  }
  return json(env, 200, { rapporti: out });
}

async function fileFoto(env, fid){
  const f = await env.DB.prepare("SELECT nome, tipo, dati FROM foto WHERE fid=?").bind(id(fid, "fid")).first();
  if(!f) throw new Errore(404, "Foto sconosciuta.");
  const bin = atob(f.dati);
  return new Response(Uint8Array.from(bin, c => c.charCodeAt(0)), { headers: Object.assign({ "Content-Type": f.tipo || "application/octet-stream", "X-Nome": encodeURIComponent(f.nome) }, cors(env)) });
}

async function importati(env, req){
  const d = await req.json();
  const uids = (d.uids || []).slice(0, 100).map(u => id(u, "uid"));
  for(const uid of uids) await env.DB.batch([env.DB.prepare("DELETE FROM foto WHERE uid=?").bind(uid), env.DB.prepare("DELETE FROM rapporti WHERE uid=?").bind(uid)]);
  return json(env, 200, { cancellati: uids.length });
}

// ---------- richieste di intervento dei clienti (pagina pubblica) ----------
// Una commessa per cliente: la pagina non sceglie la commessa, la decide il servizio.
const RICHIESTE = {
  S2057: {
    fem: ["FEM1", "FEM2", "FEM3", "FEM4", "NSLA"],
    comuni: ["Castiglione della Pescaia", "Follonica", "Gavorrano", "Grosseto", "Magliano in Toscana", "Massa Marittima", "Monterotondo Marittimo",
             "Roccastrada", "Scarlino", "Capalbio", "Isola del Giglio", "Monte Argentario", "Orbetello"]
  }
};
const RICH_ORA = 8, RICH_GIORNO = 60;

async function nuovaRichiesta(env, req){
  let d; try { d = await req.json(); } catch(e){ throw new Errore(400, "Richiesta non valida."); }
  if(testo(d.sito)) return json(env, 200, { ok: true });                    // campo-trappola: lo riempiono solo i programmi automatici
  const commessa = testo(d.commessa, 10), cfg = RICHIESTE[commessa];
  if(!cfg) throw new Errore(400, "Richiesta non valida.");
  const uid = id(d.uid, "uid");
  const odl = testo(d.odl, 40), oda = testo(d.oda, 40), data = testo(d.data, 10), fem = testo(d.fem, 10), comune = testo(d.comune, 60);
  const impianto = testo(d.impianto, 200), coordinate = testo(d.coordinate, 60), descrizione = testoLungo(d.descrizione, 2000);
  if(!odl) throw new Errore(400, "Indica l'ODL.");
  if(!oda) throw new Errore(400, "Indica l'ODA.");
  if(!/^\d{4}-\d\d-\d\d$/.test(data) || isNaN(Date.parse(data))) throw new Errore(400, "Indica la data della richiesta di intervento.");
  if(!cfg.fem.includes(fem)) throw new Errore(400, "Scegli il FEM.");
  if(!cfg.comuni.includes(comune)) throw new Errore(400, "Scegli il Comune.");
  if(!impianto) throw new Errore(400, "Indica l'impianto.");
  if(!coordinate) throw new Errore(400, "Indica le coordinate dell'impianto.");
  if(!descrizione) throw new Errore(400, "Descrivi l'intervento.");
  const ip = req.headers.get("CF-Connecting-IP") || "?", t = ora();
  await env.DB.prepare("DELETE FROM tentativi WHERE chiave LIKE 'rich:%' AND quando < ?").bind(t - 86400).run();
  const ore = (await env.DB.prepare("SELECT COUNT(*) n FROM tentativi WHERE chiave=? AND quando > ?").bind("rich:" + ip, t - 3600).first()).n;
  const giorno = (await env.DB.prepare("SELECT COUNT(*) n FROM tentativi WHERE chiave LIKE 'rich:%' AND quando > ?").bind(t - 86400).first()).n;
  if(ore >= RICH_ORA || giorno >= RICH_GIORNO) throw new Errore(429, "Troppe richieste in poco tempo: riprova più tardi o telefona all'ufficio.");
  await env.DB.batch([
    env.DB.prepare("INSERT OR IGNORE INTO richieste_clienti (uid, commessa, dati, ricevuto) VALUES (?,?,?,?)").bind(uid, commessa, JSON.stringify({ odl, oda, data, fem, comune, impianto, coordinate, descrizione }), t),
    env.DB.prepare("INSERT INTO tentativi (chiave, quando) VALUES (?,?)").bind("rich:" + ip, t)
  ]);
  return json(env, 200, { ok: true, ricevuta: t });
}

async function richiesteDaImportare(env){
  const rr = (await env.DB.prepare("SELECT uid, commessa, dati, ricevuto FROM richieste_clienti ORDER BY ricevuto LIMIT 50").all()).results;
  return json(env, 200, { richieste: rr.map(r => ({ uid: r.uid, commessa: r.commessa, ricevuto: r.ricevuto, richiesta: JSON.parse(r.dati) })) });
}

async function richiesteImportate(env, req){
  const d = await req.json();
  const uids = (d.uids || []).slice(0, 100).map(u => id(u, "uid"));
  for(const uid of uids) await env.DB.prepare("DELETE FROM richieste_clienti WHERE uid=?").bind(uid).run();
  return json(env, 200, { cancellati: uids.length });
}

export default {
  async fetch(req, env){
    if(req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(env) });
    try {
      if(!env.DB || !env.FIRMA || !env.CHIAVE_MAC) throw new Errore(500, "Servizio non configurato (DB, FIRMA, CHIAVE_MAC).");
      await schema(env);
      const url = new URL(req.url), p = url.pathname.replace(/^\/api(?=\/)/, "").replace(/\/+$/, "") || "/", m = req.method;
      if(p === "/ping") return json(env, 200, { ok: true });
      if(p === "/login" && m === "POST") return await login(env, req);
      if(p === "/richiesta" && m === "POST") return await nuovaRichiesta(env, req);
      if(p === "/odl" && m === "GET") return json(env, 200, await elencoOdl(env, await utenteDaGettone(env, req)));
      if(p === "/rapporti" && m === "POST") return await nuovoRapporto(env, await utenteDaGettone(env, req), req);
      let x = /^\/rapporti\/([\w-]+)\/foto$/.exec(p);
      if(x && m === "POST") return await nuovaFoto(env, await utenteDaGettone(env, req), req, x[1], url);
      if(p.startsWith("/mac/")){
        chiaveMac(env, req);
        if(p === "/mac/odl" && m === "PUT") return await sostituisciOdl(env, req);
        if(p === "/mac/utenti" && m === "PUT") return await sostituisciUtenti(env, req);
        if(p === "/mac/rapporti" && m === "GET") return await rapportiDaImportare(env);
        x = /^\/mac\/foto\/([\w-]+)$/.exec(p);
        if(x && m === "GET") return await fileFoto(env, x[1]);
        if(p === "/mac/ok" && m === "POST") return await importati(env, req);
        if(p === "/mac/richieste" && m === "GET") return await richiesteDaImportare(env);
        if(p === "/mac/richieste/ok" && m === "POST") return await richiesteImportate(env, req);
      }
      throw new Errore(404, "Richiesta sconosciuta.");
    } catch(e){
      if(e instanceof Errore) return json(env, e.status, { error: e.message });
      return json(env, 500, { error: "Errore del servizio." });
    }
  }
};
