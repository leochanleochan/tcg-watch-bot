import sys
import unittest
from pathlib import Path
from unittest.mock import Mock,AsyncMock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import monitor


class TargetDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def subject(self):
        subject=monitor.Monitor.__new__(monitor.Monitor)
        subject.catalog=[];subject.state={'products':{},'backoff':{}}
        subject.config={'products':subject.catalog,'discoveryUrls':[
            'https://www.target.com/s?searchTerm=pokemon+trading+cards',
            'https://www.target.com/s?searchTerm=one+piece+trading+cards']}
        subject.checkpoint=Mock()
        return subject

    def page(self,links,status=200):
        page=Mock();page.goto=AsyncMock(return_value=Mock(status=status))
        page.wait_for_timeout=AsyncMock();page.close=AsyncMock()
        body=Mock();body.inner_text=AsyncMock(return_value='Search Results')
        items=Mock();items.evaluate_all=AsyncMock(return_value=links)
        page.locator=Mock(side_effect=lambda selector:body if selector=='body' else items)
        return page

    async def test_both_games_discovered_and_returned_for_immediate_product_checks(self):
        subject=self.subject()
        pages=[self.page([{'url':'https://www.target.com/p/-/A-100','name':'Pokemon TCG Booster Bundle'}]),
               self.page([{'url':'https://www.target.com/p/-/A-200','name':'One Piece Card Game Illustration Box'}])]
        context=Mock();context.new_page=AsyncMock(side_effect=pages)
        with patch.object(monitor.time,'time',return_value=1000),patch.object(monitor,'write_json'):
            added=await subject.discover(context)
        self.assertEqual([p['id'] for p in added],['100','200'])
        self.assertEqual(subject.state['targetDiscovery']['intervalSeconds'],900)
        self.assertEqual(subject.state['targetDiscovery']['state'],'checked')
        self.assertEqual(len(subject.state['targetDiscovery']['searches']),2)
        self.assertEqual(subject.state['products'],{})

    async def test_skips_repeating_search_until_next_fifteen_minute_window(self):
        subject=self.subject()
        page=self.page([]);context=Mock();context.new_page=AsyncMock(return_value=page)
        with patch.object(monitor.time,'time',return_value=1000):await subject.discover(context)
        self.assertEqual(context.new_page.await_count,2)
        with patch.object(monitor.time,'time',return_value=1500):await subject.discover(context)
        self.assertEqual(context.new_page.await_count,2)
        with patch.object(monitor.time,'time',return_value=1900):await subject.discover(context)
        self.assertEqual(context.new_page.await_count,4)
        self.assertEqual(subject.state['targetDiscovery']['state'],'limited')

    async def test_rate_limit_stops_searches_and_remains_visible_in_health(self):
        subject=self.subject();page=self.page([],429)
        context=Mock();context.new_page=AsyncMock(return_value=page)
        with patch.object(monitor.time,'time',return_value=1000):
            self.assertEqual(await subject.discover(context),[])
        self.assertEqual(subject.state['backoff']['www.target.com'],1900)
        context.new_page.assert_awaited_once()
        self.assertEqual(subject.state['targetDiscovery']['state'],'limited')

    async def test_existing_backoff_opens_no_search_pages(self):
        subject=self.subject();subject.state['backoff']['www.target.com']=float('inf')
        context=Mock();context.new_page=AsyncMock()
        self.assertEqual(await subject.discover(context),[])
        context.new_page.assert_not_awaited()

    async def test_wrong_hosts_and_unrelated_products_cannot_become_candidates(self):
        subject=self.subject()
        links=[{'url':'https://www.target.com.evil.test/p/-/A-100','name':'One Piece TCG'},
               {'url':'https://www.target.com/p/-/A-200','name':'Pokemon plush toy'}]
        page=self.page(links);context=Mock();context.new_page=AsyncMock(return_value=page)
        self.assertEqual(await subject.discover(context),[])


if __name__=='__main__':unittest.main()
