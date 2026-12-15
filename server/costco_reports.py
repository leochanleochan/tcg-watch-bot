"""Read public Restockd reports for recent Costco U.S. Pokémon queues."""
import asyncio
from datetime import datetime, timedelta
import re
from urllib.parse import urlparse

from target_reports import Document, fetch

FEED = 'https://restockd.app/brands/pokemon'
NEWS = 'https://restockd.app/pokemon-news'
SOURCES = (FEED, FEED + '?page=4', NEWS)
INTERVAL_SECONDS = 300
MAX_AGE = timedelta(minutes=90)
CLOSED = r'\bsold\s*out\b|\b(?:OOS|out of stock|event (?:has )?ended|queue (?:is )?closed)\b'
LIVE = (r'\b(?:enter|join) (?:the )?(?:queue|waiting room)\b|'
        r'\b(?:queue|waiting room) (?:is )?(?:up|live|open|started|opened)\b')


def parse_reports(html, now, *, include_product_updates=False):
    root = Document(html).root
    if not any(n.tag == 'h1' and re.search(r'pok[eé]mon restock (?:alerts|news)', n.text(), re.I)
               for n in root.walk()):
        raise ValueError('Unrecognized Restockd feed')
    posts = {}
    for card in root.walk():
        children = [n for n in card.children if hasattr(n, 'tag')]
        timestamp = next((n.attrs.get('datetime') for n in children if n.tag == 'time'), None)
        if not timestamp and card.tag == 'article':
            header = next((n for n in children if n.tag == 'header'), None)
            if header:
                timestamp = next((n.attrs.get('datetime') for n in header.walk() if n.tag == 'time'), None)
        heading = next((n.text().strip() for n in children if n.tag == 'p'), '')
        if not timestamp or not heading:
            continue
        try:
            # Python 3.10 accepts three or six fractional digits. Restockd may use two.
            normalized = re.sub(r'\.(\d+)(?=Z$|[+-]\d{2}:\d{2}$)',
                                lambda match: '.' + match.group(1)[:6].ljust(6, '0'), timestamp)
            posted = datetime.fromisoformat(normalized.replace('Z', '+00:00'))
        except ValueError:
            continue
        if posted.tzinfo is None or not timedelta(0) <= now-posted <= MAX_AGE:
            continue
        body = ' '.join(card.text().split())
        if not include_product_updates and (
                not re.search(r'\bCostco\b', heading, re.I) or
                re.search(r'\b(?:in-store|warehouse only|expected|rumou?r|might|possibly)\b', heading, re.I)):
            continue
        closed = bool(re.search(CLOSED, body, re.I))
        tentative = re.search(r'\b(?:in-store|warehouse only|expected|rumou?r|might|possibly|coming soon)\b', heading, re.I)
        active = bool(re.search(LIVE, body, re.I)) and not closed and not tentative
        if closed:
            status = 'closed'
        elif active:
            status = 'queue'
        elif not tentative and re.search(r'\b(?:in stock|restocked|back in stock)\b', body, re.I):
            status = 'restock'
        else:
            status = 'listing'
        for node in card.walk():
            if node.tag != 'a':
                continue
            url = urlparse(node.attrs.get('href') or '')
            item = re.fullmatch(r'/p/(?:[^?#]*/)?(\d+)/?|/[^/]*\.product\.(\d+)\.html', url.path)
            if url.scheme != 'https' or url.netloc not in ('www.costco.com', 'costco.com') or not item:
                continue
            item_id = next(i for i in item.groups() if i)
            candidate = {'id': item_id, 'name': ' '.join(heading.split())[:220], 'posted': posted,
                         'url': 'https://www.costco.com' + url.path, 'active': active, 'status': status}
            previous = posts.get(item_id)
            if previous is None or posted > previous['posted'] or (posted == previous['posted'] and not active):
                posts[item_id] = candidate
    return posts


async def check(now, *, include_product_updates=False):
    async def read(source):
        try:
            reports = parse_reports(await asyncio.to_thread(fetch, source), now,
                                    include_product_updates=include_product_updates)
            for report in reports.values():
                report['source'] = source
            return reports, 'checked'
        except Exception as error:
            return {}, type(error).__name__

    results = await asyncio.gather(*(read(source) for source in SOURCES))
    posts = {}
    for candidates, _ in results:
        for item_id, report in candidates.items():
            old = posts.get(item_id)
            if old is None or report['posted'] > old['posted'] or (
                    report['posted'] == old['posted'] and not report['active']):
                posts[item_id] = report
    return [r for r in posts.values() if include_product_updates or r['active']], {
        source: result[1] for source, result in zip(SOURCES, results)}
