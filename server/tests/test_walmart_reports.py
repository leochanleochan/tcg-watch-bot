from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walmart_reports import RINCON, parse_reports

NOW = datetime(2026, 12, 15, 18, tzinfo=timezone.utc)
CARD = ('<h1>Walmart Collectibles Drawing</h1><li><h4>Pokémon Mini Tin</h4>'
        '<span>Upcoming</span><span>Opens Wed, Dec 16, 2:00 PM PST</span>'
        '<span>Closes Wed, Dec 16, 3:00 PM PST</span>'
        '<a href="https://www.walmart.com/shop/collectibles/draw">Enter</a></li>')


class WalmartReportTests(unittest.TestCase):
    def test_upcoming_window_requires_both_times(self):
        [item] = parse_reports(CARD, RINCON, NOW)
        self.assertEqual(item['state'], 'upcoming')
        self.assertEqual(item['start'], '2026-12-16T22:00:00+00:00')
        self.assertEqual(item['end'], '2026-12-16T23:00:00+00:00')
        self.assertEqual(parse_reports(CARD.replace('Opens', 'Forecast'), RINCON, NOW), [])

    def test_old_results_and_closed_cards_never_alert(self):
        for card in [CARD.replace('Upcoming', 'Ended'),
                     CARD.replace('Closes Wed, Dec 16', 'Drawing results by Dec 12'),
                     CARD.replace('Dec 16', 'Dec 12')]:
            self.assertEqual(parse_reports(card, RINCON, NOW), [])

    def test_one_piece_requires_walmart_drawing_card(self):
        source = 'https://printedprice.com/windows?game=onepiece'
        card = ('<h1>Buying Windows</h1><article class="g-onepiece st-open">'
                '<span class="wpill">Open now</span><h3>Walmart</h3>'
                '<p class="wcard-what">One Piece Illustration Box</p>'
                '<p>Closes Tue, Dec 15, 2:00 PM PST</p>'
                '<a href="https://www.walmart.com/shop/collectibles/draw">Enter drawing</a></article>')
        [item] = parse_reports(card, source, NOW)
        self.assertEqual(item['game'], 'One Piece')
        self.assertEqual(item['state'], 'open')
        self.assertEqual(parse_reports(card.replace('Enter drawing', 'Buy now'), source, NOW), [])
