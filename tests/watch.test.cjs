const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const base=path.join(__dirname,'..');
const ctx={URL};vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(base,'detect.js'),'utf8'),ctx);
const classify=options=>ctx.classifyCostco({url:'https://www.costco.com/p/-/4201046749',product:true,...options});
for(const [name,options,expected] of [
  ['explicit unavailable',{text:'How To Get It\nUnavailable'},'unavailable'],
  ['enabled purchase',{text:'How To Get It',buy:true},'available'],
  ['missing button is unknown',{text:'How To Get It'},'unknown'],
  ['conflicting stock is unavailable',{text:'Out of stock',buy:true},'unavailable'],
  ['recommendation button alone cannot indicate stock',{product:false,buy:true},'unknown'],
  ['waiting room wins over product stock',{text:'Waiting room\nUnavailable',buy:true},'queue'],
  ['queue host is detected',{url:'https://costco.queue-it.net/?c=costco&e=drop'},'queue'],
  ['Costco custom waiting room is detected without visible text',{url:'https://wr.costco.com/?c=costco&e=example&t=https%3A%2F%2Fwww.costco.com%2Fp%2F-%2F2007493',product:false},'queue'],
  ['lookalike host is not trusted',{url:'https://wr.costco.com.example.org/',product:false},'unknown'],
  ['custom waiting room challenge still requires attention',{url:'https://wr.costco.com/',text:'Verify you are human',product:false},'blocked'],
  ['challenge takes priority',{text:'Waiting room. Verify you are human'},'blocked'],
  ['queue reference in product copy is not enough',{text:'This product sometimes has a queue.'},'unknown'],
  ['removed product',{text:'Product not found'},'removed']
])test(name,()=>assert.equal(classify(options),expected));
test('manifest injects detector on the custom Costco waiting room',()=>{
  const manifest=JSON.parse(fs.readFileSync(path.join(base,'manifest.json'),'utf8'));
  assert.ok(manifest.host_permissions.includes('https://wr.costco.com/*'));
  assert.ok(manifest.content_scripts.some(s=>s.matches.includes('https://wr.costco.com/*') && s.js.includes('detect.js')));
});

function harness(){
  const listeners={},sent=[],reloads=[];let saved;
  const p={id:'2007495',name:'Ascended Heroes',url:'https://www.costco.com/p/-/4201046749'};
  const state={topic:'pokemon-test-topic-123456789',items:{[p.id]:{enabled:true,tabId:7,state:'unavailable',sent:[]}},events:[]};
  saved=structuredClone(state);
  const on=name=>({addListener:f=>listeners[name]=f});
  const tab={id:7,url:p.url};let inspect='unavailable',fail=false;
  const chrome={
    runtime:{getURL:p=>'chrome-extension://test/'+p,onMessage:on('message')},
    action:{onClicked:on('action')},
    alarms:{get:async()=>({name:'costco-watch'}),create:async()=>{},clear:async()=>{},onAlarm:on('alarm')},
    storage:{local:{get:async()=>({watch:structuredClone(saved)}),set:async({watch})=>{saved=structuredClone(watch);}}},
    tabs:{get:async()=>tab,sendMessage:async()=>({state:inspect}),reload:async id=>reloads.push(id),create:async()=>({id:8}),update:async()=>{},onRemoved:on('removed')}
  };
  const context={chrome,catalog:[p],URL,AbortSignal,console,fetch:async(url,req)=>{sent.push(JSON.parse(req.body));return {ok:!fail,status:fail?503:200};}};
  vm.createContext(context);
  const source=fs.readFileSync(path.join(base,'background.js'),'utf8').replace("import {catalog} from './catalog.js';",'');
  vm.runInContext(source,context);
  const msg=(m,sender={tab:{id:7}})=>new Promise(resolve=>listeners.message(m,sender,resolve));
  return {msg,sent,reloads,state:()=>saved,inspect:s=>inspect=s,fail:b=>fail=b,
    tick:async()=>{listeners.alarm({name:'costco-watch'});await msg({type:'barrier'},{});}};
}
test('queue alert deduplicates across unknown transitions, resets after sold out',async()=>{
  const h=harness();
  await h.msg({type:'observation',state:'queue'});
  await h.msg({type:'observation',state:'unknown'});
  await h.msg({type:'observation',state:'queue'});
  assert.equal(h.sent.length,1);assert.equal(h.sent[0].click,'https://www.costco.com/p/-/4201046749');
  await h.msg({type:'observation',state:'unavailable'});
  await h.msg({type:'observation',state:'queue'});assert.equal(h.sent.length,2);
});
test('notification errors remain visible and retry',async()=>{
  const h=harness();h.fail(true);await h.msg({type:'observation',state:'available'});
  assert.match(h.state().items['2007495'].deliveryError,/503/);
  h.fail(false);await h.msg({type:'observation',state:'available'});
  assert.equal(h.sent.length,2);assert.equal(h.state().items['2007495'].deliveryError,'');
});
test('unwatched tabs cannot produce alerts or change state',async()=>{
  const h=harness();await h.msg({type:'observation',state:'available'},{tab:{id:99}});
  assert.equal(h.sent.length,0);assert.equal(h.state().items['2007495'].state,'unavailable');
});
test('only confirmed unavailable pages refresh; queue is preserved',async()=>{
  const h=harness();await h.tick();assert.equal(h.reloads.length,1);
  for(const state of ['queue','available','unknown','blocked']){h.inspect(state);await h.tick();}
  assert.equal(h.reloads.length,1);
});
test('web pages cannot change topic or request test notifications',async()=>{
  const h=harness();const r=await h.msg({type:'settings',topic:'attacker-topic-1234567890'});
  assert.equal(r.ok,false);assert.equal(h.state().topic,'pokemon-test-topic-123456789');
});
