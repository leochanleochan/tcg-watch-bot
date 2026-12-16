"""Send one reminder per Walmart draw window before entries open."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import notifications
from walmart_draws import HUB


def due_windows(items, now):
    windows = {}
    for item in items:
        if item.get('state') != 'upcoming' or not item.get('start') or not item.get('end'):
            continue
        start = datetime.fromisoformat(item['start']).astimezone(timezone.utc)
        end = datetime.fromisoformat(item['end']).astimezone(timezone.utc)
        if start - timedelta(minutes=30) <= now < start < end:
            windows.setdefault(start.isoformat(), (start, end, item.get('source')))
    return windows


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default


async def run():
    if not notifications.activated():
        return
    private = Path(__file__).resolve().parent / '.private'
    walmart = read_json(private / 'state.json', {}).get('walmartHub', {})
    verified = read_json(private / 'walmart-reminder-windows.json', [])
    items = [*walmart.get('products', {}).values(), *verified, *walmart.get('reminderCandidates', [])]
    path = private / 'walmart-reminder-receipts.json'
    receipts = read_json(path, {})
    pacific = ZoneInfo('America/Los_Angeles')
    for key, (start, end, source) in due_windows(items, datetime.now(timezone.utc)).items():
        event = receipts.setdefault(key, {})
        start_pt, end_pt = start.astimezone(pacific), end.astimezone(pacific)
        message = (f'Walmart TCG drawing reminder\n\nEntries open {start_pt:%b %d at %I:%M %p %Z} '
                   f'and close at {end_pt:%I:%M %p %Z}.\n\n{HUB}')
        if source and source != HUB:
            message += f'\n\nSchedule source: {source}'
        await notifications.deliver_pending(event, message)
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(receipts) + '\n', encoding='utf-8')
        temporary.replace(path)


if __name__ == '__main__':
    asyncio.run(run())
