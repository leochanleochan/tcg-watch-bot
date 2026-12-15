from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from costco_reports import parse_reports

NOW = datetime(2026, 12, 15, 18, tzinfo=timezone.utc)
POST = ('<div><time datetime="2026-12-15T17:45:00Z">Dec 15</time>'
        '<p>Costco Pokémon Elite Trainer Box</p>'
        '<p>Enter Queue: <a href="https://www.costco.com/p/-/2007497?tracking=1">Costco</a></p>'
        '<p>Queue started</p></div>')
PAGE = '<h1>Pokemon Restock Alerts and Stock Tracker</h1>'


class CostcoReportTests(unittest.TestCase):
    def test_product_updates_distinguish_listings_restock_and_sellouts(self):
        for note,status in [('Listing posted','listing'),('Back in stock','restock'),('SOLD OUT','closed')]:
            post=POST.replace('Enter Queue:', 'Details:').replace('Queue started',note)
            with self.subTest(status=status):
                self.assertEqual(parse_reports(PAGE+post,NOW,include_product_updates=True)['2007497']['status'],status)

    def test_news_article_has_timestamp_in_header(self):
        post = (POST.replace('<div><time', '<article><header><time')
                .replace('</time>', '</time></header>').replace('</div>', '</article>'))
        items = parse_reports('<h1>Pokemon Restock News</h1>' + post, NOW)
        self.assertTrue(items['2007497']['active'])

    def test_restockd_fractional_timestamp_and_legacy_product_path(self):
        post = (POST.replace('17:45:00Z', '17:45:00.18+00:00')
                .replace('/p/-/2007497?tracking=1', '/.product.4201063569.html'))
        self.assertTrue(parse_reports(PAGE + post, NOW)['4201063569']['active'])

    def test_fresh_queue_links_directly_to_costco(self):
        item = parse_reports(PAGE + POST, NOW)['2007497']
        self.assertTrue(item['active'])
        self.assertEqual(item['url'], 'https://www.costco.com/p/-/2007497')

    def test_later_sold_out_update_supersedes_earlier_open_report(self):
        closed = POST.replace('17:45', '17:55').replace('Queue started', 'SOLD OUT')
        self.assertFalse(parse_reports(PAGE + POST + closed, NOW)['2007497']['active'])

    def test_old_reports_and_foreign_stores_are_ignored(self):
        self.assertEqual(parse_reports(PAGE + POST.replace('17:45', '15:45'), NOW), {})
        self.assertEqual(parse_reports(PAGE + POST.replace('costco.com/', 'costco.ca/'), NOW), {})
