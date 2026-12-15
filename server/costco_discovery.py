"""Validate public Costco search links; discovery is not a live queue signal."""
import re
from urllib.parse import urlparse, urlunparse,parse_qs,urlencode


SEARCH_URL='https://www.costco.com/s?keyword=pokemon'
ANNIVERSARY_KEYWORD='pokemon 30th anniversary'
ANNIVERSARY_URL='https://www.costco.com/s?'+urlencode({'keyword':ANNIVERSARY_KEYWORD})
SEARCH_URLS=[SEARCH_URL,'https://www.costco.com/s?keyword=pokemon+cards',ANNIVERSARY_URL]
INTERVAL_SECONDS=300
MAX_PAGES=6

LINKS_JS=r'''anchors => anchors.map(a => ({
    url: a.href,
    name: a.innerText || a.getAttribute("aria-label") || a.querySelector("img")?.alt || "",
    next: a.rel?.split(/\s+/).includes("next")
}))'''


async def suggestion_links(page):
    from playwright.async_api import TimeoutError as BrowserTimeout

    search=page.locator('input[aria-label="Search Costco"]:visible, input[placeholder="Search Costco"]:visible').first
    try:
        await search.fill(ANNIVERSARY_KEYWORD,timeout=1500)
        await page.wait_for_timeout(1500)
        return await page.locator('a[href]:visible').evaluate_all(LINKS_JS)
    except BrowserTimeout:
        return []


def candidates(links,known):
    known=set(known)
    products=[]
    for link in links:
        parsed=urlparse(link.get('url',''))
        name=' '.join(link.get('name','').split())
        if parsed.scheme!='https' or parsed.netloc not in ('costco.com','www.costco.com'):continue
        match=re.search(r'(?:/p/(?:.*/)?|\.product\.)(\d+)(?:\.html)?/?$',parsed.path)
        if not match or not re.search(r'pok[eé]mon',name,re.I):continue
        if not re.search(r'card|tcg|booster|trainer|tin|collection',name,re.I):continue
        product_id=match.group(1)
        if product_id in known:continue
        known.add(product_id)
        products.append({'id':product_id,'name':name[:200],
                         'url':urlunparse(('https','www.costco.com',parsed.path,'','','')),
                         'retailer':'Costco','candidate':True})
    return products


def next_pages(links,source):
    """Only follow public next-page links for the same Costco keyword search."""
    origin=urlparse(source)
    keyword=parse_qs(origin.query).get('keyword')
    results=[]
    for link in links:
        if not re.search(r'\bnext\b',link.get('name',''),re.I):continue
        parsed=urlparse(link.get('url',''))
        query=parse_qs(parsed.query)
        if parsed.scheme!='https' or parsed.netloc!='www.costco.com' or parsed.path!=origin.path:continue
        if not keyword or query.get('keyword')!=keyword:continue
        # Preserve pagination parameters, never a session or queue token.
        allowed={'keyword','page','currentPage','beginIndex','pageSize','offset'}
        if set(query)-allowed:continue
        url=urlunparse(('https','www.costco.com',parsed.path,'',urlencode(query,doseq=True),''))
        if url!=source and url not in results:results.append(url)
    return results
