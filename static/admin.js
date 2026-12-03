'use strict';
const byId=id=>document.getElementById(id);
const csrf=document.querySelector('meta[name="csrf-token"]').content;
function el(tag,value,cls){const e=document.createElement(tag);if(value!==undefined&&value!==null)e.textContent=String(value);if(cls)e.className=cls;return e;}
async function api(path,data){const r=await fetch(path,data?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(data)}:{});if(r.status===401){location.href='/login';throw Error('Bitte anmelden');}const d=await r.json();if(!r.ok)throw Error(d.error||'Anfrage fehlgeschlagen');return d;}
function msg(text,bad){const m=byId('adminMsg');m.textContent=text;m.className=bad?'err':'ok';}
let active='dashboard',timer=null,schema=[];
function table(headers,rows){const t=el('table','', 'admin-table'),h=el('tr');for(const x of headers)h.append(el('th',x));t.append(h);for(const r of rows){const tr=el('tr');for(const c of r)tr.append(el('td',c));t.append(tr);}return t;}
function card(label,value){const d=el('div','', 'stat');d.append(el('b',value),el('span',label));return d;}
async function loadDashboard(){
  const [status,scans,services]=await Promise.all([api('/api/status'),api('/api/scans'),api('/api/services')]);
  const web=services.filter(s=>s.url).length,hosts=new Set(services.map(s=>s.ip)).size,open=services.filter(s=>s.status==='open').length;
  const box=byId('dashCards');box.replaceChildren(
    card('Scan',status.running?('läuft '+status.done+'/'+status.total):'bereit'),
    card('Hosts im Index',hosts),card('Ports im Index',services.length),card('Aktuell offen',open),card('Webdienste',web),card('Scans gespeichert',scans.length));
  const last=scans.slice(0,10).map(s=>['#'+s.id,s.state,s.started,s.targets,s.ports]);
  byId('dashScans').replaceChildren(last.length?table(['ID','Status','Start','Ziele','Ports'],last):el('p','Noch keine Scans.'));
}
function field(s){
  const row=el('div','', 'setting-row'),lab=el('label',s.label);lab.htmlFor='f-'+s.key;
  lab.append(el('span',s.source==='db'?'geändert':s.source==='env'?'ENV':'Standard','badge'));
  if(s.restart)lab.append(el('span','Neustart','badge'));
  let input;
  if(s.type==='bool'){input=document.createElement('input');input.type='checkbox';input.checked=!!s.value;}
  else if(s.type==='enum'){input=document.createElement('select');for(const v of s.values){const o=el('option',v);o.value=v;input.append(o);}input.value=s.value;}
  else if(s.type==='int'){input=document.createElement('input');input.type='number';input.min=s.min;input.max=s.max;input.value=s.value;}
  else{input=document.createElement('input');input.type='text';input.value=s.value;input.maxLength=s.max||200;}
  input.id='f-'+s.key;input.dataset.key=s.key;input.dataset.type=s.type;
  row.append(lab,input);
  const reset=el('button','Auf Standard zurücksetzen');reset.type='button';
  reset.onclick=async()=>{try{await api('/api/admin/settings/reset',{keys:[s.key]});msg('Zurückgesetzt: '+s.key);await loadSettings();}catch(e){msg(e.message,true);}};
  if(s.source==='db')row.append(reset);
  return row;
}
async function loadSettings(){const d=await api('/api/admin/settings');schema=d.settings;byId('settingsFields').replaceChildren(...schema.map(field));}
byId('settingsForm').onsubmit=async e=>{e.preventDefault();const values={};
  for(const i of byId('settingsFields').querySelectorAll('[data-key]')){const t=i.dataset.type;values[i.dataset.key]=t==='bool'?i.checked:t==='int'?Number(i.value):i.value;}
  try{await api('/api/admin/settings',{values});msg('Gespeichert.');await loadSettings();}catch(err){msg(err.message,true);}};
byId('pwForm').onsubmit=async e=>{e.preventDefault();
  try{await api('/api/password',{current:byId('pwCurrent').value,new:byId('pwNew').value});location.href='/login';}catch(err){msg(err.message,true);}};
async function loadEnv(){const d=await api('/api/admin/settings');
  const rows=d.env.map(v=>[v.name,v.kind==='secret'?(v.set?'gesetzt (verborgen)':'nicht gesetzt'):v.kind==='count'?(v.set?v.count+' Eintrag/Einträge':'nicht gesetzt'):(v.set?v.value:'nicht gesetzt'),v.kind]);
  byId('envTable').replaceChildren(table(['Variable','Wert / Status','Art'],rows));}
async function loadAudit(){const rows=(await api('/api/admin/audit?limit=200')).map(r=>[r.ts,r.actor,r.key,r.old,r.new]);
  byId('auditTable').replaceChildren(rows.length?table(['Zeit','Von','Schlüssel','Alt','Neu'],rows):el('p','Noch keine Änderungen.'));}
const loaders={dashboard:loadDashboard,settings:loadSettings,security:async()=>{},system:loadEnv,audit:loadAudit};
async function show(name){active=name;clearTimeout(timer);
  for(const b of document.querySelectorAll('[data-tab]'))b.setAttribute('aria-selected',String(b.dataset.tab===name));
  for(const p of document.querySelectorAll('.admin-panel'))p.hidden=p.id!=='tab-'+name;
  try{await loaders[name]();msg('');}catch(e){msg(e.message,true);}
  if(name==='dashboard')timer=setTimeout(()=>{if(active==='dashboard')show('dashboard');},5000);}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>show(b.dataset.tab);
show('dashboard');
