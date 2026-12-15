"""Public drawing reports used when the Walmart hub cannot be read."""
import asyncio
import re
from urllib.parse import urlparse

from target_reports import Document, closing_time, fetch
from walmart_draws import HUB

RINCON = 'https://rincontcg.app/drops/walmart'
SOURCES = {
    RINCON: 'Pokémon',
    'https://printedprice.com/windows?game=pokemon': 'Pokémon',
    'https://printedprice.com/windows?game=onepiece': 'One Piece',
}
INTERVAL_SECONDS = 600


def parse_reports(html, source, now):
    root = Document(html).root
    headings = {node.text().strip() for node in root.walk() if node.tag == 'h1'}
    recognized = (any('Walmart Collectibles Drawing' in h for h in headings)
                  if source == RINCON else 'Buying Windows' in headings)
    if not recognized:
        raise ValueError('Unrecognized Walmart report page')

    items = []
    for card in root.walk():
        nodes = None
        if source == RINCON and card.tag == 'li':
            nodes = list(card.walk())
            heading = next((n for n in nodes if n.tag == 'h4'), None)
            statuses = {n.text().strip().casefold() for n in nodes if n.tag == 'span'}
        elif source != RINCON and card.tag == 'article':
            nodes = list(card.walk())
            game_class = 'g-onepiece' if SOURCES[source] == 'One Piece' else 'g-pokemon'
            if game_class not in card.attrs.get('class', '').split():
                continue
            heading = next((n for n in nodes if 'wcard-what' in n.attrs.get('class', '').split()), None)
            if not any(n.tag == 'h3' and n.text().strip() == 'Walmart' for n in nodes):
                continue
            statuses = {n.text().strip().casefold() for n in nodes if 'wpill' in n.attrs.get('class', '').split()}
        if nodes is None or heading is None:
            continue
        if not any(n.tag == 'a' and urlparse(n.attrs.get('href') or '').scheme == 'https'
                   and urlparse(n.attrs.get('href') or '').netloc == 'www.walmart.com'
                   and (source == RINCON or re.search(r'draw|enter', n.text(), re.I)) for n in nodes):
            continue
        state = 'open' if 'open now' in statuses else 'upcoming' if statuses & {'upcoming', 'scheduled'} else None
        card_text = ' '.join(card.text().split())
        end = closing_time(card_text, now)
        start_text = re.sub(r'\bCloses\b', 'Ends', card_text, flags=re.I)
        start = closing_time(re.sub(r'\b(?:Opens|Starts)\b', 'Closes', start_text, flags=re.I), now)
        if not state or not end or (state == 'upcoming' and (not start or start >= end)) or (state == 'open' and start):
            continue
        name = ' '.join(heading.text().split())[:220]
        if not name:
            continue
        items.append({
            'name': name, 'url': HUB, 'source': source, 'game': SOURCES[source],
            'state': state, 'start': start.isoformat() if start else None, 'end': end.isoformat(),
        })
    return items


async def check(now):
    async def read(source):
        try:
            return parse_reports(await asyncio.to_thread(fetch, source), source, now), 'checked'
        except Exception as error:
            return [], type(error).__name__

    results = await asyncio.gather(*(read(source) for source in SOURCES))
    items = {}
    for reports, _ in results:
        for item in reports:
            key = (item['game'], item['end'], item['state'])
            items.setdefault(key, item)
    return list(items.values()), {source: result[1] for source, result in zip(SOURCES, results)}
