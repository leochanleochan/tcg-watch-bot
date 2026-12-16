"""Browser-based TCG monitor, supervised by a persistent user systemd service."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import time
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

import signal_client
import discord_client
import notifications
import walmart_draws
import bandai_cards
import walmart_reports
import costco_discovery
import costco_reports

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'.private'
log=logging.getLogger('tcg-watch')
PACIFIC='America/Los_Angeles'


def utc():return datetime.now(timezone.utc).isoformat()


def write_json(path, data):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    temp.chmod(0o600)
    temp.replace(path)


def classify(product, snapshot):
    """Require actual purchase controls; reviews and missing controls are not signals."""
    host=urlparse(snapshot.get('url',product['url'])).hostname or ''
    status=snapshot.get('http')
    top=(snapshot.get('title','')+'\n'+snapshot.get('text',''))[:14000]
    if status in (403,429) or status and status>=500:
        return {'state':'blocked','reason':f'http_{status}'}
    if re.search(r'captcha|verify (?:that )?you are human|access denied|unusual traffic|pardon our interruption|robot check|robot or human|activate and hold',top,re.I):
        return {'state':'blocked','reason':'challenge'}
    if product['retailer']=='Costco':
        queue_host=host=='wr.costco.com' or host.endswith('.queue-it.net')
        if queue_host and re.search(r'\b(?:the event (?:has )?ended|this product has sold out)\b',top,re.I):
            return {'state':'closed'}
        countdown=(host in ('costco.com','www.costco.com') and
                   re.search(r"you[’']re early",top,re.I) and
                   re.search(r'the queue for this product will begin soon',top,re.I) and
                   re.search(r'the event will begin at|wait for the timer to reach zero',top,re.I))
        queue=(queue_host or countdown or
               re.search(r'waiting room|you are (?:now )?in (?:the |a )?(?:virtual )?(?:queue|line)|your (?:queue|place in line)|estimated wait(?:ing)? time',top,re.I))
        if queue:
            # Store the public event identifier, never the full redirect URL or token.
            event=parse_qs(urlparse(snapshot.get('url','')).query).get('e',['waiting-room'])[0]
            return {'state':'open','event':event[:150]}
        if snapshot.get('productValid') and re.search(r'\b(unavailable|out of stock|sold out)\b',top,re.I):
            return {'state':'closed'}
    else:
        if snapshot.get('thirdParty'):return {'state':'excluded','reason':'marketplace_seller'}
        if not snapshot.get('productValid'):return {'state':'unknown','reason':'product_unrecognized'}
        if snapshot.get('enterEnabled'):
            return {'state':'open','event':snapshot.get('deadline') or 'drawing-entry'}
        if re.search(r'\bdrawing (?:is )?(?:closed|ended)\b|entries (?:are )?closed',top,re.I):
            return {'state':'closed'}
    return {'state':'unknown','reason':'no_live_control'}


def update_event(previous, observation, product):
    """Do not reset notifications on unknown/loading/errors. Two closed reads rearm."""
    previous=dict(previous)
    previous.update(observation,checkedAt=utc())
    if observation['state']=='closed':
        previous['closedReads']=previous.get('closedReads',0)+1
        if previous['closedReads']>=2:
            previous['activeEvent']=None
            previous['knownInitialEventSuppressed']=False
            previous['baselineCleared']=True
    elif observation['state']=='open':
        previous['closedReads']=0
        signature=observation.get('event','open')
        active=previous.get('activeEvent')
        if active is None:
            previous['activeEvent']=signature
            previous['eventGeneration']=previous.get('eventGeneration',0)+1
            previous['detectedAt']=utc()
            previous['signalAccepted']=False
            previous['deliveries']={}
            previous['deliveryErrors']={}
            if product.get('knownEvent') and not previous.get('hasSeenEvent') and not previous.get('baselineCleared'):
                previous['knownInitialEventSuppressed']=True
            previous['hasSeenEvent']=True
        elif signature!=active and signature not in ('waiting-room','drawing-entry'):
            previous.update(activeEvent=signature,eventGeneration=previous.get('eventGeneration',0)+1,
                            detectedAt=utc(),signalAccepted=False,knownInitialEventSuppressed=False,
                            deliveries={},deliveryErrors={})
    pending=(observation['state']=='open' and not previous.get('signalAccepted') and
             not previous.get('knownInitialEventSuppressed'))
    return previous,pending


SNAPSHOT_JS=r'''() => {
 const root=document.querySelector('main,[role="main"]')||document.body;
 const h1=document.querySelector('h1')?.innerText||'';
 const full=root.innerText||'';
 const text=full.split(/(?:About this item|Product Details|Find alternative|Guests also viewed|Q&A)\s*\n/)[0];
 const boundary=[...root.querySelectorAll('h2,h3,h4,[role="heading"]')].find(h=>
   /^(?:About this item|Product Details|Find alternative|Guests also viewed|Q&A)$/i.test(h.innerText.trim()));
 const enter=[...root.querySelectorAll('button,[role="button"]')].some(b=>
   boundary && (b.compareDocumentPosition(boundary)&Node.DOCUMENT_POSITION_FOLLOWING) &&
   /^enter (?:the )?drawing$/i.test((b.innerText||b.getAttribute('aria-label')||'').trim()) &&
   !b.disabled && b.getAttribute('aria-disabled')!=='true' && b.getClientRects().length>0 &&
   getComputedStyle(b).visibility!=='hidden');
 return {title:document.title,text,h1,enterEnabled:enter,
   thirdParty:/sold (?:&|and) shipped by|Target Plus.*Partner/i.test(text),
   deadline:(text.match(/(?:enter by|entries close|drawing closes)[^\n]{0,100}/i)||[])[0]||''};
}'''


class Monitor:
    def __init__(self, once=False):
        self.config=json.loads((ROOT/'catalog.json').read_text(encoding='utf-8'))
        self.catalog=self.config['products']
        self.once=once
        PRIVATE.mkdir(mode=0o700,exist_ok=True)
        PRIVATE.chmod(0o700)
        try:self.state=json.loads((PRIVATE/'state.json').read_text())
        except (OSError,ValueError):self.state={'products':{},'backoff':{}}
        self.retained={}
        self.semaphore=asyncio.Semaphore(3)

    def checkpoint(self):
        write_json(PRIVATE/'state.json',self.state)

    async def inspect(self, context, product):
        key=product['retailer']+':'+product['id']
        host=urlparse(product['url']).hostname
        if key not in self.retained and self.state['backoff'].get(host,0)>time.time():
            return {'state':'deferred','reason':'host_backoff'}
        page=self.retained.get(key)
        retain=page is not None
        try:
            if page is None:
                page=await context.new_page()
                response=await page.goto(product['url'],wait_until='domcontentloaded',timeout=25000)
                status=response.status if response else None
                if status in (403,429) or status and status>=500:
                    self.state['backoff'][host]=time.time()+900
                    return {'state':'blocked','reason':f'http_{status}'}
                await page.wait_for_timeout(3500)
            else:status=None
            snapshot=await page.evaluate(SNAPSHOT_JS)
            snapshot.update(http=status,url=page.url)
            expected=re.search(r'(?:/A-|/)(\d+)(?:\.html)?$',urlparse(product['url']).path)
            if not expected:expected=re.search(r'product\.(\d+)\.html$',urlparse(product['url']).path)
            same_product=bool(expected and expected.group(1) in urlparse(page.url).path)
            snapshot['productValid']=same_product and bool(re.search(r'pok[eé]mon|one piece',snapshot['h1'],re.I))
            observation=classify(product,snapshot)
            if observation['state']=='blocked':self.state['backoff'][host]=time.time()+900
            if product['retailer']=='Costco' and observation['state']=='open':
                # Keep the detected waiting-room tab intact; never click or reload it.
                self.retained[key]=page;retain=True
            elif retain and observation['state']=='closed':
                self.retained.pop(key,None);retain=False
            return observation
        except Exception as error:
            # Exception text can contain redirected URLs/tokens, so only log the type.
            return {'state':'error','reason':type(error).__name__}
        finally:
            if page is not None and not retain:await page.close()

    async def process(self, context, product):
        async with self.semaphore:
            observation=await self.inspect(context,product)
            key=product['retailer']+':'+product['id']
            current,pending=update_event(self.state['products'].get(key,{}),observation,product)
            self.state['products'][key]=current
            self.checkpoint()
            pending=(observation['state']=='open' and not current.get('knownInitialEventSuppressed'))
            if pending and notifications.activated() and notifications.clients() and not self.once:
                label='waiting room detected' if product['retailer']=='Costco' else 'drawing entry detected'
                stamp=datetime.now(ZoneInfo(PACIFIC)).strftime('%b %d, %Y %I:%M %p %Z')
                message=f"{product['retailer']} {label}\n\n{product['name']}\n{product['url']}\n\nChecked: {stamp}\n"
                if product['retailer']=='Target' and current.get('event')!='drawing-entry':
                    message+='Entry details: '+current.get('event','')+'\n'
                message+='Open the product page to join or enter. Entry does not guarantee selection or stock.'
                await notifications.deliver_pending(current,message)
                current['signalAccepted']=current.get('deliveries',{}).get('signal',{}).get('accepted',False)
                log.info('Delivery state for %s: accepted=%s errors=%s',key,
                         list(current.get('deliveries',{})),list(current.get('deliveryErrors',{})))
                self.checkpoint()

    async def discover_costco(self,context):
        # Discover beyond saved products, but never bypass retailer backoff.
        status=self.state.setdefault('costcoDiscovery',{})
        if self.state['backoff'].get('www.costco.com',0)>time.time():
            status.update(state='deferred',reason='host_backoff',checkedAt=utc())
            return []
        if status.get('nextCheckAt',0)>time.time():return []
        now=time.time()
        status['nextCheckAt']=(int(now//costco_discovery.INTERVAL_SECONDS)+1)*costco_discovery.INTERVAL_SECONDS
        # Resume a bounded scan instead of repeatedly ignoring later result pages.
        pending=list(dict.fromkeys(status.get('pendingPages',[])+costco_discovery.SEARCH_URLS))
        visited=set();added=[];found=0
        status.update(state='scanning',reason=None,pagesChecked=0,added=0,checkedAt=utc(),
                      scope='public_pokemon_searches',wholeSiteCoverage=False,
                      intervalSeconds=costco_discovery.INTERVAL_SECONDS)
        try:
            while pending and len(visited)<costco_discovery.MAX_PAGES:
                url=pending.pop(0)
                # Validate persisted pagination URLs as strictly as new links.
                if url not in costco_discovery.SEARCH_URLS and not any(
                    url in costco_discovery.next_pages([{'url':url,'name':'Next'}],seed)
                    for seed in costco_discovery.SEARCH_URLS):continue
                if url in visited:continue
                visited.add(url)
                page=await context.new_page()
                try:
                    response=await page.goto(url,wait_until='domcontentloaded',timeout=25000)
                    code=response.status if response else None
                    if code in (403,429) or code and code>=500:
                        self.state['backoff']['www.costco.com']=time.time()+900
                        status.update(state='blocked',reason=f'http_{code}')
                        pending.insert(0,url)
                        break
                    await page.wait_for_timeout(2500)
                    text=await page.locator('body').inner_text()
                    if re.search(r'captcha|verify.*human|access denied|unusual traffic|robot check',text,re.I):
                        self.state['backoff']['www.costco.com']=time.time()+900
                        status.update(state='blocked',reason='challenge')
                        pending.insert(0,url)
                        break
                    links=await page.locator('a[href]').evaluate_all(costco_discovery.LINKS_JS)
                    # rel=next can be an icon with no accessible text.
                    pagination=[dict(link,name='Next') if link.get('next') else link for link in links]
                    for next_url in costco_discovery.next_pages(pagination,url):
                        if next_url not in visited and next_url not in pending:pending.append(next_url)
                    if url==costco_discovery.ANNIVERSARY_URL:
                        links.extend(await costco_discovery.suggestion_links(page))
                    seen_products=costco_discovery.candidates(links,set())
                    found+=len(seen_products)
                    products=costco_discovery.candidates(links,{p['id'] for p in self.catalog if p['retailer']=='Costco'})
                    self.catalog.extend(products);added.extend(products)
                    status['pagesChecked']+=1
                except Exception as error:
                    status.update(state='error',reason=type(error).__name__)
                    pending.insert(0,url)
                    break
                finally:await page.close()
            if added:
                self.config['products']=self.catalog
                write_json(ROOT/'catalog.json',self.config)
            if status['state']=='scanning':
                status.update(state='partial' if pending else 'checked' if found else 'unverified',
                              reason=None if found else 'no_product_links')
        except Exception as error:
            status.update(state='error',reason=type(error).__name__,checkedAt=utc())
        finally:
            status.update(added=len(added),productLinksFound=found,pendingPages=pending,checkedAt=utc())
            self.checkpoint()
        return added

    async def report_costco_coverage(self):
        readings=[self.state['products'].get('Costco:'+p['id'],{})
                  for p in self.catalog if p['retailer']=='Costco']
        unavailable=bool(readings) and all(r.get('state') in ('blocked','deferred','error') for r in readings)
        coverage=self.state.setdefault('costcoCoverage',{})
        if unavailable:
            coverage.setdefault('unavailableSince',time.time())
            coverage['state']='unavailable'
            if time.time()-coverage['unavailableSince']<900:return
            event=coverage.setdefault('outage',{})
            message=('MONITORING PROBLEM: Costco checks are unavailable.\n\n'
                     'The monitor has been blocked, deferred, or failing for at least 15 minutes. '
                     'Live waiting rooms may be missed. No queue or stock availability is confirmed. '
                     'Check Costco manually until coverage recovers.')
        else:
            coverage['state']='readings_available' if readings else 'no_products'
            coverage.pop('unavailableSince',None)
            previous=coverage.get('outage',{})
            if not any(r.get('accepted') for r in previous.get('deliveries',{}).values()):return
            event=coverage.setdefault('recovery',{})
            message=('Costco monitoring update: at least one watched page can be checked again. '
                     'This does not confirm full coverage or a live waiting room.')
        if not self.once and notifications.activated():
            await notifications.deliver_pending(event,message)
            if not unavailable and all(event.get('deliveries',{}).get(name,{}).get('accepted') for name in notifications.clients()):
                coverage.pop('outage',None);coverage.pop('recovery',None)
        self.checkpoint()

    async def discover(self, context):
        status=self.state.setdefault('targetDiscovery',{})
        if self.state['backoff'].get('www.target.com',0)>time.time():
            status.update(state='deferred',reason='host_backoff',checkedAt=utc())
            return []
        if status.get('nextCheckAt',0)>time.time():return []
        interval=max(600,int(self.config.get('targetDiscoveryIntervalSeconds',600)))
        status.update(nextCheckAt=(int(time.time()//interval)+1)*interval,
                      intervalSeconds=interval,games=['Pokemon TCG','One Piece TCG'],
                      state='scanning',searches={},checkedAt=utc())
        known={p['id'] for p in self.catalog if p['retailer']=='Target'}
        candidates=[]
        for url in self.config.get('discoveryUrls',[]):
            page=await context.new_page()
            try:
                response=await page.goto(url,wait_until='domcontentloaded',timeout=25000)
                if response and (response.status in (403,429) or response.status>=500):
                    self.state['backoff']['www.target.com']=time.time()+900
                    status['searches'][url]={'state':'blocked','reason':f'http_{response.status}'}
                    break
                await page.wait_for_timeout(2500)
                text=await page.locator('body').inner_text()
                if re.search(r'captcha|verify.*human|access denied|unusual traffic|robot check',text,re.I):
                    self.state['backoff']['www.target.com']=time.time()+900
                    status['searches'][url]={'state':'blocked','reason':'challenge'}
                    break
                links=await page.locator('a[href*="/p/"]').evaluate_all('(as)=>as.map(a=>({url:a.href,name:a.innerText||a.getAttribute("aria-label")||a.querySelector("img")?.alt||""}))')
                eligible=0
                for link in links:
                    parsed=urlparse(link['url']);match=re.search(r'/A-(\d+)',parsed.path)
                    if parsed.scheme!='https' or parsed.netloc!='www.target.com' or not match:continue
                    id=match.group(1);name=link['name'].strip()
                    if not re.search(r'pok[eé]mon|one piece',name,re.I):continue
                    if not re.search(r'card game|trading card|tcg|booster|trainer box|collection|illustration box|ex box|\btins?\b|starter deck|double pack',name,re.I):continue
                    eligible+=1
                    if id in known:continue
                    known.add(id)
                    candidates.append({'id':id,'name':name[:200],'url':f'https://www.target.com/p/-/A-{id}',
                                       'retailer':'Target','candidate':True})
                status['searches'][url]={'state':'checked' if eligible else 'unverified','productLinks':eligible}
            except Exception as e:
                status['searches'][url]={'state':'error','reason':type(e).__name__}
                log.info('Discovery unavailable (%s)',type(e).__name__)
            finally:await page.close()
        # Candidates are checked for product identity and marketplace seller before alerting.
        self.catalog.extend(candidates)
        if candidates:
            self.config['products']=self.catalog
            write_json(ROOT/'catalog.json',self.config)
            log.info('Added %d discovery candidates',len(candidates))
        statuses=[result['state'] for result in status['searches'].values()]
        status.update(state='checked' if statuses and len(statuses)==len(self.config.get('discoveryUrls',[])) and all(s=='checked' for s in statuses) else 'limited',
                      added=len(candidates),checkedAt=utc())
        self.checkpoint()
        return candidates

    async def check_walmart(self,context):
        if not self.config.get('walmartDrawHub'):return
        current=self.state.setdefault('walmartHub',{'products':{}})
        current.setdefault('products',{})
        now=datetime.now(timezone.utc)
        if self.state['backoff'].get('www.walmart.com',0)>time.time():
            current.update(status='deferred',reason='host_backoff',checkedAt=utc())
            await self.check_walmart_reports(current,now)
            return
        result=await walmart_draws.inspect_hub(context,now)
        current.update(status=result['status'],reason=result.get('reason'),checkedAt=utc())
        if result['status']=='blocked':self.state['backoff']['www.walmart.com']=time.time()+900
        for item in result['items']:
            previous=current['products'].get(item['id'],{})
            if item.get('event') and previous.get('event')!=item['event']:
                previous={'stages':{}}
            previous.update(item,checkedAt=utc())
            current['products'][item['id']]=previous
            if item['state'] not in ('open','upcoming') or self.once or not notifications.activated():continue
            stage=previous.setdefault('stages',{}).setdefault(item['state'],{})
            report_key=self.walmart_report_key(item)
            backup=current.get('reportReceipts',{}).get(report_key,{})
            for channel, receipt in backup.get('deliveries',{}).items():
                if receipt.get('accepted'):
                    stage.setdefault('deliveries',{}).setdefault(channel,receipt)
            label='drawing entry window open' if item['state']=='open' else 'upcoming drawing listed'
            start=datetime.fromisoformat(item['start']).astimezone(ZoneInfo(PACIFIC))
            end=datetime.fromisoformat(item['end']).astimezone(ZoneInfo(PACIFIC))
            window=start.strftime('%b %d, %Y %I:%M %p')+' – '+end.strftime('%b %d, %Y %I:%M %p %Z')
            message=(f"Walmart {label}\n\n{item['name']}\n{item['url']}\n\nEntry window: {window}\n"
                     f"Checked: {now.astimezone(ZoneInfo(PACIFIC)).strftime('%b %d, %Y %I:%M %p %Z')}\n\n"
                     'Review the drawing rules before entering. Walmart may automatically place and charge an order if you enter and are selected. The monitor does not enter for you.')
            await notifications.deliver_pending(stage,message)
        if result['status']!='checked':
            await self.check_walmart_reports(current,now)
        self.checkpoint()

    @staticmethod
    def walmart_report_key(item):
        game=item.get('game') or ('One Piece' if 'one piece' in item['name'].casefold() else 'Pokémon')
        end=datetime.fromisoformat(item['end']).astimezone(timezone.utc).isoformat()
        return f"{game}|{item['state']}|{end}"

    async def check_walmart_reports(self,current,now):
        health=current.setdefault('reports',{})
        if now.timestamp()<health.get('nextCheckAt',0):
            return
        items,sources=await walmart_reports.check(now)
        if all(status=='checked' for status in sources.values()):
            current['reminderCandidates']=[item for item in items if item['state']=='upcoming']
        elif items:
            pending={self.walmart_report_key(item):item for item in current.get('reminderCandidates',[])}
            pending.update({self.walmart_report_key(item):item for item in items if item['state']=='upcoming'})
            current['reminderCandidates']=[item for item in pending.values() if datetime.fromisoformat(item['start'])>now]
        health.update(checkedAt=utc(),nextCheckAt=now.timestamp()+walmart_reports.INTERVAL_SECONDS,
                      sources=sources,reportedDrawings=len(items))
        self.checkpoint()
        if not self.once and notifications.activated():
            for item in items:
                end=datetime.fromisoformat(item['end'])
                if end<=datetime.now(timezone.utc):
                    continue
                key=self.walmart_report_key(item)
                stage=current.setdefault('reportReceipts',{}).setdefault(key,{})
                for direct in current['products'].values():
                    if direct.get('end') and self.walmart_report_key(direct)==key:
                        for channel, receipt in direct.get('stages',{}).get(item['state'],{}).get('deliveries',{}).items():
                            if receipt.get('accepted'):
                                stage.setdefault('deliveries',{}).setdefault(channel,receipt)
                pacific=ZoneInfo(PACIFIC)
                timing=f"Reported close: {end.astimezone(pacific):%b %d, %I:%M %p %Z}"
                if item['start']:
                    start=datetime.fromisoformat(item['start']).astimezone(pacific)
                    timing=f"Reported opening: {start:%b %d, %I:%M %p %Z}\n"+timing
                label='reported open' if item['state']=='open' else 'reported upcoming'
                message=(f"Walmart {item['game']} drawing — {label}\n\n{item['name']}\n{timing}\n"
                         f"{item['url']}\n\nSource: {item['source']}\n"
                         "Check Walmart for current entry details. If selected, Walmart may place and charge an order.")
                await notifications.deliver_pending(stage,message)
                self.checkpoint()
        self.checkpoint()

    async def check_costco_reports(self):
        now=datetime.now(timezone.utc)
        health=self.state.setdefault('costcoReports',{})
        verify=self.config.get('costcoVerifyReports',True)
        if now.timestamp()<health.get('nextCheckAt',0):
            return set(health.get('priorityProductIds',[])) if verify else set()
        all_products=self.config.get('costcoAllRestockdProducts',False) and not verify
        reports,sources=await costco_reports.check(now,include_product_updates=all_products)
        watched={}
        focused=(self.config.get('costcoReportTriggeredOnly',False) or
                 not self.config.get('costcoDiscoveryEnabled',True))
        if focused:
            for product in self.catalog:
                if product['retailer']!='Costco':
                    continue
                url_id=re.search(r'(\d+)(?:\.html)?/?$',urlparse(product['url']).path)
                for alias in (product['id'],product.get('itemNumber'),url_id.group(1) if url_id else None):
                    if alias:
                        watched[alias]=product['id']
            if not all_products:
                reports=[report for report in reports if report['id'] in watched]
        health.update(checkedAt=utc(),nextCheckAt=now.timestamp()+costco_reports.INTERVAL_SECONDS,
                      sources=sources,reportedQueues=sum(r.get('status','queue')=='queue' for r in reports),
                      reportedProducts=len(reports))
        if focused and verify:
            priorities={watched[report['id']] for report in reports}
            health['priorityProductIds']=sorted(priorities)
            self.checkpoint()
            return priorities
        health['priorityProductIds']=[]
        receipts=self.state.setdefault('costcoReportReceipts',{})
        # Keep the retry history longer than the report freshness window.
        for key,event in list(receipts.items()):
            if event['postedAt']<now.timestamp()-86400:
                del receipts[key]
        if not self.once and notifications.activated():
            for report in reports:
                product_id=watched.get(report['id'],report['id'])
                status=report.get('status','queue')
                key=f"{product_id}|{report['posted'].isoformat()}"
                if status!='queue':
                    key+=f"|{status}"
                event=receipts.setdefault(key,{'postedAt':report['posted'].timestamp()})
                direct=self.state['products'].get('Costco:'+product_id,{})
                detected=direct.get('detectedAt')
                if status=='queue' and direct.get('state')=='open' and detected and abs(
                        datetime.fromisoformat(detected)-report['posted'])<=costco_reports.MAX_AGE:
                    for channel,receipt in direct.get('deliveries',{}).items():
                        if receipt.get('accepted'):
                            event.setdefault('deliveries',{}).setdefault(channel,receipt)
                labels={'queue':'queue — reported open','restock':'stock reported available',
                        'closed':'reported closed or sold out','listing':'listing reported, availability unconfirmed'}
                label=labels[status]
                message=(f"Costco Pokémon {label}\n\n{report['name']}\n"
                         f"{report['url']}\n\nCheck Costco for current queue and stock status.\n"
                         f"Source: {report.get('source',costco_reports.FEED)}")
                await notifications.deliver_pending(event,message)
                self.checkpoint()
        self.checkpoint()
        return set()

    async def check_bandai(self,context):
        health=self.state.setdefault('bandaiCards',{})
        now=time.time()
        if now<health.get('nextCheckAt',0):
            return
        result=await bandai_cards.inspect(context)
        cards=result['cards']
        health.update(state=result['state'],reason=result.get('reason'),checkedAt=utc(),
                      nextCheckAt=now+bandai_cards.INTERVAL_SECONDS,available=len(cards),
                      expected=result.get('expected'))
        saved=self.state.setdefault('bandaiProducts',{})
        if result['state']=='checked':
            for product_id in saved.keys()-cards.keys():
                saved[product_id]['status']='unavailable'
        for product_id,card in cards.items():
            event=saved.get(product_id,{})
            if event.get('status')!=card['status']:
                event={'status':card['status'],'detectedAt':utc()}
                saved[product_id]=event
            if not self.once and notifications.activated():
                label='in stock' if card['status']=='in_stock' else 'preorder open'
                message=f"Premium Bandai USA · {label}\n\n{card['name']}\n{card['price']}\n{card['url']}"
                await notifications.deliver_pending(event,message)
                self.checkpoint()
        self.checkpoint()

    async def check_cycle(self,context):
        delay=self.config.get('costcoItemDelaySeconds',0)
        report_triggered=self.config.get('costcoReportTriggeredOnly',False)
        if delay or report_triggered:
            costco=[p for p in self.catalog if p['retailer']=='Costco']
            if report_triggered:
                reported=await self.check_costco_reports()
                costco=[p for p in costco if p['id'] in reported]
                self.state['costcoCoverage']={'state':'report_triggered' if self.config.get(
                    'costcoVerifyReports',True) else 'restockd_only'}
            elif not self.config.get('costcoDiscoveryEnabled',True):
                priorities=await self.check_costco_reports()
                costco.sort(key=lambda p:p['id'] not in priorities)
            for index,product in enumerate(costco):
                if index and self.state['backoff'].get('www.costco.com',0)<=time.time():
                    await asyncio.sleep(delay)
                await self.process(context,product)
            await asyncio.gather(*(self.process(context,p) for p in self.catalog if p['retailer']!='Costco'))
        else:
            await asyncio.gather(*(self.process(context,p) for p in self.catalog))
        if not report_triggered and self.config.get('costcoDiscoveryEnabled',True):
            added=await self.discover_costco(context)
            await asyncio.gather(*(self.process(context,p) for p in added))
        else:
            self.state['costcoDiscovery']={'state':'disabled','scope':'focused_watch_list'}
        if not report_triggered:
            await self.report_costco_coverage()
        target_added=await self.discover(context)
        await asyncio.gather(*(self.process(context,p) for p in target_added))
        await self.check_walmart(context)

    async def run(self):
        from playwright.async_api import async_playwright
        async with async_playwright() as playwright:
            context=await playwright.chromium.launch_persistent_context(str(PRIVATE/'browser'),headless=True)
            try:
                while True:
                    start=time.time()
                    self.state['cycleStartedAt']=utc();self.checkpoint()
                    await self.check_cycle(context)
                    if (not self.config.get('costcoReportTriggeredOnly',False) and
                            self.config.get('costcoDiscoveryEnabled',True)):
                        await self.check_costco_reports()
                    await self.check_bandai(context)
                    counts={}
                    for product in self.catalog:
                        item=self.state['products'].get(product['retailer']+':'+product['id'])
                        if item:
                            counts[item['state']]=counts.get(item['state'],0)+1
                    self.state['lastCycleFinishedAt']=utc();self.checkpoint()
                    write_json(ROOT/'health.json',{'checkedAt':utc(),'catalogCount':len(self.catalog),
                        'counts':counts,'signalReady':signal_client.ready(),'discordReady':discord_client.ready(),
                        'deliveryActivated':notifications.activated(),
                        'costcoCoverage':self.state.get('costcoCoverage',{}),
                        'costcoDiscovery':self.state.get('costcoDiscovery',{}),
                        'costcoReports':self.state.get('costcoReports',{}),
                        'bandaiCards':self.state.get('bandaiCards',{}),
                        'targetDiscovery':self.state.get('targetDiscovery',{}),
                        'walmart':{key:value for key,value in self.state.get('walmartHub',{}).items() if key not in ('products','reportReceipts')},
                        'limitations':'Unrecognized, signed-out, challenged and rate-limited pages remain unverified; no bypass or automatic entry.',
                        'intervalSeconds':self.config.get('intervalSeconds',300)})
                    log.info('Cycle complete: %s',json.dumps(counts))
                    if self.once:break
                    await asyncio.sleep(max(5,self.config.get('intervalSeconds',300)-(time.time()-start)))
            finally:await context.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--once',action='store_true')
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    asyncio.run(Monitor(once=args.once).run())
