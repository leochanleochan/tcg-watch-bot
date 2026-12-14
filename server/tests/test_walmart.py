import sys
import unittest
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from walmart_draws import entry_window,parse_hub

NOW=datetime(2026,12,11,22,30,tzinfo=timezone.utc)


class WalmartTests(unittest.TestCase):
    def test_upcoming_pacific_window(self):
        text='Upcoming drawings\nBandai One Piece TCG: Illustration Box Vol. 10\nDrawing entry window Dec 12, 2:00pm - 3:00pm PST'
        item=parse_hub(text,NOW)[0]
        self.assertEqual(item['state'],'upcoming')
        self.assertEqual(datetime.fromisoformat(item['start']).astimezone(timezone.utc).hour,22)

    def test_current_window(self):
        text='Upcoming drawings\nPokemon Booster Bundle\nDrawing entry window Dec 11, 2:00pm - 3:00pm PST'
        self.assertEqual(parse_hub(text,NOW)[0]['state'],'open')

    def test_past_entry_window_is_closed(self):
        text='Upcoming drawings\nPokemon Booster Bundle\nDrawing entry window Dec 09, 2:00pm - 3:00pm PST'
        self.assertEqual(parse_hub(text,NOW)[0]['state'],'closed')

    def test_result_date_is_never_an_entry_window(self):
        text='Closed drawings : Trading Cards\nPokemon Mini Tin\nDrawing results by Dec 12, 3:00pm PST'
        item=parse_hub(text,NOW)[0]
        self.assertEqual(item['state'],'closed');self.assertNotIn('start',item)

    def test_archive_heading_wins_over_future_window(self):
        text='Closed drawings : Trading Cards\nPokemon Booster Bundle\nDrawing entry window Dec 12, 2:00pm - 3:00pm PST'
        self.assertEqual(parse_hub(text,NOW)[0]['state'],'closed')

    def test_unrelated_collectibles_are_excluded(self):
        text='Upcoming drawings\nNeeDoh Stack Pack\nDrawing entry window Dec 12, 2:00pm - 3:00pm PST'
        self.assertEqual(parse_hub(text,NOW),[])

    def test_missing_timezone_is_unknown(self):
        text='Upcoming drawings\nOne Piece Illustration Box\nDrawing entry window Dec 12, 2:00pm - 3:00pm'
        self.assertEqual(parse_hub(text,NOW)[0]['state'],'unknown')

    def test_other_product_window_cannot_attach_to_previous_tcg_item(self):
        text='Upcoming drawings\nPokemon Booster Bundle\nNeeDoh Stack Pack\nDrawing entry window Dec 12, 2:00pm - 3:00pm PST'
        self.assertEqual(parse_hub(text,NOW),[])

    def test_new_year_resolves_to_nearest_date(self):
        now=datetime(2026,12,31,20,tzinfo=timezone.utc)
        start,end=entry_window('Drawing entry window Jan 02, 2:00pm - 3:00pm PST',now)
        self.assertEqual(start.year,2027)

    def test_end_boundary_is_closed(self):
        now=datetime(2026,12,11,23,tzinfo=timezone.utc)
        text='Open drawings\nPokemon Booster Bundle\nDrawing entry window Dec 11, 2:00pm - 3:00pm PST'
        self.assertEqual(parse_hub(text,now)[0]['state'],'closed')


if __name__=='__main__':unittest.main()
