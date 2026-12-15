from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bandai_cards import available_cards


class BandaiCardTests(unittest.TestCase):
    def test_available_badges_only(self):
        def row(item, status, host='p-bandai.com'):
            return {'url': f'https://{host}/us/item/{item}',
                    'text': f'One Piece Card Game {item}\n\nUS$120.00\n\n{status}'}

        cards = available_cards([
            row('A', 'IN STOCK'), row('B', 'PRE-ORDER'), row('C', 'PRE-ORDER CLOSED'),
            row('D', 'PRE-ORDER\nCHANCE TO BUY DRAWING'), row('E', 'COMING SOON'),
            row('F', 'IN STOCK', 'other.example'),
        ])
        self.assertEqual({key: card['status'] for key, card in cards.items()},
                         {'A': 'in_stock', 'B': 'preorder'})
