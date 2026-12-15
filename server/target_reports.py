"""Scheduled public Target drawing reports. Reports are never called verified stock."""
import argparse
import asyncio
from datetime import datetime,timedelta,timezone
from html.parser import HTMLParser
import json
import logging
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request,HTTPRedirectHandler,build_opener
from zoneinfo import ZoneInfo

import notifications

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'.private'
SOURCE='https://rincontcg.app/drops/target'
SUPPORT='https://printedprice.com/windows?game=pokemon'
ONE_PIECE_SOURCE='https://printedprice.com/windows?game=onepiece'
log=logging.getLogger('target-reports')
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}


class Node:
    def __init__(self,tag='',attrs=()):self.tag=tag;self.attrs=dict(attrs);self.children=[]
    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child,Node):yield from child.walk()
    def text(self):
        if self.tag in ('script','style'):return ''
        return ' '.join(child.text() if isinstance(child,Node) else child for child in self.children)


class Document(HTMLParser):
    def __init__(self,html):
        super().__init__(convert_charrefs=True)
        self.root=Node();self.stack=[self.root];self.feed(html)
    def handle_starttag(self,tag,attrs):
        node=Node(tag,attrs);self.stack[-1].children.append(node)
        if tag not in VOID:self.stack.append(node)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)
    def handle_endtag(self,tag):
        for index in range(len(self.stack)-1,0,-1):
            if self.stack[index].tag==tag:
                del self.stack[index:];break
    def handle_data(self,data):self.stack[-1].children.append(data)


def product_id(url):
    parsed=urlparse(url)
    if parsed.scheme!='https' or parsed.netloc!='www.target.com':return None
    match=re.fullmatch(r'/p/(?:[^?#]*/)?A-(\d+)/?',parsed.path)
    return match.group(1) if match else None


def closing_time(text,now):
    match=re.search(r'Closes\s+(?:[A-Za-z]{3},?\s+)?([A-Za-z]{3})\s+(\d{1,2}),\s+(?:(20\d{2}),?\s+)?(\d{1,2}:\d{2})\s*(AM|PM)\s+(CST|CDT|CT|EST|EDT|ET|PST|PDT|PT|UTC)\b',text,re.I)
    if not match:return None
    month,day,year,clock,period,zone=match.groups()
    try:
        month=datetime.strptime(month.title(),'%b').month
        local=now.astimezone(ZoneInfo('America/Los_Angeles'))
        inferred=local.year+(1 if local.month==12 and month==1 else -1 if local.month==1 and month==12 else 0)
        naive=datetime.strptime(f'{year or inferred}-{month}-{day} {clock} {period.upper()}','%Y-%m-%d %I:%M %p')
        zones={'CT':ZoneInfo('America/Chicago'),'ET':ZoneInfo('America/New_York'),'PT':ZoneInfo('America/Los_Angeles')}
        offsets={'CST':-6,'CDT':-5,'EST':-5,'EDT':-4,'PST':-8,'PDT':-7,'UTC':0}
        tz=zones[zone.upper()] if zone.upper() in zones else timezone(timedelta(hours=offsets[zone.upper()]))
        end=naive.replace(tzinfo=tz).astimezone(timezone.utc)
        return end if now<end<=now+timedelta(days=90) else None
    except ValueError:return None


def parse_reports(html,now):
    root=Document(html).root
    recognized=any(n.tag in ('h1','h2') and re.search(r'Target.*drawing',n.text(),re.I) for n in root.walk())
    if not recognized:raise ValueError('Report page structure not recognized')
    reports={}
    for card in root.walk():
        if card.tag!='li':continue
        nodes=list(card.walk())
        heading=next((n for n in nodes if n.tag=='h4'),None)
        if heading is None or not any(n.tag=='span' and n.text().strip()=='Open now' for n in nodes):continue
        entry=next((n for n in nodes if n.tag=='a' and 'data-drawing-entry' in n.attrs),None)
        if entry is None:continue
        item=product_id(entry.attrs.get('href',''))
        end=closing_time(card.text(),now)
        if not item or not end:continue
        price=re.search(r'\$\d[\d,]*(?:\.\d{2})?',card.text())
        reports[item]={'id':item,'name':' '.join(heading.text().split())[:200],
                       'url':'https://www.target.com/p/-/A-'+item,
                       'deadline':end.isoformat(),'source':SOURCE,
                       'price':price.group(0) if price else 'Not confirmed'}
    return list(reports.values())


def supporting_products(html):
    """Supplementary corroboration only: no deadline-free alerts from this source."""
    items=set()
    for card in Document(html).root.walk():
        if card.tag!='article' or 'st-open' not in card.attrs.get('class','').split():continue
        nodes=list(card.walk())
        if not any(n.tag=='h3' and n.text().strip()=='Target' for n in nodes):continue
        if 'Pokémon' not in card.text() and 'Pokemon' not in card.text():continue
        for anchor in nodes:
            item=product_id(anchor.attrs.get('href','')) if anchor.tag=='a' else None
            if item:items.add(item)
    return items


def parse_one_piece_reports(html,now):
    root=Document(html).root
    if not any(n.tag=='h1' and n.text().strip()=='Buying Windows' for n in root.walk()):
        raise ValueError('One Piece report page structure not recognized')
    results=[]
    for card in root.walk():
        if card.tag!='article' or 'st-open' not in card.attrs.get('class','').split():continue
        nodes=list(card.walk());text=card.text()
        if not re.search(r'One Piece',text,re.I) or not re.search(r'drawing|entries are open',text,re.I):continue
        if not any(n.tag=='h3' and n.text().strip()=='Target' for n in nodes):continue
        item=next((product_id(n.attrs.get('href','')) for n in nodes if n.tag=='a' and product_id(n.attrs.get('href',''))),None)
        end=closing_time(text,now)
        heading=next((n for n in nodes if 'wcard-what' in n.attrs.get('class','').split()),None)
        if not item or not end or heading is None:continue
        price=re.search(r'\$\d[\d,]*(?:\.\d{2})?',text)
        results.append({'id':item,'name':' '.join(heading.text().split())[:200],
                        'url':'https://www.target.com/p/-/A-'+item,'deadline':end.isoformat(),
                        'price':price.group(0) if price else 'Not confirmed',
                        'source':ONE_PIECE_SOURCE,'game':'One Piece TCG'})
    return results


class SameHostRedirects(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if urlparse(newurl).scheme!='https' or urlparse(newurl).netloc!=urlparse(req.full_url).netloc:
            raise HTTPError(req.full_url,code,'Unexpected report redirect',headers,fp)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch(url):
    request=Request(url,headers={'User-Agent':'TCGWatch/1.0 (public drawing reports; checks every 15 minutes)',
                                 'Cache-Control':'no-cache'})
    with build_opener(SameHostRedirects()).open(request,timeout=25) as response:
        data=response.read(2_000_001)
        if len(data)>2_000_000:raise ValueError('Report response too large')
        return data.decode('utf-8')


def save(path,data):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    temp.chmod(0o600);temp.replace(path)


def message(report):
    end=datetime.fromisoformat(report['deadline']).astimezone(ZoneInfo('America/Los_Angeles'))
    game='ONE PIECE TCG' if report.get('game')=='One Piece TCG' else 'POKEMON TCG'
    return ('TARGET '+game+' DRAWING - REPORTED OPEN\n\n'+report['name']+
            '\nReported price: '+report['price']+'\nReported deadline: '+end.strftime('%b %d, %Y at %I:%M %p %Z')+
            '\n\n'+report['url']+'\n\nSource: '+report['source']+
            '\n\nReported by a public drawing tracker; an enabled entry button has not been independently verified. '
            'Sign in to Target and confirm Enter drawing and the deadline before entering.')


async def check(send=True):
    now=datetime.now(timezone.utc)
    path=PRIVATE/'target-drawing-reports.json'
    # A damaged receipt store must not silently reset and resend every event.
    state=json.loads(path.read_text()) if path.exists() else {'events':{}}
    health={'checkedAt':now.isoformat(),'intervalSeconds':900,'sources':{},'reportedOpen':0,
            'directTargetVerification':False,'deliveryActivated':notifications.activated()}
    reports=[];support=set()
    try:
        reports=parse_reports(await asyncio.to_thread(fetch,SOURCE),now)
        health['sources'][SOURCE]={'status':'checked','reportedOpen':len(reports)}
    except Exception as error:health['sources'][SOURCE]={'status':'unavailable','reason':type(error).__name__}
    try:
        support=supporting_products(await asyncio.to_thread(fetch,SUPPORT))
        health['sources'][SUPPORT]={'status':'checked','supportingProducts':len(support)}
    except Exception as error:health['sources'][SUPPORT]={'status':'unavailable','reason':type(error).__name__}
    try:
        one_piece=parse_one_piece_reports(await asyncio.to_thread(fetch,ONE_PIECE_SOURCE),now)
        reports.extend(one_piece)
        health['sources'][ONE_PIECE_SOURCE]={'status':'checked','reportedOpen':len(one_piece),
                                           'scope':'Target drawing cards with explicit closing times'}
    except Exception as error:health['sources'][ONE_PIECE_SOURCE]={'status':'unavailable','reason':type(error).__name__}
    for report in reports:
        key='Target:'+report['id']+':'+report['deadline']
        event=state['events'].setdefault(key,{'firstReportedAt':now.isoformat()})
        event.update(report,lastReportedAt=now.isoformat(),corroborated=report['id'] in support)
        if send and health['deliveryActivated'] and datetime.now(timezone.utc)<datetime.fromisoformat(report['deadline']):
            await notifications.deliver_pending(event,message(report))
        save(path,state)
    health['reportedOpen']=len(reports)
    primary=[health['sources'][source]['status'] for source in [SOURCE,ONE_PIECE_SOURCE]]
    health['status']='checked' if all(s=='checked' for s in primary) else 'limited' if 'checked' in primary else 'unavailable'
    health['games']=['Pokemon TCG','One Piece TCG']
    health['deliveryErrors']={key:event['deliveryErrors'] for key,event in state['events'].items() if event.get('deliveryErrors') and event.get('deadline','')>now.isoformat()}
    state['lastRunAt']=now.isoformat();save(path,state)
    save(ROOT/'target-reports-health.json',health)
    return health


def main():
    import fcntl
    parser=argparse.ArgumentParser();parser.add_argument('--check-only',action='store_true')
    args=parser.parse_args()
    PRIVATE.mkdir(mode=0o700,exist_ok=True)
    with (PRIVATE/'target-reports.lock').open('w') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 0
        health=asyncio.run(check(send=not args.check_only))
        print(json.dumps(health))
        return 0 if health['status']=='checked' and not health['deliveryErrors'] else 1


if __name__=='__main__':raise SystemExit(main())
