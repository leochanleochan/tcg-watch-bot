import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import costco_discovery
import monitor


class DiscoveryTests(unittest.TestCase):
    def test_current_and_legacy_links_are_discovered_and_queries_removed(self):
        products=costco_discovery.candidates([
            {'name':'Pokemon TCG Trainer Box','url':'https://www.costco.com/p/-/pokemon-box/4201053980?tracking=1'},
            {'name':'Pokemon TCG Trainer Box','url':'https://www.costco.com/p/-/4201053980'},
            {'name':'Pokémon Mini Tins','url':'https://www.costco.com/pokemon.product.1234567.html'},
        ],set())
        self.assertEqual([p['id'] for p in products],['4201053980','1234567'])
        self.assertNotIn('?',products[0]['url'])

    def test_offsite_non_cards_and_known_links_are_rejected(self):
        links=[
            {'name':'Pokemon TCG box','url':'https://www.costco.com.evil.test/p/-/123'},
            {'name':'Pokemon TCG box','url':'https://www.costco.com@evil.test/p/-/123'},
            {'name':'Pokemon pillow','url':'https://www.costco.com/p/-/123'},
            {'name':'Other trading cards','url':'https://www.costco.com/p/-/123'},
            {'name':'Pokemon TCG box','url':'https://www.costco.com/p/-/456'},
        ]
        self.assertEqual(costco_discovery.candidates(links,{'456'}),[])

    def test_next_page_must_stay_in_same_search_and_drop_session_links(self):
        source=costco_discovery.SEARCH_URL
        good='https://www.costco.com/s?keyword=pokemon&page=2'
        links=[{'url':good,'name':'Next page'},
               {'url':'https://evil.test/s?keyword=pokemon&page=2','name':'Next'},
               {'url':'https://www.costco.com/s?keyword=other&page=2','name':'Next'},
               {'url':good+'&enqueuetoken=secret','name':'Next'},
               {'url':good,'name':'Not pagination'}]
        self.assertEqual(costco_discovery.next_pages(links,source),[good])

    def test_discovery_does_not_drop_links_after_twenty_products(self):
        links=[{'name':'Pokemon TCG box','url':f'https://www.costco.com/p/-/{1000+i}'} for i in range(30)]
        self.assertEqual(len(costco_discovery.candidates(links,set())),30)


class CoverageTests(unittest.IsolatedAsyncioTestCase):
    def make_monitor(self):
        subject=monitor.Monitor.__new__(monitor.Monitor)
        subject.config={}
        subject.catalog=[{'id':'123','retailer':'Costco'}]
        subject.state={'products':{'Costco:123':{'state':'blocked'}}}
        subject.once=False
        subject.checkpoint=Mock()
        return subject

    async def test_outage_waits_fifteen_minutes_and_channels_deduplicate(self):
        subject=self.make_monitor()
        client=Mock()
        with patch.object(monitor.notifications,'activated',return_value=True),patch.object(monitor.notifications,'clients',return_value={'discord':client}):
            with patch.object(monitor.time,'time',return_value=1000):
                await subject.report_costco_coverage()
                client.deliver.assert_not_called()
            with patch.object(monitor.time,'time',return_value=1901):
                await subject.report_costco_coverage()
                await subject.report_costco_coverage()
                self.assertEqual(client.deliver.call_count,1)
                self.assertIn('may be missed',client.deliver.call_args.args[0])

    async def test_recovery_sends_once_and_a_later_outage_rearms(self):
        subject=self.make_monitor()
        subject.state['costcoCoverage']={'unavailableSince':0,'outage':{'deliveries':{'discord':{'accepted':True}}}}
        subject.state['products']['Costco:123']={'state':'unknown'}
        client=Mock()
        with patch.object(monitor.notifications,'activated',return_value=True),patch.object(monitor.notifications,'clients',return_value={'discord':client}):
            await subject.report_costco_coverage()
            await subject.report_costco_coverage()
            self.assertEqual(client.deliver.call_count,1)
            self.assertNotIn('outage',subject.state['costcoCoverage'])
            subject.state['products']['Costco:123']={'state':'deferred'}
            with patch.object(monitor.time,'time',return_value=1000):await subject.report_costco_coverage()
            with patch.object(monitor.time,'time',return_value=1901):await subject.report_costco_coverage()
            self.assertEqual(client.deliver.call_count,2)

    async def test_once_mode_never_sends_outage_alert(self):
        subject=self.make_monitor();subject.once=True
        subject.state['costcoCoverage']={'unavailableSince':0}
        with patch.object(monitor.notifications,'deliver_pending',new_callable=AsyncMock) as send:
            await subject.report_costco_coverage()
            send.assert_not_awaited()

    async def test_retained_waiting_room_still_checked_during_product_host_backoff(self):
        subject=self.make_monitor()
        page=Mock();page.url='https://wr.costco.com/?e=live-event'
        page.evaluate=AsyncMock(return_value={'title':'Waiting Room','text':'','h1':''})
        page.close=AsyncMock()
        subject.retained={'Costco:123':page}
        subject.state['backoff']={'www.costco.com':float('inf')}
        result=await subject.inspect(None,{'id':'123','retailer':'Costco','url':'https://www.costco.com/p/-/123'})
        self.assertEqual(result,{'state':'open','event':'live-event'})
        page.close.assert_not_awaited()

    async def test_discovery_obeys_retailer_backoff_without_opening_a_page(self):
        subject=self.make_monitor()
        subject.state['backoff']={'www.costco.com':float('inf')}
        context=Mock();context.new_page=AsyncMock()
        await subject.discover_costco(context)
        context.new_page.assert_not_awaited()

    async def test_discovered_product_is_saved_without_claiming_a_queue(self):
        subject=self.make_monitor();subject.config={'products':subject.catalog}
        subject.state['backoff']={}
        page=Mock()
        page.goto=AsyncMock(return_value=Mock(status=200))
        page.wait_for_timeout=AsyncMock();page.close=AsyncMock()
        body=Mock();body.inner_text=AsyncMock(return_value='Pokemon trading cards')
        links=Mock();links.evaluate_all=AsyncMock(return_value=[
            {'name':'Pokemon Trainer Box','url':'https://www.costco.com/p/-/new-box/4201053980'}])
        page.locator=Mock(side_effect=lambda selector:body if selector=='body' else links)
        context=Mock();context.new_page=AsyncMock(return_value=page)
        suggested={'name':'Pokémon TCG Day & Night Collection','url':'https://costco.com/p/-/4201063569'}
        with patch.object(monitor,'write_json') as save, patch.object(
                costco_discovery,'suggestion_links',new_callable=AsyncMock,return_value=[suggested]) as suggestions:
            await subject.discover_costco(context)
            self.assertEqual([p['id'] for p in subject.catalog[-2:]],['4201053980','4201063569'])
            suggestions.assert_awaited_once()
            save.assert_called_once()
        self.assertNotIn('Costco:4201053980',subject.state['products'])
        self.assertEqual(subject.state['costcoDiscovery']['state'],'checked')
        self.assertEqual(page.close.await_count,len(costco_discovery.SEARCH_URLS))

    async def test_search_runs_in_next_five_minute_window(self):
        subject=self.make_monitor();subject.config={'products':subject.catalog}
        subject.state['backoff']={}
        page=Mock();page.goto=AsyncMock(return_value=Mock(status=200))
        page.wait_for_timeout=AsyncMock();page.close=AsyncMock()
        body=Mock();body.inner_text=AsyncMock(return_value='Search Results')
        links=Mock();links.evaluate_all=AsyncMock(return_value=[])
        page.locator=Mock(side_effect=lambda selector:body if selector=='body' else links)
        context=Mock();context.new_page=AsyncMock(return_value=page)
        with patch.object(monitor.time,'time',return_value=1000),patch.object(
                costco_discovery,'suggestion_links',new_callable=AsyncMock,return_value=[]):
            await subject.discover_costco(context)
        self.assertEqual(subject.state['costcoDiscovery']['nextCheckAt'],1200)
        self.assertEqual(subject.state['costcoDiscovery']['state'],'unverified')
        first_count=context.new_page.await_count
        with patch.object(monitor.time,'time',return_value=1100):await subject.discover_costco(context)
        self.assertEqual(context.new_page.await_count,first_count)
        with patch.object(monitor.time,'time',return_value=1300),patch.object(
                costco_discovery,'suggestion_links',new_callable=AsyncMock,return_value=[]):
            await subject.discover_costco(context)
        self.assertEqual(context.new_page.await_count,first_count*2)

    async def test_new_products_are_checked_same_cycle_before_other_discovery(self):
        subject=self.make_monitor();events=[]
        async def process(context,product):events.append(product['id'])
        async def search(context):
            events.append('search')
            return [{'id':'new-product'}]
        async def coverage():events.append('coverage')
        async def walmart(context):events.append('walmart')
        async def target(context):
            events.append('target')
            return []
        subject.process=process;subject.discover_costco=search;subject.report_costco_coverage=coverage
        subject.check_walmart=walmart;subject.discover=target
        await subject.check_cycle(None)
        self.assertEqual(events,['123','search','new-product','coverage','target','walmart'])

    async def test_focused_costco_checks_are_sequential_and_spaced(self):
        subject=self.make_monitor()
        subject.config={'costcoItemDelaySeconds':10,'costcoDiscoveryEnabled':False}
        subject.state['backoff']={}
        subject.catalog.extend([{'id':'456','retailer':'Costco'},{'id':'789','retailer':'Costco'}])
        calls=[]
        async def process(context,product):
            calls.append(product['id'])
        async def pause(seconds):
            calls.append(seconds)
        subject.process=process
        subject.check_costco_reports=AsyncMock(return_value={'456'})
        subject.discover_costco=AsyncMock()
        subject.report_costco_coverage=AsyncMock()
        subject.discover=AsyncMock(return_value=[])
        subject.check_walmart=AsyncMock()
        with patch.object(monitor.asyncio,'sleep',side_effect=pause):
            await subject.check_cycle(None)
        self.assertEqual(calls,['456',10,'123',10,'789'])
        subject.discover_costco.assert_not_called()

    async def test_focused_restockd_report_prioritizes_without_sending(self):
        subject=self.make_monitor()
        subject.config={'costcoDiscoveryEnabled':False}
        subject.catalog[0].update(url='https://www.costco.com/p/-/123',itemNumber='456')
        reports=[{'id':'456'},{'id':'789'}]
        with patch.object(monitor.costco_reports,'check',new_callable=AsyncMock,return_value=(reports,{})),patch.object(
                monitor.notifications,'deliver_pending',new_callable=AsyncMock) as send:
            self.assertEqual(await subject.check_costco_reports(),{'123'})
        send.assert_not_awaited()

    async def test_report_triggered_mode_only_visits_reported_costco_products(self):
        subject=self.make_monitor()
        subject.config={'costcoReportTriggeredOnly':True,'costcoItemDelaySeconds':10}
        subject.state['backoff']={}
        subject.catalog.extend([{'id':'456','retailer':'Costco'},{'id':'789','retailer':'Target'}])
        subject.check_costco_reports=AsyncMock(side_effect=[set(),{'456'}])
        subject.process=AsyncMock()
        subject.discover_costco=AsyncMock()
        subject.report_costco_coverage=AsyncMock()
        subject.discover=AsyncMock(return_value=[])
        subject.check_walmart=AsyncMock()
        for expected in (['789'],['456','789']):
            subject.process.reset_mock()
            await subject.check_cycle(None)
            self.assertEqual([call.args[1]['id'] for call in subject.process.await_args_list],expected)
        subject.discover_costco.assert_not_called()
        subject.report_costco_coverage.assert_not_called()

    async def test_restockd_only_mode_sends_matching_report_without_direct_check(self):
        subject=self.make_monitor()
        subject.config={'costcoReportTriggeredOnly':True,'costcoVerifyReports':False}
        subject.catalog[0].update(url='https://www.costco.com/p/-/123',itemNumber='456')
        report={'id':'456','name':'Costco Pokémon','url':'https://www.costco.com/p/-/456',
                'posted':monitor.datetime.now(monitor.timezone.utc),'source':'https://restockd.app/pokemon-news'}
        subject.process=AsyncMock()
        subject.discover=AsyncMock(return_value=[])
        subject.check_walmart=AsyncMock()
        with patch.object(monitor.costco_reports,'check',new_callable=AsyncMock,return_value=([report],{})),patch.object(
                monitor.notifications,'activated',return_value=True),patch.object(
                monitor.notifications,'deliver_pending',new_callable=AsyncMock) as send:
            await subject.check_cycle(None)
        subject.process.assert_not_awaited()
        send.assert_awaited_once()
        self.assertIn('reported open',send.await_args.args[1])
        self.assertIn(report['source'],send.await_args.args[1])

    async def test_restockd_all_products_sends_new_listing_outside_saved_list(self):
        subject=self.make_monitor()
        subject.config={'costcoReportTriggeredOnly':True,'costcoVerifyReports':False,
                        'costcoAllRestockdProducts':True}
        subject.catalog[0]['url']='https://www.costco.com/p/-/123'
        report={'id':'999','name':'New Costco listing','url':'https://www.costco.com/p/-/999',
                'posted':monitor.datetime.now(monitor.timezone.utc),'status':'listing'}
        with patch.object(monitor.costco_reports,'check',new_callable=AsyncMock,return_value=([report],{})) as check,patch.object(
                monitor.notifications,'activated',return_value=True),patch.object(
                monitor.notifications,'deliver_pending',new_callable=AsyncMock) as send:
            self.assertEqual(await subject.check_costco_reports(),set())
        self.assertTrue(check.await_args.kwargs['include_product_updates'])
        send.assert_awaited_once()
        self.assertIn('availability unconfirmed',send.await_args.args[1])

    async def test_later_search_pages_resume_after_per_cycle_budget(self):
        subject=self.make_monitor();subject.config={'products':subject.catalog}
        subject.state['backoff']={}
        page=Mock();page.goto=AsyncMock(return_value=Mock(status=200))
        page.wait_for_timeout=AsyncMock();page.close=AsyncMock()
        body=Mock();body.inner_text=AsyncMock(return_value='Search Results')
        next_url=costco_discovery.SEARCH_URL+'&page=2'
        links=Mock();links.evaluate_all=AsyncMock(return_value=[{'url':next_url,'name':'Next page'}])
        page.locator=Mock(side_effect=lambda selector:body if selector=='body' else links)
        context=Mock();context.new_page=AsyncMock(return_value=page)
        with patch.object(costco_discovery,'SEARCH_URLS',[costco_discovery.SEARCH_URL]),patch.object(costco_discovery,'MAX_PAGES',1):
            with patch.object(monitor.time,'time',return_value=1000):await subject.discover_costco(context)
            self.assertEqual(subject.state['costcoDiscovery']['pendingPages'],[next_url])
            self.assertEqual(subject.state['costcoDiscovery']['state'],'partial')
            with patch.object(monitor.time,'time',return_value=1300):await subject.discover_costco(context)
        self.assertEqual(page.goto.await_args_list[1].args[0],next_url)

    async def test_discovery_429_sets_backoff_and_does_not_read_links(self):
        subject=self.make_monitor();subject.state['backoff']={}
        page=Mock();page.goto=AsyncMock(return_value=Mock(status=429));page.close=AsyncMock()
        context=Mock();context.new_page=AsyncMock(return_value=page)
        with patch.object(monitor.time,'time',return_value=1000):await subject.discover_costco(context)
        self.assertEqual(subject.state['backoff']['www.costco.com'],1900)
        self.assertEqual(subject.state['costcoDiscovery']['state'],'blocked')
        page.locator.assert_not_called()
        page.close.assert_awaited_once()


if __name__=='__main__':unittest.main()
