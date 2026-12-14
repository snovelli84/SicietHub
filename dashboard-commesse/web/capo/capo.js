/* Vista per il capo commessa. Si aggancia alla dashboard con due punti: SICIET_HOOK.vai e SICIET_HOOK.dettaglio.
   Tutto ciò che mostra viene dai dati già filtrati sulle sue commesse. */
(function(){
"use strict";
var LIV={ok:{ic:"●",t:"In regola"},att:{ic:"▲",t:"Da tenere d'occhio"},crit:{ic:"■",t:"Richiede attenzione"}};
var PESO={ok:0,att:1,crit:2};
var VAR_ON=true;                       // interruttore «con varianti» nella finestra della commessa (non ricordato)
var CTX=null;

function esc(s){ return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];}); }
function giorniDa(iso){ if(!iso) return null; var d=new Date(iso.slice(0,10)+"T00:00:00"); return Math.floor((Date.now()-d.getTime())/864e5); }
function rcar(m){ return m/(100-m)*100; }   // margine % sui ricavi -> ricarico % sui costi
function k(f,x){ return x==null?"—":f.nf0.format(Math.round(x))+" €"; }

/* ---------- stato di una commessa, in parole ---------- */
function valuta(c,S,f,conVarianti){
  var m=[]; function add(l,t){ m.push({l:l,t:t}); }
  var ric=c.ricavi, cos=c.costi, mlcp=c.mlc_pct;
  if(conVarianti===false){ var v=varSomma(c); ric=c.ricavi-v.ricavi; cos=c.costi-v.costi; mlcp=ric>0?(ric-cos)/ric*100:null; }
  var aperta=c.stato==="Aperta";
  if(ric>0&&cos>ric) add("crit","In perdita: i costi ("+f.eur(cos)+") superano i ricavi ("+f.eur(ric)+").");
  else if(mlcp!=null&&ric>0&&mlcp<S.margine_minimo_pct) add("crit","Ricarico "+f.pct(rcar(mlcp))+", sotto il minimo del "+f.pct(rcar(S.margine_minimo_pct))+".");
  else if(mlcp!=null&&ric>0&&mlcp<S.margine_verde_pct) add("att","Ricarico "+f.pct(rcar(mlcp))+", sotto l'obiettivo del "+f.pct(rcar(S.margine_verde_pct))+".");
  if(c.scaduto>0.005) add((c.ritardo_max||0)>=60?"crit":"att",f.eur(c.scaduto)+" di fatture scadute da incassare"+(c.ritardo_max?" (la più vecchia da "+c.ritardo_max+" giorni)":"")+".");
  if(aperta&&c.da_chiudere) add("att","Tutto l'ordine è stato fatturato: la commessa è da chiudere.");
  if((c.anomalie||[]).indexOf("aperta_senza_ordini")>=0&&aperta) add("att","Nessun ordine del cliente registrato: il residuo da fatturare non si può calcolare.");
  if((c.anomalie||[]).indexOf("fatturato_oltre_ordini")>=0) add("att","Hai fatturato più di quanto ordinato dal cliente.");
  if(c.dato_da_verificare) add("att","Un dato di questa commessa è da verificare: confrontati con l'amministrazione.");
  if(aperta&&c.ultima_attivita){ var g=giorniDa(c.ultima_attivita); if(g!=null&&g>90) add("att","Nessun movimento da "+g+" giorni.");}
  var liv="ok"; m.forEach(function(x){ if(PESO[x.l]>PESO[liv]) liv=x.l; });
  m.sort(function(a,b){return PESO[b.l]-PESO[a.l];});
  return {liv:liv,motivi:m,ricavi:ric,costi:cos,mlc_pct:mlcp};
}
function varSomma(c){ var r=0,s=0; (c.varianti||[]).forEach(function(v){ r+=v.ricavi||0; s+=v.costi||0; }); return {ricavi:r,costi:s}; }

/* ---------- spiegazioni al passaggio del mouse ---------- */
function testi(S){
  var mn=S.margine_minimo_pct, mv=S.margine_verde_pct;
  var T={
    "ricavi totali":"Quanto è stato fatturato in tutto sulle commesse in vista (dal riepilogo di Mago).",
    "margine totale":"Ricavi meno costi diretti. In percentuale: quanto resta di ogni 100 € fatturati.",
    "fatturato":"Importo delle fatture emesse. «Maturati» = ricavi già riconosciuti sulla commessa.",
    "residuo da fatturare (aperte)":"Parte degli ordini del cliente che non hai ancora fatturato, sulle commesse aperte.",
    "commesse aperte":"Commesse non ancora chiuse in Mago. «Da chiudere» = tutto l'ordine è già fatturato.",
    "commesse chiuse":"Commesse chiuse nel periodo scelto in alto.",
    "ricavi":"Ricavi della commessa: quanto è stato fatturato.",
    "margine":"Ricavi meno costi diretti (MLC). La percentuale dice quanto resta di ogni 100 € fatturati.",
    "in perdita":"Commesse in cui i costi diretti sono maggiori dei ricavi.",
    "residuo da fatturare":"Ordine del cliente meno quanto già fatturato: è ciò che resta da emettere.",
    "ordini attesi":"Totale degli ordini del cliente sulle commesse aperte.",
    "da chiudere":"Tutto l'ordine è stato fatturato: resta solo da chiudere la commessa in Mago.",
    "senza ordini":"Commesse aperte senza alcun ordine del cliente registrato.",
    "in avvio / senza movimenti":"Commesse aperte che non hanno ancora né ricavi né costi.",
    "da incassare":"Fatture emesse che il cliente non ha ancora pagato (anche quelle non ancora scadute).",
    "scaduto":"Fatture non pagate dopo la data di scadenza: da sollecitare al cliente.",
    "scaduto da oltre 2 anni":"Fatture scadute da più di due anni: probabili crediti da verificare con l'amministrazione.",
    "incassato":"Totale già pagato dai clienti, nello storico.",
    "margine (mlc %)":"Quanto resta di ogni 100 € di ricavi dopo i costi diretti. Verde da "+mv+" % in su, giallo tra "+mn+" % e "+mv+" %, rosso sotto il "+mn+" %.",
    "fatturato sull'ordine":"Quanta parte dell'ordine del cliente hai già fatturato.",
    "avanzamento fatturazione":"Quanta parte dell'ordine del cliente hai già fatturato.",
    "costi sui ricavi":"Quanti euro di costi hai per ogni 100 € di ricavi. Oltre 100 vuol dire in perdita.",
    "costi diretti":"Costi imputati alla commessa: materiali, lavorazioni, personale e servizi.",
    "mlc":"Margine di Lavorazione e Contribuzione: ricavi meno costi diretti, in euro.",
    "ordine cliente":"Importo totale dell'ordine (o degli ordini) del cliente.",
    "fatturato su ordini":"Parte dell'ordine già fatturata.",
    "ore lavorate":"Ore registrate sui rapportini di questa commessa.",
    "ricavi per ora":"Ricavi divisi per le ore lavorate: quanto rende un'ora di lavoro.",
    "costi per tipologia":"Come si dividono i costi: materiali, manodopera, subappalti, altro.",
    "andamento mensile":"Ricavi e costi mese per mese: serve a vedere quando sono maturati.",
    "fatture emesse":"Le fatture emesse al cliente, con scadenza e stato di pagamento.",
    "segnalazioni":"Punti che meritano un controllo, rilevati in automatico.",
    "cash flow di commessa":"Incassi e pagamenti nel tempo, con il saldo di cassa della commessa.",
    "varianti collegate":"Righe aggiuntive della stessa commessa (varianti, lavori extra). Puoi includerle o escluderle dai numeri.",
    "descrizione":"Oggetto della commessa, come registrato in Mago.",
    "capo":"Responsabile della commessa in Mago.",
    "cliente":"Cliente per cui è eseguita la commessa.",
    "apertura":"Data di apertura della commessa in Mago.",
    "chiusura":"Data di chiusura in Mago. «n.d.» = commessa chiusa senza una data registrata; tra parentesi una stima dall'ultima attività.",
    "ordine cliente (atteso)":"Importo dell'ordine (o degli ordini) del cliente: ciò che è atteso da fatturare in tutto.",
    "commessa":"Codice della commessa in Mago. Le varianti (V01, Q01…) sono comprese.",
    "mlc %":"Margine in percentuale sui ricavi.",
    "scostamento":"Differenza tra ricavi e fatturato: dovrebbe essere vicina a zero.",
    "residuo":"Parte dell'ordine ancora da fatturare.",
    "ordine":"Importo dell'ordine del cliente.",
    "costi":"Costi diretti della commessa.",
    "stato":"Aperta o chiusa in Mago.",
    "scadenza":"Data entro cui il cliente deve pagare la fattura.",
    "pagamento":"Se la fattura è saldata, in attesa o scaduta."
  };
  return T;
}
var TIPS=null;
function norm(t){ return t.replace(/[▲▼]/g,"").replace(/\s+/g," ").trim().toLowerCase(); }
var SEL=".kpi .et, .gauge .gt, .dkpi .l, #dett h3, #dett-c .dcard h3, th, .capo-tile .l, .capo-card .mm .l";
function decora(root){
  if(!TIPS||!root||!root.querySelectorAll) return;
  var els=root.querySelectorAll(SEL);
  for(var i=0;i<els.length;i++){
    var el=els[i]; if(el.getAttribute("data-tip")||el.querySelector(".ii")) continue;
    var t=norm(el.textContent), q=TIPS[t];
    if(!q&&/^sotto il \d+ ?%$/.test(t)) q="Commesse con margine inferiore alla soglia minima.";
    if(!q) continue;
    el.setAttribute("data-tip",q);
    var i2=document.createElement("span"); i2.className="ii"; i2.tabIndex=0; i2.setAttribute("role","note"); i2.setAttribute("aria-label","Spiegazione: "+q); i2.textContent="i";
    el.appendChild(i2);
  }
}
/* un solo fumetto; dentro la finestra se serve, perché il suo livello copre il resto della pagina */
var TIP=null, TIPDI=null;
function mostra(el){
  var q=el.getAttribute("data-tip"); if(!q) return;
  var host=el.closest("dialog")||document.body;
  if(!TIP){ TIP=document.createElement("div"); TIP.id="capo-tip"; TIP.setAttribute("role","tooltip"); }
  if(TIP.parentNode!==host) host.appendChild(TIP);
  TIP.textContent=q; TIP.style.left="0px"; TIP.style.top="0px"; TIP.style.display="block"; TIPDI=el;
  var r=el.getBoundingClientRect(), w=TIP.offsetWidth, h=TIP.offsetHeight, vw=window.innerWidth;
  var x=Math.min(Math.max(8,r.left),vw-w-8), y=r.bottom+8; if(y+h>window.innerHeight-8) y=Math.max(8,r.top-h-8);
  TIP.style.left=x+"px"; TIP.style.top=y+"px";
}
function nascondi(){ if(TIP) TIP.style.display="none"; TIPDI=null; }
document.addEventListener("mouseover",function(e){ var el=e.target.closest&&e.target.closest("[data-tip]"); if(el) mostra(el); else if(TIPDI) nascondi(); });
document.addEventListener("focusin",function(e){ var el=e.target.closest&&e.target.closest("[data-tip]"); if(el) mostra(el); });
document.addEventListener("focusout",nascondi);
document.addEventListener("keydown",function(e){ if(e.key==="Escape") nascondi(); });
document.addEventListener("click",function(e){          // dal telefono: un tocco apre, un altro tocco chiude; il «i» non ordina le tabelle
  var i=e.target.closest&&e.target.closest(".ii");
  if(i){ e.stopPropagation(); e.preventDefault(); var el=i.closest("[data-tip]"); if(TIPDI===el) nascondi(); else mostra(el); return; }
  if(TIPDI&&!(e.target.closest&&e.target.closest("[data-tip]"))) nascondi();
},true);
var pronto=false;
function avviaOsservatore(){
  if(pronto||!window.MutationObserver) return; pronto=true;
  var attesa=false;
  new MutationObserver(function(){ if(attesa) return; attesa=true; requestAnimationFrame(function(){ attesa=false; decora(document.body); }); })
    .observe(document.body,{childList:true,subtree:true});
}

/* ---------- Le mie commesse (in cima al Cruscotto) ---------- */
function barra(p){ return '<div class="capo-barra" role="img" aria-label="Fatturato sull\'ordine: '+Math.round(p)+' %"><i style="width:'+Math.max(0,Math.min(100,p))+'%"></i></div>'; }
function scheda(c,S,f){
  var v=valuta(c,S,f), sql=c.ordine_totale_sql>0, av=sql?c.fatt_ordini_sql/c.ordine_totale_sql*100:null;
  var nv=(c.varianti||[]).length;
  var perche=v.motivi.length?v.motivi[0].t:"Tutto regolare: nessun punto da controllare.";
  var inc=Array.isArray(c.fatture_incassi)?c.da_incassare:null;
  return '<button type="button" class="capo-card '+v.liv+'" data-cod="'+esc(c.codice)+'" aria-label="Apri la commessa '+esc(c.codice)+': '+LIV[v.liv].t+'">'
    +'<div class="c1"><div><div class="cod">'+esc(c.codice)+(nv?'<span class="nota nw">+'+nv+(nv===1?' variante':' varianti')+'</span>':'')+'</div></div>'
    +'<span class="badge '+v.liv+'">'+LIV[v.liv].ic+' '+LIV[v.liv].t+'</span></div>'
    +'<div class="ds">'+esc(c.descrizione)+'</div><div class="cl">'+esc(c.cliente)+'</div>'
    +'<div class="perche">'+esc(perche)+(v.motivi.length>1?' <span class="nota">(+'+(v.motivi.length-1)+')</span>':'')+'</div>'
    +'<div class="mm">'
    +'<div><div class="l">Ricarico</div><div class="v'+(c.mlc_pct!=null&&c.mlc_pct<0?' neg':'')+'">'+(c.ricarico_pct==null?'—':f.pct(c.ricarico_pct))+'</div></div>'
    +'<div><div class="l">Da incassare</div><div class="v">'+k(f,inc)+(c.scaduto>0.005?'<div class="neg" style="font-size:.78rem;font-weight:600">di cui scaduto '+k(f,c.scaduto)+'</div>':'')+'</div></div>'
    +'<div><div class="l">Fatturato sull\'ordine</div><div class="v">'+(av==null?'—':Math.round(av)+' %')+'</div>'+(av==null?'':barra(av))+'</div>'
    +'<div><div class="l">Residuo da fatturare</div><div class="v">'+(c.residuo!=null?k(f,c.residuo):(c.da_chiudere?'da chiudere':'—'))+'</div></div>'
    +'</div></button>';
}
function renderMie(ctx){
  var cr=document.getElementById("p-cruscotto"); if(!cr) return;
  var box=document.getElementById("capo-mie");
  if(!box){ box=document.createElement("div"); box.id="capo-mie"; box.className="capo-mie"; cr.insertBefore(box,cr.firstChild); }
  var f=ctx.fmt, S=ctx.S, ap=ctx.aperte.slice();
  var vv=ap.map(function(c){return {c:c,v:valuta(c,S,f)};});
  vv.sort(function(a,b){ return PESO[b.v.liv]-PESO[a.v.liv] || (b.c.scaduto||0)-(a.c.scaduto||0) || (b.c.residuo||0)-(a.c.residuo||0); });
  var n={ok:0,att:0,crit:0}; vv.forEach(function(x){n[x.v.liv]++;});
  var html=renderAvvisi(ctx)+'<h2>Le tue commesse aperte ('+ap.length+')</h2>';
  if(!ap.length) html+='<div class="capo-vuoto">Nessuna commessa aperta in vista. Se ti aspettavi qualcosa, controlla le caselle «Mostra» qui sopra.</div>';
  else html+='<div class="capo-sum"><span class="badge crit">■ '+n.crit+' '+(n.crit===1?'richiede attenzione':'richiedono attenzione')+'</span><span class="badge att">▲ '+n.att+' da tenere d\'occhio</span><span class="badge ok">● '+n.ok+' in regola</span></div>'
    +'<p class="nota" style="margin:-.3rem 0 .8rem">Ordinate per priorità. Tocca una commessa per vederne lo stato completo.</p>'
    +'<div class="capo-griglia">'+vv.map(function(x){return scheda(x.c,S,f);}).join("")+'</div>';
  box.innerHTML=html;
  box.onclick=function(e){
    var ap2=e.target.closest("[data-apri]"); if(ap2){ CTX.apriDettaglio(ap2.getAttribute("data-apri")); return; }
    var lt=e.target.closest("[data-letto]"); if(lt){ segnaLetto(lt.getAttribute("data-letto")); renderMie(CTX); return; }
    var b=e.target.closest(".capo-card"); if(b) CTX.apriDettaglio(b.getAttribute("data-cod")); };
}

/* ---------- avvisi all'apertura e team ---------- */
function teamDi(c){ var T=window.CAPO_TEAM; return T?T[c.codice]:undefined; }   /* undefined: dominio non letto */
function senzaTeam(t){ return t&&t.assente; }
/* «nuova» = aperta dall'Amministrazione nel nuovo sistema (stato in coda o creata), non una data di Mago */
function nuova(c){ return c.stato==="Aperta"&&nuovoSistema(c); }
function letti(){ try{ return JSON.parse(localStorage.getItem("capo-letti")||"{}"); }catch(e){ return {}; } }
function segnaLetto(id){ try{ var l=letti(); l[id]=1; localStorage.setItem("capo-letti",JSON.stringify(l)); }catch(e){} }
function avvisi(ctx){
  var f=ctx.fmt, L=letti(), out=[];
  ctx.aperte.forEach(function(c){
    if(nuova(c)){
      var t=teamDi(c), id="nuova-"+c.codice;
      var cod=esc(c.codice), nome=esc(c.cliente||"")+(c.descrizione?" · "+esc(c.descrizione):"");
      var variante=/^S\d+[A-Z]/.test(c.codice);
      var testo=(variante?"Hai una nuova variante assegnata: <b>":"Hai una nuova commessa assegnata: <b>")+cod+"</b> "+nome+".";
      if(senzaTeam(t)) testo+=" Ricorda di creare il tuo Team per dare accesso alle cartelle ai colleghi che collaborano con te.";
      if(senzaTeam(t)||!L[id]) out.push({liv:senzaTeam(t)?"att":"info",cod:c.codice,testo:testo,chiudi:senzaTeam(t)?null:id});
    }
    if(c.scaduto>0.005&&c.stato==="Aperta"){
      out.push({liv:(c.ritardo_max||0)>=60?"crit":"att",cod:c.codice,chiudi:null,
        testo:"L'incasso della commessa <b>"+esc(c.codice)+"</b> è scaduto: "+f.eur(c.scaduto)+(c.ritardo_max?" (da "+c.ritardo_max+" giorni)":"")+". Chiedi informazioni all'Amministrazione."});
    }
  });
  return out;
}
function renderAvvisi(ctx,box){
  var a=avvisi(ctx); if(!a.length) return "";
  return '<div class="capo-avvisi" role="region" aria-label="Avvisi">'+a.map(function(x){
    return '<div class="capo-avviso '+x.liv+'"><div class="ca-t">'+x.testo+'</div><div class="ca-b"><button type="button" class="btn vuoto" data-apri="'+esc(x.cod)+'">Apri la commessa</button>'
      +(x.chiudi?'<button type="button" class="btn vuoto" data-letto="'+esc(x.chiudi)+'">Ho letto</button>':'')+'</div></div>';
  }).join("")+'</div>';
}
function nuovoSistema(c){ return !!(window.CAPO_APERTURA&&window.CAPO_APERTURA[c.codice]); }
function bottoneTeam(c){ return nuovoSistema(c)?'<p><button type="button" class="btn" data-team-apri="'+esc(c.codice)+'">Gestisci il team</button></p>':""; }
function apriTeam(cod){
  var d=document.getElementById("capo-team-dlg");
  if(!d){ d=document.createElement("dialog"); d.id="capo-team-dlg"; d.style.cssText="width:min(1100px,96vw);height:90vh;padding:0;border:1px solid var(--line);border-radius:12px;background:var(--bg)";
    d.innerHTML='<div style="display:flex;justify-content:flex-end;padding:.4rem .6rem"><button type="button" class="btn vuoto" id="capo-team-x">Chiudi ✕</button></div><iframe title="Team della commessa" style="display:block;width:100%;height:calc(100% - 3rem);border:0"></iframe>';
    document.body.appendChild(d); d.querySelector("#capo-team-x").onclick=function(){ d.close(); };
    d.addEventListener("close",function(){ if(window.SICIET_AGGIORNA_TEAM) window.SICIET_AGGIORNA_TEAM(); }); }
  d.querySelector("iframe").src=location.protocol+"//"+location.hostname+":8448/?c="+encodeURIComponent(cod);
  d.showModal();
}
function schedaTeam(c){
  var t=teamDi(c); if(t===undefined) return nuovoSistema(c)?'<div class="dcard" id="capo-team"><h3>Team e cartelle</h3>'+bottoneTeam(c)+'</div>':"";
  if(senzaTeam(t)){
    if(!nuova(c)&&!nuovoSistema(c)) return "";
    return '<div class="dcard" id="capo-team"><h3>Team e cartelle</h3><p style="margin:.2rem 0"><b>Il team non è ancora stato creato.</b> Finché non lo crei, solo tu e la Direzione vedete le cartelle della commessa. Indica chi collabora con te (modifica, sola lettura, dati economici).</p>'+bottoneTeam(c)+'</div>';
  }
  function riga(l,a,ex){ return '<tr><th scope="row">'+l+'</th><td>'+(a.length?a.map(esc).join(", "):'<span class="nota">nessuno</span>')+'</td></tr>'; }
  return '<div class="dcard" id="capo-team"><h3>Team e cartelle</h3><div class="tab-wrap completa"><table><tbody>'
    +riga("Capo commessa",t.capo)+riga("Team · modifica",t.rw)+riga("Team · sola lettura",t.r)+riga("Dati economici",t.eco)
    +'</tbody></table></div><p class="nota">Chi viene aggiunto deve disconnettersi da Windows e riconnettersi per vedere le cartelle. '+(nuovoSistema(c)?'':'Il team si modifica dalla scheda di apertura commessa.')+'</p>'+bottoneTeam(c)+'</div>';
}

/* ---------- finestra di una commessa ---------- */
function tessera(cl,l,v,s){ return '<div class="capo-tile '+(cl||"")+'"><div class="l">'+l+'</div><div class="v">'+v+'</div><div class="s">'+s+'</div></div>'; }
function costruisciTesta(c,S,f,conVar){
  var v=valuta(c,S,f,conVar), sql=c.ordine_totale_sql>0, av=sql?c.fatt_ordini_sql/c.ordine_totale_sql*100:null;
  var varNote=(c.varianti||[]).length?(conVar?" · varianti incluse":" · solo commessa standard"):"";
  var ban='<section class="capo-stato '+v.liv+'" aria-live="polite"><div class="cs-ic" aria-hidden="true">'+LIV[v.liv].ic+'</div><div>'
    +'<div class="cs-t">'+(c.stato==="Chiusa"?"Commessa chiusa · ":"")+LIV[v.liv].t+'</div>'
    +'<div class="cs-d">'+(v.motivi.length?(v.liv==="crit"?"Ci sono punti da affrontare subito:":"Ci sono punti da tenere d'occhio:"):"Margine, fatture e ordini non mostrano problemi.")+'</div>'
    +(v.motivi.length?'<ul>'+v.motivi.map(function(x){return '<li>'+esc(x.t)+'</li>';}).join("")+'</ul>':'')+'</div></section>';
  var mcl=v.mlc_pct==null?"":v.mlc_pct<S.margine_minimo_pct?"crit":v.mlc_pct<S.margine_verde_pct?"att":"ok";
  var inc=Array.isArray(c.fatture_incassi)?c.da_incassare:null;
  var tiles='<div class="capo-tiles">'
    +tessera(mcl,"Ricarico",v.costi>0?f.pct((v.ricavi-v.costi)/v.costi*100):"—",f.eur(v.ricavi-v.costi)+" su "+f.eur(v.costi)+" di costi"+(c.ordini_fornitore_aperti>0.005?" · ordini a fornitore aperti "+f.eur(c.ordini_fornitore_aperti):"")+varNote)
    +tessera("","Fatturato sull'ordine",av==null?"—":Math.round(av)+" %",(av==null?"Nessun ordine registrato":f.eur(c.fatt_ordini_sql)+" su "+f.eur(c.ordine_totale_sql))+(av==null?"":barra(av)))
    +tessera(c.scaduto>0.005?"crit":"","Da incassare",inc==null?"—":f.eur(inc),c.scaduto>0.005?'<span class="neg">di cui scaduto '+f.eur(c.scaduto)+'</span>':"nulla di scaduto")
    +tessera("","Residuo da fatturare",c.residuo!=null?f.eur(c.residuo):(c.da_chiudere?"da chiudere":"—"),c.residuo!=null?"ancora da emettere sull'ordine":(c.da_chiudere?"tutto fatturato":""))
    +'</div>';
  return '<div id="capo-testa">'+ban+tiles+'</div>';
}
function schedaVarianti(c,S,f){
  var V=c.varianti||[]; if(!V.length) return "";
  var sv=varSomma(c), ricS=c.ricavi-sv.ricavi, cosS=c.costi-sv.costi;
  var righe=V.map(function(x){ var m=x.ricavi-x.costi, p=x.ricavi>0?m/x.ricavi*100:null;
    return '<tr><td>'+esc(x.codice)+'</td><td>'+esc(x.descrizione)+'</td><td>'+esc(x.stato)+'</td><td class="n">'+f.eur(x.ricavi)+'</td><td class="n">'+f.eur(x.costi)+'</td><td class="n'+(m<0?' neg':'')+'">'+f.eur(m)+(p!=null?' · '+f.pct(p):'')+'</td></tr>'; }).join("");
  return '<div class="dcard" id="capo-var"><h3>Varianti collegate ('+V.length+')</h3>'
    +'<label style="display:flex;gap:.5rem;align-items:center;margin:.2rem 0 .6rem;font-weight:600"><input type="checkbox" id="capo-var-on"'+(VAR_ON?' checked':'')+'> Includi le varianti nei numeri qui sopra</label>'
    +'<p class="nota" style="margin-top:0">Il cambio riguarda ricavi, costi e margine. Ordini, fatturato, incassi e le altre voci sono sempre della commessa completa.</p>'
    +'<div class="tab-wrap completa"><table><thead><tr><th scope="col">Variante</th><th scope="col">Descrizione</th><th scope="col">Stato</th><th scope="col" class="n">Ricavi</th><th scope="col" class="n">Costi</th><th scope="col" class="n">Margine</th></tr></thead><tbody>'+righe
    +'<tr><td colspan="3"><strong>Commessa standard (senza varianti)</strong></td><td class="n"><strong>'+f.eur(ricS)+'</strong></td><td class="n"><strong>'+f.eur(cosS)+'</strong></td><td class="n"><strong>'+f.eur(ricS-cosS)+(ricS>0?' · '+f.pct((ricS-cosS)/ricS*100):'')+'</strong></td></tr>'
    +'</tbody></table></div></div>';
}
function dettaglio(c,S,f){
  var dc=document.getElementById("dett-c"); if(!dc) return;
  var vecchio=document.getElementById("capo-testa"); if(vecchio) vecchio.remove();
  var vv=document.getElementById("capo-var"); if(vv) vv.remove();
  dc.insertAdjacentHTML("afterbegin",costruisciTesta(c,S,f,VAR_ON));
  var dk=dc.querySelector(".dkpi"); if(dk&&!dc.querySelector(".capo-h")) dk.insertAdjacentHTML("beforebegin",'<h3 class="capo-h">Tutti i numeri</h3>');
  var sch=schedaVarianti(c,S,f); if(sch){ var dcols=dc.querySelector(".dcols"); if(dcols) dcols.insertAdjacentHTML("beforebegin",sch); else dc.insertAdjacentHTML("beforeend",sch); }
  var vt=document.getElementById("capo-team"); if(vt) vt.remove();
  if(!dc.dataset.teamClick){ dc.dataset.teamClick="1"; dc.addEventListener("click",function(e){ var b=e.target.closest("[data-team-apri]"); if(b) apriTeam(b.getAttribute("data-team-apri")); }); }
  var st=schedaTeam(c); if(st){ var dcols2=dc.querySelector(".dcols"); if(dcols2) dcols2.insertAdjacentHTML("beforebegin",st); else dc.insertAdjacentHTML("beforeend",st); }
  var cb=document.getElementById("capo-var-on");
  if(cb) cb.addEventListener("change",function(){ VAR_ON=cb.checked; var t=document.getElementById("capo-testa"); if(t) t.outerHTML=costruisciTesta(c,S,f,VAR_ON); decora(dc); });
  /* via il tecnico: segnalazioni tecniche che il capo non può correggere */
  dc.querySelectorAll(".avviso").forEach(function(a){ a.remove(); });
  var tec=["Documenti con data impossibile","Chiuse senza data"];
  dc.querySelectorAll(".dcard li").forEach(function(li){ if(tec.some(function(t){return li.textContent.indexOf(t)===0;})) li.remove(); });
  dc.querySelectorAll(".dcard").forEach(function(d){ var h=d.querySelector("h3"); if(h&&/^Segnalazioni/.test(h.textContent)&&!d.querySelector("li")) d.remove(); });
  decora(dc);
}

/* ---------- ingresso ---------- */
window.SICIET_HOOK={
  vai:function(p,ctx){ CTX=ctx; if(!TIPS) TIPS=testi(ctx.S); avviaOsservatore(); if(p==="cruscotto") renderMie(ctx); decora(document.body); },
  dettaglio:function(c,S,f){ if(!TIPS) TIPS=testi(S); avviaOsservatore(); dettaglio(c,S,f); }
};
document.addEventListener("DOMContentLoaded",function(){
  var nomi={cruscotto:"Le mie commesse",passato:"Chiuse",dettaglio:"Elenco commesse"};
  Object.keys(nomi).forEach(function(p){ var b=document.querySelector('nav button[data-p="'+p+'"]'); if(b) b.textContent=nomi[p]; });
  /* apertura: Elenco delle sole commesse aperte (si può sempre cambiare il filtro «Stato»; le altre pagine restano dal menu) */
  var h=location.hash.replace("#","");
  if(!h||h==="cruscotto"){ var st=document.getElementById("d-stato"), bt=document.querySelector('nav button[data-p="dettaglio"]'); if(st&&bt){ st.value="Aperta"; bt.click(); } }
});
})();
