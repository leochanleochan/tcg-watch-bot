import json
from datetime import datetime,timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
import os

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import target_reports as reports


NOW=datetime(2026,12,15,18,tzinfo=timezone.utc)


def fixture(status='Open now',closing='Closes Wed, Dec 16, 10:00 AM CST',href='https://www.target.com/p/report/-/A-94827546',entry=True):
    attribute='data-drawing-entry=""' if entry else ''
    return ('<h1>Target Pokémon drawings</h1><ul><li><h4>Black Kyurem ex &amp; Melmetal ex</h4>'
            '<div><span>'+status+'</span><span>'+closing+'</span><span>$49.99</span></div>'
            '<a href="'+href+'" '+attribute+'>Enter</a></li></ul>')


class ParsingTests(unittest.TestCase):
    def test_open_report_has_canonical_target_url_and_pacific_compatible_deadline(self):
        found=reports.parse_reports(fixture(),NOW)
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]['id'],'94827546')
        self.assertEqual(found[0]['deadline'],'2026-12-16T16:00:00+00:00')
        self.assertEqual(found[0]['url'],'https://www.target.com/p/-/A-94827546')
        self.assertIn('not been independently verified',reports.message(found[0]))

    def test_closed_past_and_ambiguous_windows_are_not_alert_candidates(self):
        for html in [fixture(status='Ended'),fixture(closing='Closed Fri, Dec 11, 10:00 AM CST'),
                     fixture(closing='Closes Mon, Dec 14, 10:00 AM CST'),fixture(closing='Closes Dec 16, 10:00 AM'),
                     fixture(entry=False)]:
            with self.subTest(html=html):self.assertEqual(reports.parse_reports(html,NOW),[])

    def test_wrong_hosts_and_redirect_links_are_not_trusted(self):
        for url in ['https://www.target.com.evil.test/p/-/A-1','https://www.target.com@evil.test/p/-/A-1',
                    'https://affiliate.test/link','http://www.target.com/p/-/A-1']:
            with self.subTest(url=url):self.assertEqual(reports.parse_reports(fixture(href=url),NOW),[])

    def test_json_script_cannot_masquerade_as_a_live_card(self):
        html='<h1>Target Pokémon drawings</h1><script type="application/json">'+fixture()+'</script>'
        self.assertEqual(reports.parse_reports(html,NOW),[])

    def test_challenge_page_is_unavailable_rather_than_empty_success(self):
        with self.assertRaises(ValueError):reports.parse_reports('<h1>Verify you are human</h1>',NOW)

    def test_new_year_window_uses_next_year(self):
        now=datetime(2026,12,31,18,tzinfo=timezone.utc)
        end=reports.closing_time('Closes Fri, Jan 1, 10:00 AM CT',now)
        self.assertEqual(end.year,2027)

    def test_old_year_december_report_is_not_rearmed_in_january(self):
        now=datetime(2027,1,2,18,tzinfo=timezone.utc)
        self.assertIsNone(reports.closing_time('Closes Wed, Dec 16, 10:00 AM CST',now))

    def test_supporting_source_only_counts_open_target_cards(self):
        html='<article class="wcard st-open"><span>Pokémon</span><h3>Target</h3><a href="https://www.target.com/p/-/A-94827546">Enter</a></article>'
        self.assertEqual(reports.supporting_products(html),{'94827546'})
        self.assertEqual(reports.supporting_products(html.replace('st-open','st-closed')),set())

    def test_one_piece_requires_target_open_drawing_and_unexpired_deadline(self):
        html=('<h1>Buying Windows</h1><article class="wcard st-open g-onepiece"><span>One Piece</span>'
              '<h3>Target</h3><p class="wcard-what">One Piece Illustration Box IB-10</p>'
              '<p>Entries are open now. Closes Wed, Dec 16, 10:00 AM CT</p>'
              '<a href="https://www.target.com/p/-/A-1012438501">Enter drawing</a></article>')
        found=reports.parse_one_piece_reports(html,NOW)
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]['game'],'One Piece TCG')
        self.assertIn('ONE PIECE TCG',reports.message(found[0]))
        for change in [html.replace('st-open','st-closed'),html.replace('<h3>Target</h3>','<h3>Walmart</h3>'),
                       html.replace('Dec 16','Dec 14'),html.replace('10:00 AM CT','10:00 AM')]:
            self.assertEqual(reports.parse_one_piece_reports(change,NOW),[])

    def test_one_piece_source_can_report_none_without_reusing_other_games(self):
        html='<h1>Buying Windows</h1><p>Nothing open for One Piece right now.</p>'
        self.assertEqual(reports.parse_one_piece_reports(html,NOW),[])


class SendingTests(unittest.IsolatedAsyncioTestCase):
    async def test_saved_manual_receipts_prevent_repeat_and_failed_channel_retries(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get('TCG_TEST_TEMP_DIR') or Path(__file__).parent) as temp:
            root=Path(temp);private=root/'.private';private.mkdir()
            end='2026-12-16T16:00:00+00:00'
            # Use a report deadline relative to the test clock, not the host date.
            item=reports.parse_reports(fixture(),NOW)[0]
            key='Target:94827546:'+end
            path=private/'target-drawing-reports.json'
            path.write_text(json.dumps({'events':{key:{'deliveries':{'signal':{'accepted':True}}}}}))
            discord=Mock();discord.deliver.side_effect=[RuntimeError('offline'),None]
            signal=Mock()
            with patch.object(reports,'datetime',wraps=datetime) as clock,\
                 patch.object(reports,'ROOT',root),patch.object(reports,'PRIVATE',private),\
                 patch.object(reports,'fetch',return_value='fixture'),patch.object(reports,'parse_reports',return_value=[item]),\
                 patch.object(reports,'supporting_products',return_value=set()),\
                 patch.object(reports.notifications,'activated',return_value=True),\
                 patch.object(reports.notifications,'clients',return_value={'signal':signal,'discord':discord}):
                clock.now.return_value=NOW
                await reports.check();await reports.check();await reports.check()
            signal.deliver.assert_not_called()
            self.assertEqual(discord.deliver.call_count,2)
            self.assertTrue(json.loads(path.read_text())['events'][key]['deliveries']['discord']['accepted'])

    async def test_check_only_never_sends(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get('TCG_TEST_TEMP_DIR') or Path(__file__).parent) as temp:
            root=Path(temp);private=root/'.private';private.mkdir()
            item=reports.parse_reports(fixture(),NOW)[0]
            with patch.object(reports,'ROOT',root),patch.object(reports,'PRIVATE',private),\
                 patch.object(reports,'fetch',return_value='fixture'),patch.object(reports,'parse_reports',return_value=[item]),\
                 patch.object(reports,'supporting_products',return_value=set()),\
                 patch.object(reports.notifications,'activated',return_value=True),\
                 patch.object(reports.notifications,'deliver_pending') as send:
                await reports.check(send=False)
                send.assert_not_called()


if __name__=='__main__':unittest.main()
