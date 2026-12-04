// Modalità senza rete: la pagina resta aperta, le registrazioni vanno in coda sul dispositivo (IndexedDB)
// e partono quando torna il segnale. Ogni registrazione ha un codice: il server non la conta due volte.
let coda=[],invio=false,inRete=true,BASE=null;
const locali=new Map();                        // immagini scaricate: indirizzo -> blob in memoria
const immagine=u=>locali.get(u)||u;
const archivio=new Promise(ok=>{try{const r=indexedDB.open("siciet_sped",1);r.onupgradeneeded=()=>r.result.createObjectStore("coda",{keyPath:"n",autoIncrement:true});r.onsuccess=()=>ok(r.result);r.onerror=()=>ok(null)}catch(e){ok(null)}});
async function idb(modo,fai){const d=await archivio;if(!d)throw new Error("Questo browser non permette di salvare in coda: serve la rete.");return new Promise((ok,no)=>{const t=d.transaction("coda",modo),r=fai(t.objectStore("coda"));t.oncomplete=()=>ok(r.result);t.onerror=t.onabort=()=>no(new Error("Salvataggio in coda non riuscito."))})}

async function chiama(url,opz={}){             // fetch con tempo massimo: con segnale debole non resta appesa
  const stop=new AbortController(),t=setTimeout(()=>stop.abort(),opz.body&&opz.body.length>50000?30000:8000);
  try{const r=await fetch(url,{...opz,signal:stop.signal});
    if(r.status>=500)throw new Error("rete");
    const j=await r.json();segnale(true);
    if(!r.ok)throw Object.assign(new Error(j.error||"Errore"),{rifiuto:true});
    return j;
  }catch(e){if(e.rifiuto)throw e;segnale(false);throw Object.assign(new Error("Il Mac mini non risponde."),{senzaRete:true})}
  finally{clearTimeout(t)}
}
const post=op=>chiama(op.url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...op.corpo,uid:op.uid,secondi_fa:Math.max(0,Math.round((Date.now()-op.quando)/1000))})});

async function spedisci(url,corpo){
  const op={url,corpo,quando:Date.now(),uid:Date.now().toString(36)+"-"+Math.random().toString(36).slice(2,10)};
  if(!coda.some(x=>!x.errore)){try{return await post(op)}catch(e){if(!e.senzaRete)throw e}}
  if(url==="/api/annulla")throw new Error("Per annullare serve la rete. Una registrazione non ancora inviata si toglie dall'elenco in alto.");
  if(url==="/api/spedizione")op.tmp=-Date.now();
  op.n=await idb("readwrite",s=>s.add(op));coda.push(op);barra();svuota();
  return{id:op.tmp,inCoda:true};
}

async function svuota(){
  if(invio)return;invio=true;let mandate=0;
  try{
    for(const op of coda.filter(x=>!x.errore)){
      try{
        const j=await post(op);
        if(op.tmp)for(const x of coda)if(x.corpo.spedizione===op.tmp){x.corpo.spedizione=j.id;await idb("readwrite",s=>s.put(x))}
        await idb("readwrite",s=>s.delete(op.n));coda=coda.filter(x=>x!==op);mandate++;
      }catch(e){
        if(!e.rifiuto)break;
        op.errore=e.message;await idb("readwrite",s=>s.put(op));
      }
    }
  }finally{invio=false;barra()}
  if(mandate)carica();
}

function conCoda(){                            // quello che si vede = dati del server + registrazioni in attesa
  const d=JSON.parse(JSON.stringify(BASE));
  for(const op of coda){
    if(op.errore)continue;
    const c=op.corpo,q=new Date(op.quando).toLocaleString("sv-SE").replace(" ","T");
    if(op.tmp){d.spedizioni.unshift({id:op.tmp,data:c.data,ddt:c.ddt,chi:c.operatore});continue}
    for(const id of c.voci||[c.voce]){
      const v=d.voci.find(x=>x.id===id);if(!v)continue;
      const ev=(tipo,altro)=>v.eventi.push({tipo,quando:q,chi:c.operatore+" (da inviare)",...altro});
      const gia=()=>v.pezzo?["arrivato","approvato"].includes(v.stato):v.arrivata>=v.qta;
      const ricalcola=()=>{const u=v.eventi.filter(e=>!e.annullato).pop().tipo;v.stato=u!=="ko"&&!v.pezzo&&v.arrivata<v.qta?"parziale":{arrivo:"arrivato",ok:"approvato",ko:"non conforme"}[u]};
      if((op.url==="/api/arrivo"||c.spedizione)&&!gia()){
        const qta=v.pezzo?1:(parseFloat(String(c.qta||"").replace(",","."))||v.qta-v.arrivata);
        v.arrivata=v.pezzo?v.arrivata+1:v.arrivata+qta;ev("arrivo",{qta,spedizione:c.spedizione});ricalcola();
      }
      if(op.url==="/api/controllo"){ev(c.esito,{azione:c.azione,nota:c.nota,difetti:(c.difetti||[]).join(", ")});ricalcola()}
      v.daInviare=true;
    }
  }
  return d;
}

function segnale(si){if(si!==inRete){inRete=si;barra()}}
function barra(){
  const b=$("rete"),attesa=coda.filter(x=>!x.errore),no=coda.filter(x=>x.errore);
  b.hidden=inRete&&!coda.length;
  const nome=op=>op.tmp?`spedizione DDT ${op.corpo.ddt||"—"}`:(op.corpo.voci||[op.corpo.voce]).map(i=>BASE?.voci.find(v=>v.id===i)?.codice).join(", ");
  b.innerHTML=`<b>${inRete?"Rete presente":"⚠ Senza rete: non chiudere e non ricaricare la pagina"}</b>${attesa.length?` · <b>${attesa.length} da inviare</b> <button class="btn vuoto" data-invia>Invia ora</button>`:""}${no.map(op=>`<p>✗ <b>Non registrata</b> (${esc(op.corpo.operatore)}, ${new Date(op.quando).toLocaleString("it-IT")}) ${esc(nome(op))}: ${esc(op.errore)} <button class="btn vuoto" data-togli="${op.n}">Ho visto, togli</button></p>`).join("")}${attesa.length?`<details><summary>Cosa è in attesa</summary>${attesa.map(op=>`<p>${esc(nome(op))} <button class="btn vuoto" data-togli="${op.n}">Togli</button></p>`).join("")}</details>`:""}`;
}

async function scarica(bottone){
  const c=encodeURIComponent(BASE.commessa),lista=BASE.voci.flatMap(v=>[...(v.etichetta?[`/etichetta/${c}/${v.codice}.jpg`]:[]),...v.flange.map(f=>`/flangia/${c}/${f}`)]);
  bottone.disabled=true;let i=0,saltate=0;
  for(const u of lista){
    if(!locali.has(u)){try{const r=await fetch(u);if(!r.ok)throw 0;locali.set(u,URL.createObjectURL(await r.blob()))}catch(e){saltate++}}
    bottone.textContent=`Scarico disegni ${++i} di ${lista.length}…`;
  }
  bottone.disabled=false;
  bottone.textContent=saltate?`Mancano ${saltate} disegni: tocca per riprovare`:`✓ Pronto per andare senza rete (${lista.length} disegni)`;
}

async function avviaSenzaRete(){
  $("rete").onclick=async e=>{
    if(e.target.dataset.invia!==undefined)return svuota();
    const n=+e.target.dataset.togli;
    if(!n||invio||!confirm("Tolgo questa registrazione dal dispositivo? Non verrà inviata."))return;
    await idb("readwrite",s=>s.delete(n));coda=coda.filter(x=>x.n!==n);D=conCoda();barra();disegna();
  };
  $("prepara").onclick=e=>scarica(e.target);
  document.addEventListener("click",e=>{          // disegno già scaricato: si apre dentro la pagina
    const a=e.target.closest("a[href^='/etichetta/'],a[href^='/flangia/']");
    if(!a||!locali.has(a.getAttribute("href")))return;
    e.preventDefault();$("zoom").innerHTML=`<button class="btn vuoto">✕ Chiudi</button><img alt="disegno" src="${locali.get(a.getAttribute("href"))}">`;$("zoom").showModal();
  });
  $("zoom").onclick=e=>{if(e.target.tagName==="BUTTON")$("zoom").close()};
  addEventListener("beforeunload",e=>{if(!inRete){e.preventDefault();e.returnValue=""}});
  addEventListener("online",svuota);addEventListener("offline",()=>segnale(false));
  setInterval(async()=>{if(coda.some(x=>!x.errore))svuota();else if(!inRete){try{await chiama("/api/stato");carica()}catch(e){}}},15000);
  try{coda=await idb("readonly",s=>s.getAll())}catch(e){}
  barra();svuota();
}
