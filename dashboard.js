import {catalog} from './catalog.js';
const $=id=>document.getElementById(id);
const installed=Boolean(globalThis.chrome?.runtime?.id);
const labels={loading:'Loading Costco…',queue:'Waiting room / queue detected',available:'Add to Cart detected',unavailable:'Unavailable',blocked:'Needs attention · blocked',removed:'Listing unavailable / removed',unknown:'Unrecognized page · inspect manually'};
let snapshot={items:{},events:[]};
const send=async m=>{const r=await chrome.runtime.sendMessage(m);if(!r?.ok)throw new Error(r?.error||'Extension not responding');};
async function action(fn){try{await fn();}catch(e){$('feedback').textContent=e.message;}}
function render(){
  const term=$('search').value.toLowerCase();
  const products=catalog.filter(p=>`${p.name} ${p.id}`.toLowerCase().includes(term));
  $('count').textContent=`(${products.length})`;$('products').replaceChildren();
  for(const p of products){
    const i=snapshot.items[p.id]||{};
    const card=document.createElement('article');card.className='card';
    const item=document.createElement('span');item.className='item';item.textContent=`ITEM ${p.id}`;
    const h=document.createElement('h3');h.textContent=p.name;
    const status=document.createElement('span');status.className=`status ${i.state||''}`;status.textContent=(i.enabled?'':i.state?'Stopped · ':'')+(labels[i.state]||'Not checked');
    const at=document.createElement('time');at.textContent=i.checked?`Last read: ${new Date(i.checked).toLocaleString()}`:'No live reading yet';
    const buttons=document.createElement('div');buttons.className='actions';
    const toggle=document.createElement('button');toggle.textContent=i.enabled?'Stop watching':'Watch this product';toggle.className=i.enabled?'secondary':'';
    toggle.onclick=()=>action(async()=>{if(!installed)throw new Error('Install the extension using README.md to enable monitoring.');toggle.disabled=true;try{await send({type:'toggle',id:p.id});}finally{toggle.disabled=false;}});
    const open=document.createElement('a');open.href=p.url;open.textContent=i.enabled?'Open watched tab ↗':'View Costco ↗';open.target='_blank';open.rel='noopener';
    if(i.enabled)open.onclick=e=>{e.preventDefault();action(()=>send({type:'open',id:p.id}));};
    buttons.append(toggle,open);card.append(item,h,status,at);
    if(i.deliveryError){const error=document.createElement('p');error.className='error';error.textContent=i.deliveryError;card.append(error);}
    card.append(buttons);$('products').append(card);
  }
  $('events').replaceChildren(...snapshot.events.map(e=>{const li=document.createElement('li');li.textContent=`${new Date(e.at).toLocaleTimeString()} — ${e.text}`;return li;}));
  const active=Object.values(snapshot.items).filter(i=>i.enabled);
  const stale=active.some(i=>!i.checked||Date.now()-i.checked>120000);
  $('health').textContent=`${active.length} product(s) being watched.${stale?' Some readings are missing or over 2 minutes old. Open the watched tabs to inspect.':''}`;
}
async function load(initial=false){snapshot=installed?((await chrome.storage.local.get('watch')).watch||{items:{},events:[]}):{items:{},events:[]};if(initial)$('topic').value=snapshot.topic||`pokemon-${crypto.randomUUID().replaceAll('-','')}`;render();}
$('search').oninput=render;
$('save').onclick=()=>action(async()=>{await send({type:'settings',topic:$('topic').value.trim()});$('feedback').textContent='Topic saved. Subscribe to it in ntfy on your Android, then send a test.';});
$('test').onclick=()=>action(async()=>{if($('topic').value.trim()!==snapshot.topic)throw new Error('Save this topic before sending a test.');await send({type:'test'});$('feedback').textContent='Test accepted by ntfy. Confirm it arrived on your Android phone.';});
$('copy').onclick=()=>action(async()=>{await navigator.clipboard.writeText($('topic').value);$('feedback').textContent='Topic copied.';});
if(installed)chrome.storage.onChanged.addListener(()=>load());
else {for(const id of ['save','test','copy'])$(id).disabled=true;$('feedback').textContent='Catalog preview. Install this folder as a Chrome/Edge extension (see README.md) to connect Android and start watching.';}
setInterval(()=>load(),30000);
load(true);
