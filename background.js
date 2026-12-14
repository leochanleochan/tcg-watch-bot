import {catalog} from './catalog.js';
const ALARM='costco-watch';
const read=async()=> (await chrome.storage.local.get('watch')).watch || {topic:'',items:{},events:[]};
let serial=Promise.resolve();
function transaction(fn) { const next=serial.then(fn); serial=next.catch(()=>{}); return next; }
async function save(s) { await chrome.storage.local.set({watch:s}); }
function event(s,text) {s.events.unshift({at:Date.now(),text});s.events=s.events.slice(0,50);}
async function push(s,title,message,url) {
  if(!/^[a-zA-Z0-9_-]{20,100}$/.test(s.topic)) throw new Error('Save your generated phone topic first.');
  const response=await fetch('https://ntfy.sh/',{method:'POST',body:JSON.stringify({topic:s.topic,title,message,priority:5,click:url,tags:['bell']}),signal:AbortSignal.timeout(15000)});
  if(!response.ok) throw new Error(`Phone delivery failed (HTTP ${response.status}).`);
}
async function observe(s,id,state) {
  const item=s.items[id]; if(!item?.enabled) return;
  if(!['queue','available','unavailable','blocked','removed','unknown'].includes(state)) return;
  const changed=item.state!==state;
  item.state=state; item.checked=Date.now();
  if(changed) event(s,`${catalog.find(p=>p.id===id).name}: ${state}`);
  // Latch each actionable status until a confirmed unavailable reading resets it.
  // This prevents loading/unknown transitions from generating repeated alerts.
  if(state==='unavailable') item.sent=[];
  item.sent ||= [];
  if(['queue','available','blocked'].includes(state) && !item.sent.includes(state)) {
    const p=catalog.find(p=>p.id===id);
    try {
      const title=state==='queue'?'Costco waiting room detected':state==='available'?'Costco Add to Cart detected':'Costco monitor needs attention';
      await push(s,title,`${p.name}. ${state==='queue'?'Open Costco now to join on your phone.':state==='available'?'Check availability now.':'Open the monitored desktop tab to check the page.'}`,p.url);
      item.sent.push(state); item.deliveryError=''; event(s,`Phone alert sent: ${title}`);
    } catch(e) {item.deliveryError=e.message;}
  }
}
async function handle(m,sender) {
  const s=await read();
  if(m.type==='observation') {
    const entry=Object.entries(s.items).find(([,v])=>v.enabled && v.tabId===sender.tab?.id);
    if(entry) {await observe(s,entry[0],m.state);await save(s);} return;
  }
  // Configuration commands are accepted only from extension pages.
  if(sender.tab || !sender.url?.startsWith(chrome.runtime.getURL(''))) throw new Error('Unsupported sender.');
  if(m.type==='settings') {
    if(!/^[a-zA-Z0-9_-]{20,100}$/.test(m.topic)) throw new Error('Topic must be 20–100 letters, digits, underscores or hyphens.');
    s.topic=m.topic; await save(s);
  } else if(m.type==='test') {
    await push(s,'Pokémon Watch is connected','Test alert received. Tap to open Costco.',catalog[0].url); event(s,'Test phone alert sent'); await save(s);
  } else if(m.type==='toggle') {
    const p=catalog.find(p=>p.id===m.id); if(!p) throw new Error('Unknown product.');
    const old=s.items[p.id];
    if(old?.enabled) {old.enabled=false;event(s,`Stopped: ${p.name}`);}
    else {
      if(!s.topic) throw new Error('Set up your Android phone topic first.');
      const tab=await chrome.tabs.create({url:p.url,active:false});
      s.items[p.id]={enabled:true,tabId:tab.id,state:'loading',checked:null,sent:[]}; event(s,`Started: ${p.name}`);
      await chrome.alarms.create(ALARM,{periodInMinutes:1});
    }
    await save(s);
  } else if(m.type==='open') {
    const item=s.items[m.id];
    if(item?.tabId) {try {await chrome.tabs.update(item.tabId,{active:true});return;} catch {}}
    const p=catalog.find(p=>p.id===m.id); if(p) await chrome.tabs.create({url:p.url});
  }
}
chrome.runtime.onMessage.addListener((m,sender,reply)=>{
  transaction(()=>handle(m,sender)).then(()=>reply({ok:true}),e=>reply({ok:false,error:e.message})); return true;
});
chrome.action.onClicked.addListener(()=>chrome.tabs.create({url:chrome.runtime.getURL('dashboard.html')}));
chrome.alarms.onAlarm.addListener(a=>{if(a.name!==ALARM)return;transaction(async()=>{
  const s=await read();
  for(const [id,item] of Object.entries(s.items)) {
    if(!item.enabled) continue;
    let tab;
    try {tab=await chrome.tabs.get(item.tabId);} catch {item.enabled=false;event(s,`Monitoring stopped: tab closed (${id})`);continue;}
    // Always inspect before reloading. A newly rendered queue must retain its session.
    let result;
    try {result=await chrome.tabs.sendMessage(tab.id,{type:'inspect'});} catch {}
    if(result) await observe(s,id,result.state);
    const url=new URL(tab.url || 'https://invalid.local');
    const p=catalog.find(p=>p.id===id);
    const targetPath=new URL(p.url).pathname.split('/').pop();
    const onProduct=url.hostname==='www.costco.com' && url.pathname.endsWith('/'+targetPath);
    // Refresh only a confirmed unavailable product. Unknown/blocked/queue pages require human inspection.
    if(onProduct && result?.state==='unavailable') {
      try {await chrome.tabs.reload(tab.id);} catch(e) {event(s,`Refresh failed: ${e.message}`);}
    }
  }
  await save(s);
  if(!Object.values(s.items).some(i=>i.enabled)) await chrome.alarms.clear(ALARM);
}).catch(console.error);});
chrome.tabs.onRemoved.addListener(tabId=>transaction(async()=>{
  const s=await read();for(const item of Object.values(s.items))if(item.tabId===tabId && item.enabled){item.enabled=false;event(s,'Monitoring stopped because its Costco tab was closed.');}await save(s);
}));
// Alarm state can be cleared by browser updates or restarts.
read().then(async s=>{if(Object.values(s.items).some(i=>i.enabled) && !await chrome.alarms.get(ALARM)) await chrome.alarms.create(ALARM,{periodInMinutes:1});});
