"""Read Premium Bandai USA's public Card Games inventory."""
import re
from urllib.parse import urlparse

URL = 'https://p-bandai.com/us/category/card-games'
INTERVAL_SECONDS = 900
AVAILABLE = 'label[for="productStatuses_On"]'
CARD_LINKS = 'a.c-product__link[href^="/us/item/"]'


def available_cards(rows):
    cards = {}
    for row in rows:
        url = urlparse(row['url'])
        product = re.fullmatch(r'/us/item/([A-Za-z0-9]+)', url.path)
        if url.scheme != 'https' or url.netloc != 'p-bandai.com' or not product:
            continue
        lines = [line.strip() for line in row['text'].splitlines() if line.strip()]
        labels = {line.upper() for line in lines[1:]}
        if not lines or labels & {'PRE-ORDER CLOSED', 'SOLD OUT', 'CHANCE TO BUY DRAWING', 'COMING SOON'}:
            continue
        status = 'in_stock' if 'IN STOCK' in labels else 'preorder' if 'PRE-ORDER' in labels else None
        if status:
            price = next((line for line in lines[1:] if line.startswith('US$')), '')
            cards[product.group(1)] = {'name': lines[0], 'price': price,
                                       'url': 'https://p-bandai.com' + url.path, 'status': status}
    return cards


async def inspect(context):
    page = await context.new_page()
    try:
        result = await page.goto(URL, wait_until='domcontentloaded', timeout=20000)
        if not result or result.status >= 400:
            return {'state': 'unavailable', 'reason': f'http_{result.status}' if result else 'no_response', 'cards': {}}
        label = page.locator(AVAILABLE)
        label_text = await label.text_content(timeout=7000)
        count = re.search(r'Available Items\s*\(([\d,]+)\)', label_text or '')
        if not count:
            return {'state': 'unavailable', 'reason': 'availability_count_missing', 'cards': {}}
        expected = int(count.group(1).replace(',', ''))
        if expected == 0:
            return {'state': 'checked', 'cards': {}, 'expected': 0}
        checkbox = page.locator('#productStatuses_On')
        closed = page.locator('#productStatuses_End')
        if not await checkbox.is_checked():
            await label.click(timeout=3000)
        if await closed.count() and await closed.is_checked():
            await page.locator('label[for="productStatuses_End"]').click(timeout=3000)
        cards = {}
        for index in range(1, 7):
            await page.wait_for_timeout(1200)
            rows = await page.locator(CARD_LINKS).evaluate_all(
                '(links) => links.map(a => ({url: a.href, text: a.innerText}))')
            cards.update(available_cards(rows))
            if len(cards) >= expected:
                return {'state': 'checked', 'cards': cards, 'expected': expected}
            next_page = page.get_by_role('button', name=str(index + 1), exact=True)
            if not await next_page.count():
                next_page = page.get_by_role('link', name=str(index + 1), exact=True)
            if await next_page.count() != 1 or not await next_page.is_enabled():
                break
            await next_page.click(timeout=3000)
        return {'state': 'partial', 'cards': cards, 'expected': expected}
    except Exception as error:
        return {'state': 'unavailable', 'reason': type(error).__name__, 'cards': {}}
    finally:
        await page.close()
