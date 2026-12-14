"""Read Walmart's public drawing hub; never submit an entry or touch checkout."""
from datetime import datetime, timedelta, timezone
import hashlib
import re
from zoneinfo import ZoneInfo

HUB='https://www.walmart.com/shop/collectibles/draw'
WINDOW=re.compile(
    r'Drawing entry window\s+(?P<month>[A-Za-z]{3})\s+(?P<day>\d{1,2})'
    r'(?:,?\s+(?P<year>20\d{2}))?,\s*'
    r'(?P<start>\d{1,2}:\d{2}\s*[ap]m)\s*[-–]\s*'
    r'(?P<end>\d{1,2}:\d{2}\s*[ap]m)\s*'
    r'(?P<zone>PST|PDT|EST|EDT|CST|CDT|MST|MDT|PT|ET|CT|MT)\b',re.I)
OFFSETS={'PST':-8,'PDT':-7,'EST':-5,'EDT':-4,'CST':-6,'CDT':-5,'MST':-7,'MDT':-6}
ZONES={'PT':'America/Los_Angeles','ET':'America/New_York','CT':'America/Chicago','MT':'America/Denver'}


def entry_window(text,now):
    match=WINDOW.search(text)
    if not match:return None
    data=match.groupdict();zone=data['zone'].upper()
    tz=timezone(timedelta(hours=OFFSETS[zone])) if zone in OFFSETS else ZoneInfo(ZONES[zone])
    local=now.astimezone(tz)
    years=[int(data['year'])] if data['year'] else [local.year-1,local.year,local.year+1]
    starts=[]
    for year in years:
        try:
            value=f"{year} {data['month']} {data['day']} {data['start']}"
            starts.append(datetime.strptime(re.sub(r'\s+([ap]m)',r'\1',value,flags=re.I),'%Y %b %d %I:%M%p').replace(tzinfo=tz))
        except ValueError:continue
    if not starts:return None
    start=min(starts,key=lambda d:abs((d-local).total_seconds()))
    end_time=datetime.strptime(re.sub(r'\s+','',data['end']),'%I:%M%p').time()
    end=start.replace(hour=end_time.hour,minute=end_time.minute)
    if end<=start:end+=timedelta(days=1)
    return start,end


def parse_hub(text,now):
    """Keep card entry windows separate from result dates and archive sections."""
    section='unknown';name=None;items=[]
    for raw in text.splitlines():
        line=raw.strip()
        if re.match(r'^(?:closed drawings|drawing(?:s)? you missed|past drawings)',line,re.I):
            section='closed';name=None;continue
        if re.match(r'^upcoming drawings',line,re.I):
            section='upcoming';name=None;continue
        if re.match(r'^(?:open drawings|current drawings|live drawings|active drawings)',line,re.I):
            section='open';name=None;continue
        if re.search(r'pok[eé]mon|one piece',line,re.I) and not re.search(r'^(?:drawing|closed|upcoming|open|current)',line,re.I):
            name=line[:220]
            continue
        if name and re.match(r'Drawing (?:entry window|results by)',line,re.I):
            id=hashlib.sha256(name.casefold().encode('utf-8')).hexdigest()[:20]
            window=entry_window(line,now)
            item={'id':id,'name':name,'url':HUB,'details':line,'state':'unknown'}
            if section=='closed' or re.match(r'Drawing results by',line,re.I):
                item['state']='closed'
            elif window:
                start,end=window
                item.update(start=start.isoformat(),end=end.isoformat(),
                            event=start.isoformat()+'/'+end.isoformat())
                item['state']='upcoming' if now<start else 'open' if now<end else 'closed'
            items.append(item);name=None
            continue
        # A different product title must not lend its window to the previous TCG card.
        if name and line and re.search(r'[A-Za-z]',line) and not re.match(
                r'^(?:Now\$|current price|was\b|\d+(?:\.\d+)?\s+out of|\d+\s+.*reviews?\b)',line,re.I):
            name=None
    return items


async def inspect_hub(context,now):
    page=await context.new_page()
    try:
        response=await page.goto(HUB,wait_until='domcontentloaded',timeout=25000)
        if response and (response.status in (403,429) or response.status>=500):
            return {'status':'blocked','reason':f'http_{response.status}','items':[]}
        await page.wait_for_timeout(3000)
        text=await page.locator('body').inner_text()
        if re.search(r'robot or human|activate and hold|verify (?:that )?you are human|captcha|access denied',text,re.I):
            return {'status':'blocked','reason':'human_verification','items':[]}
        items=parse_hub(text,now)
        return {'status':'checked' if items else 'unknown','items':items}
    except Exception as error:
        return {'status':'error','reason':type(error).__name__,'items':[]}
    finally:await page.close()
