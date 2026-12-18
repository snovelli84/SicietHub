"use strict";
/* SICIET ADF – pagina dei tecnici. Vedi api/worker.js per il servizio che riceve i rapporti.
   Il rapporto e le foto si salvano prima sul telefono (IndexedDB) e partono appena c'è rete: così non si perde niente in cantiere. */
const API = (window.ADF_API || "https://siciet-adf.amministrazione-c44.workers.dev").replace(/\/$/, "");
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const dt = d => d ? d.split("-").reverse().join("/") : "";
const memo = {
  leggi(k, d = null){ try { const v = localStorage.getItem("adf." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  scrivi(k, v){ try { v == null ? localStorage.removeItem("adf." + k) : localStorage.setItem("adf." + k, JSON.stringify(v)); } catch {} }
};
let SESS = memo.leggi("sess"), DATI = memo.leggi("odl", { commesse: [], odl: [], aggiornato: null }), COM = "", O = null, FOTO = [];

/* ---------- coda sul telefono ---------- */
const db = new Promise((ok, no) => {
  const r = indexedDB.open("adf", 2);
  r.onupgradeneeded = () => { const d = r.result; if(!d.objectStoreNames.contains("coda")) d.createObjectStore("coda", { keyPath: "uid" }); if(!d.objectStoreNames.contains("pdf")) d.createObjectStore("pdf", { keyPath: "uid" }); };
  r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
});
async function coda(modo, fn){ const d = await db; return new Promise((ok, no) => { const t = d.transaction("coda", modo), s = t.objectStore("coda"); const r = fn(s); t.oncomplete = () => ok(r && r.result); t.onerror = () => no(t.error); }); }
const tutti = () => coda("readonly", s => s.getAll());
const salva = x => coda("readwrite", s => s.put(x));
const togli = uid => coda("readwrite", s => s.delete(uid));
/* i PDF dei rapporti compilati restano sul telefono (gli ultimi 15), per riscaricarli o condividerli */
async function pdfOp(modo, fn){ const d = await db; return new Promise((ok, no) => { const t = d.transaction("pdf", modo), s = t.objectStore("pdf"); const r = fn(s); t.oncomplete = () => ok(r && r.result); t.onerror = () => no(t.error); }); }
async function salvaPdf(x){
  await pdfOp("readwrite", s => s.put(x));
  const tutti = (await pdfOp("readonly", s => s.getAll())).sort((p, q) => q.creato - p.creato);
  for(const v of tutti.slice(15)) await pdfOp("readwrite", s => s.delete(v.uid));
}
async function consegna(nome, blob, condividi){
  const file = new File([blob], nome, { type: "application/pdf" });
  if(condividi && navigator.canShare && navigator.canShare({ files: [file] })){
    try { await navigator.share({ files: [file], title: nome }); return; } catch(e){ if(e.name === "AbortError") return; }
  }
  const u = URL.createObjectURL(blob), a = document.createElement("a"); a.href = u; a.download = nome; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(u), 60000);
}
function bottoniPdf(el, nome, blob){
  el.innerHTML = `<button type="button" class="btn g" data-az="salva">⬇ Salva il PDF sul tablet</button><button type="button" class="btn v" data-az="condividi" style="margin-top:.5rem">Condividi / apri in un'altra app</button>`;
  el.onclick = e => { const b = e.target.closest("[data-az]"); if(b) consegna(nome, blob, b.dataset.az === "condividi"); };
}
async function elencoPdf(){
  const l = (await pdfOp("readonly", s => s.getAll()).catch(() => [])).sort((p, q) => q.creato - p.creato);
  $("#pdf-elenco").innerHTML = l.length ? `<h3 style="margin:1rem 0 .3rem">Ultimi rapporti compilati (PDF)</h3>` + l.map(x => `<div class="card" style="display:flex;justify-content:space-between;align-items:center;gap:.5rem"><span style="font-size:.9rem">${esc(x.nome.replace(/\.pdf$/, ""))}</span><span><button class="btn v" data-u="${esc(x.uid)}" data-m="salva" style="min-height:2.4rem;padding:.4rem .7rem">Salva</button> <button class="btn v" data-u="${esc(x.uid)}" data-m="condividi" style="min-height:2.4rem;padding:.4rem .7rem">Condividi</button></span></div>`).join("") : "";
  $("#pdf-elenco").onclick = async e => { const b = e.target.closest("[data-u]"); if(!b) return; const x = l.find(v => v.uid === b.dataset.u); if(x) consegna(x.nome, x.blob, b.dataset.m === "condividi"); };
}
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2, 10)).replace(/[^\w-]/g, "");

/* ---------- rete ---------- */
async function api(percorso, opz = {}, conGettone = true){
  const h = Object.assign({}, opz.headers || {});
  if(conGettone && SESS) h.Authorization = "Bearer " + SESS.gettone;
  let r;
  try { r = await fetch(API + percorso, Object.assign({}, opz, { headers: h })); }
  catch { const e = new Error("Rete assente"); e.rete = true; throw e; }
  const t = await r.text(); let d = {}; try { d = JSON.parse(t); } catch {}
  if(!r.ok){ const e = new Error(d.error || "Errore " + r.status); e.status = r.status; throw e; }
  return d;
}

function vista(v){ for(const x of ["login", "com", "elenco", "form", "fatto"]) $("#v-" + x).hidden = x !== v; scrollTo(0, 0); }

/* ---------- invio ---------- */
let invio = false;
async function inviaCoda(){
  if(invio || !SESS || !navigator.onLine) return aggiornaCoda();
  invio = true;
  try {
    for(const x of (await tutti()).sort((a, b) => a.creato - b.creato)){
      if(x.errore) continue;
      try {
        if(!x.rapportoInviato){ await api("/rapporti", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.assign({ uid: x.uid, odl_chiave: x.odl_chiave }, x.dati)) }); x.rapportoInviato = true; await salva(x); }
        for(const f of x.foto){
          if(x.fotoInviate.includes(f.fid)) continue;
          await api(`/rapporti/${x.uid}/foto?fid=${f.fid}&nome=${encodeURIComponent(f.nome)}`, { method: "POST", headers: { "Content-Type": f.blob.type || "image/jpeg" }, body: f.blob });
          x.fotoInviate.push(f.fid); await salva(x);
        }
        await togli(x.uid);
      } catch(e){
        if(e.rete) break;
        if(e.status === 401){ SESS = null; memo.scrivi("sess", null); break; }
        x.errore = e.message; await salva(x);
      }
    }
  } finally { invio = false; aggiornaCoda(); if(!SESS) avvia(); }
}
async function aggiornaCoda(){
  const l = await tutti(), buone = l.filter(x => !x.errore), cattive = l.filter(x => x.errore);
  $("#coda").hidden = !l.length;
  $("#coda-t").textContent = cattive.length ? `Un rapporto non è partito: ${cattive[0].errore}` : `${buone.length} ${buone.length === 1 ? "rapporto" : "rapporti"} in attesa di invio${navigator.onLine ? "" : " (manca la rete)"}`;
  $("#coda-b").textContent = cattive.length ? "Scarta" : "Invia ora";
  $("#coda-b").onclick = cattive.length ? async () => { await togli(cattive[0].uid); aggiornaCoda(); } : inviaCoda;
}

/* ---------- elenco ODL ---------- */
async function caricaOdl(){
  try { DATI = await api("/odl"); memo.scrivi("odl", DATI); } catch(e){ if(e.status === 401){ SESS = null; memo.scrivi("sess", null); } }
}
function listaCommesse(){
  $("#com-btn").innerHTML = DATI.commesse.map(c => `<button class="card c" data-c="${esc(c.codice)}"><b style="font-size:1.5rem;color:var(--brand)">${esc(c.codice)}</b><div>${esc(c.nome)}</div></button>`).join("") || '<p class="sub">Nessuna commessa abilitata: chiedi all\'ufficio.</p>';
  vista("com");
}
function scegli(c){
  COM = c; const x = DATI.commesse.find(k => k.codice === c) || {};
  $("#tit").innerHTML = `<b>${esc(c)}</b> <small class="sub">${esc(x.nome)}</small>`; $("#cambia").hidden = DATI.commesse.length < 2;
  disegna(); elencoPdf(); vista("elenco");
}
const dh = s => s ? s.slice(8, 10) + "/" + s.slice(5, 7) + " " + s.slice(11, 16) : "";
function disegna(){
  const q = $("#cerca").value.toLowerCase();
  const v = DATI.odl.filter(o => o.commessa === COM && (!q || [o.odl, o.oda, o.comune, o.impianto, o.intervento].join(" ").toLowerCase().includes(q)));
  $("#agg").textContent = DATI.aggiornato ? "Elenco aggiornato il " + new Date(DATI.aggiornato).toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" }) : "";
  $("#odl-btn").innerHTML = v.map(o => `<button class="card c" data-k="${esc(o.chiave)}"><b class="n">${esc(o.comune)} – ${esc(o.impianto)}</b><div>${esc(o.intervento)}</div>
    <div class="sub">ODL ${esc(o.odl)} · ODA ${esc(o.oda)} · ${esc(o.stato)}${o.priorita && o.priorita !== "Standard" ? ` · <span class="tag u">${esc(o.priorita)}</span>` : ""}${o.scadenza && o.livello !== "chiuso" ? ` · <span class="tag ${o.livello === "scaduto" || o.livello === "urgente" ? "u" : ""}">${o.livello === "scaduto" ? "SCADUTO" : "entro"} ${esc(dh(o.scadenza))}</span>` : ""}${o.misto ? ' · <span class="tag">misto</span>' : ""}</div></button>`).join("") || '<p class="sub">Nessun intervento aperto.</p>';
}
$("#com-btn").onclick = e => { const b = e.target.closest("[data-c]"); if(b) scegli(b.dataset.c); };
$("#cambia").onclick = listaCommesse;
$("#cerca").oninput = disegna;
$("#odl-btn").onclick = e => { const b = e.target.closest("[data-k]"); if(b) apri(b.dataset.k); };

/* ---------- form ---------- */
function apri(chiave){
  O = DATI.odl.find(o => o.chiave === chiave); FOTO = []; anteprime(); $("#err").textContent = ""; $("#invia").disabled = false;
  const f = $("#f"); f.reset();
  f.data.value = new Date().toISOString().slice(0, 10); f.caposquadra.value = O.caposquadra; f.secondo_tecnico.value = O.secondo_tecnico;
  f.ora_inizio.value = ""; f.ora_fine.value = new Date().toTimeString().slice(0, 5); f.misto.checked = !!O.misto;
  LAT = LON = null; $("#gps-t").textContent = ""; firmaVia();
  if(O.stato === "In corso") f.esito.value = "Necessita ulteriore intervento"; else if(O.stato === "Sospeso") f.esito.value = "Rimane da rimontare la macchina";
  $("#testa").innerHTML = `<b style="font-size:1.1rem">${esc(O.comune)} – ${esc(O.impianto)}</b><div>${esc(O.intervento)}</div><div class="sub">ODL ${esc(O.odl)} · ODA ${esc(O.oda)}${O.entro ? " · entro il " + dt(O.entro) : ""}${O.priorita && O.priorita !== "Standard" ? " · " + esc(O.priorita) : ""}${O.scadenza && O.livello !== "chiuso" ? " · scade " + esc(dh(O.scadenza)) : ""}</div>
    <a class="mappa" target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(O.coordinate || (O.impianto + " " + O.comune))}">📍 Apri la mappa e naviga</a>`;
  vista("form");
}
$("#indietro").onclick = () => vista("elenco");

/* le foto del telefono sono enormi: si riducono (e si controlla che stiano sotto il limite del servizio) */
const LIMITE = 1_100_000;
function riduci(file){
  return new Promise(ris => {
    if(file.type === "application/pdf") return ris(file.size <= LIMITE ? file : null);
    const img = new Image(), u = URL.createObjectURL(file);
    img.onload = () => {
      let lato = 1800, q = .8;
      const prova = () => {
        const k = Math.min(1, lato / Math.max(img.width, img.height)), c = document.createElement("canvas");
        c.width = Math.round(img.width * k); c.height = Math.round(img.height * k); c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        c.toBlob(b => { if(b && b.size > LIMITE && lato > 700){ lato -= 300; q -= .08; return prova(); } URL.revokeObjectURL(u); ris(b); }, "image/jpeg", q);
      };
      prova();
    };
    img.onerror = () => { URL.revokeObjectURL(u); ris(file.size <= LIMITE ? file : null); };
    img.src = u;
  });
}
function anteprime(){
  $("#anteprime").innerHTML = FOTO.map((f, i) => `<div>${f.blob.type.startsWith("image/") ? `<img src="${URL.createObjectURL(f.blob)}" alt="">` : '<span style="padding:.3rem;font-size:.8rem">PDF</span>'}<button type="button" data-x="${i}" aria-label="Togli">✕</button></div>`).join("");
}
/* posizione del tablet nel momento in cui la foto viene aggiunta (di solito è il luogo dell'intervento) */
function posizioneOra(){
  return new Promise(ris => {
    if(!navigator.geolocation) return ris(null);
    navigator.geolocation.getCurrentPosition(p => ris({ lat: +p.coords.latitude.toFixed(5), lon: +p.coords.longitude.toFixed(5) }), () => ris(null), { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 });
  });
}
$("#file").onchange = async e => {
  const files = [...e.target.files], pos = posizioneOra();
  for(const f of files){
    const b = await riduci(f); if(!b){ $("#err").textContent = f.name + ": troppo pesante, non aggiunta."; continue; }
    const p = await pos;
    FOTO.push({ fid: uuid(), nome: (f.name.replace(/\.\w+$/, "") || "foto") + (b.type === "application/pdf" ? ".pdf" : ".jpg"), blob: b, lat: p ? p.lat : null, lon: p ? p.lon : null, quando: f.lastModified || Date.now() });
  }
  e.target.value = ""; anteprime();
};
$("#anteprime").onclick = e => { const b = e.target.closest("[data-x]"); if(b){ FOTO.splice(+b.dataset.x, 1); anteprime(); } };

$("#f").onsubmit = async e => {
  e.preventDefault(); $("#invia").disabled = true;
  const f = e.target, d = Object.fromEntries(new FormData(f)); d.inviato = new Date().toISOString();
  if(!firmato){ $("#err").textContent = "Serve la firma dell'operatore."; $("#invia").disabled = false; return; }
  d.firma = $("#firma").toDataURL("image/png"); d.misto = f.misto.checked ? 1 : 0; if(LAT != null){ d.lat = LAT; d.lon = LON; }
  const uid = uuid(), foto = FOTO.slice(), odl = O;
  await salva({ uid, odl_chiave: O.chiave, dati: d, foto: foto.map(x => ({ fid: x.fid, nome: x.nome, blob: x.blob })), fotoInviate: [], rapportoInviato: false, creato: Date.now() });
  $("#fatto-txt").textContent = navigator.onLine ? "Rapporto salvato: parte subito all'ufficio." : "Rapporto salvato sul telefono: parte da solo appena c'è la rete.";
  $("#pdf-az").innerHTML = '<p class="sub">Preparo il PDF del rapporto…</p>';
  vista("fatto"); inviaCoda();
  try {
    const r = await costruisciPdf(odl, d, foto, SESS && SESS.nome);
    await salvaPdf({ uid, nome: r.nome, blob: r.blob, creato: Date.now() }).catch(() => {});
    bottoniPdf($("#pdf-az"), r.nome, r.blob);
  } catch(x){ $("#pdf-az").innerHTML = '<p class="sub">Il PDF non si è potuto preparare, ma il rapporto è partito lo stesso.</p>'; }
};
$("#altro").onclick = async () => { await caricaOdl(); disegna(); elencoPdf(); vista("elenco"); };

/* ---------- accesso ---------- */
$("#f-login").onsubmit = async e => {
  e.preventDefault(); $("#e-login").textContent = "";
  try {
    const r = await api("/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ login: e.target.login.value, password: e.target.password.value }) }, false);
    SESS = { gettone: r.gettone, nome: r.nome, scade: r.scade }; memo.scrivi("sess", SESS); e.target.reset(); await avvia();
  } catch(x){ $("#e-login").textContent = x.rete ? "Manca la rete: serve per il primo accesso." : x.message; }
};
$("#esci").onclick = async () => {
  if((await tutti()).length && !confirm("Ci sono rapporti non ancora inviati: restano sul telefono e partono al prossimo accesso. Esco?")) return;
  SESS = null; memo.scrivi("sess", null); avvia();
};

async function avvia(){
  $("#esci").hidden = !SESS; $("#chi").textContent = SESS ? SESS.nome : "";
  if(!SESS) return vista("login");
  if(navigator.onLine) await caricaOdl();
  if(!SESS) return vista("login");
  inviaCoda();
  const mie = DATI.commesse;
  mie.length === 1 ? scegli(mie[0].codice) : mie.length ? listaCommesse() : listaCommesse();
}
window.addEventListener("online", () => inviaCoda());
setInterval(() => inviaCoda(), 60000);
if("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
aggiornaCoda(); avvia();


/* ---------- posizione e firma ---------- */
let LAT = null, LON = null, firmato = false;
$("#gps").onclick = () => {
  if(!navigator.geolocation) { $("#gps-t").textContent = "Il telefono non permette di leggere la posizione."; return; }
  $("#gps-t").textContent = "Cerco la posizione…";
  navigator.geolocation.getCurrentPosition(p => { LAT = +p.coords.latitude.toFixed(5); LON = +p.coords.longitude.toFixed(5); $("#gps-t").textContent = `Posizione segnata: ${LAT}, ${LON}`; },
    () => { $("#gps-t").textContent = "Non riesco a leggere la posizione (controlla i permessi del telefono)."; }, { enableHighAccuracy: true, timeout: 15000 });
};
const cv = $("#firma"), cx = cv.getContext("2d");
function firmaVia(){ cx.clearRect(0, 0, cv.width, cv.height); cx.fillStyle = "#fff"; cx.fillRect(0, 0, cv.width, cv.height); firmato = false; }
cx.lineWidth = 3; cx.lineCap = "round"; cx.strokeStyle = "#111";
let disegnando = false;
const pt = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * cv.width / r.width, (e.clientY - r.top) * cv.height / r.height]; };
cv.addEventListener("pointerdown", e => { disegnando = true; cv.setPointerCapture(e.pointerId); const [x, y] = pt(e); cx.beginPath(); cx.moveTo(x, y); e.preventDefault(); });
cv.addEventListener("pointermove", e => { if(!disegnando) return; const [x, y] = pt(e); cx.lineTo(x, y); cx.stroke(); firmato = true; e.preventDefault(); });
["pointerup", "pointercancel"].forEach(t => cv.addEventListener(t, () => { disegnando = false; }));
$("#firma-via").onclick = firmaVia;
firmaVia();
