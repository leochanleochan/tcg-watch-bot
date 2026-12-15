import asyncio
import sys
import unittest
import threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import discord_client
from notifications import deliver_pending


class DiscordTests(unittest.TestCase):
    def test_only_exact_discord_webhook_destination_is_accepted(self):
        for url in ['http://discord.com/api/webhooks/1/secret','https://discord.com.evil.test/api/webhooks/1/secret',
                    'https://localhost/api/webhooks/1/secret','https://discord.com@evil.test/api/webhooks/1/secret']:
            with self.subTest(url=url), self.assertRaises(ValueError):discord_client.validate_url(url)

    def test_mentions_are_disabled_and_discord_has_no_added_footer(self):
        p=discord_client.payload('@everyone new item')
        self.assertEqual(p['allowed_mentions'],{'parse':[]})
        self.assertEqual(p['content'],'@everyone new item')

    def test_sensitive_query_parameters_are_discarded(self):
        self.assertEqual(discord_client.validate_url('https://discord.com/api/webhooks/123/abc?wait=false'),
                         'https://discord.com/api/webhooks/123/abc')

    def test_missing_receipt_is_not_success(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self):return b'{}'
        with patch.object(discord_client,'ready',return_value=True):
            with patch.object(Path,'read_text',return_value='{"url":"https://discord.com/api/webhooks/123/abc"}'),patch.object(discord_client,'urlopen',return_value=Response()):
                with self.assertRaises(RuntimeError):discord_client.deliver('test')


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_signal_does_not_delay_discord(self):
        discord_sent=threading.Event()
        class Signal:
            def deliver(self,message):
                if not discord_sent.wait(timeout=1):raise RuntimeError('Discord waited behind Signal')
        class Discord:
            def deliver(self,message):discord_sent.set()
        event={}
        await deliver_pending(event,'event',{'signal':Signal(),'discord':Discord()})
        self.assertTrue(event['deliveries']['signal']['accepted'])
        self.assertTrue(event['deliveries']['discord']['accepted'])

    async def test_failed_channel_retries_without_duplicating_success(self):
        class Client:
            def __init__(self,fail=False):self.calls=0;self.fail=fail
            def deliver(self,message):
                self.calls+=1
                if self.fail:raise RuntimeError('offline')
        signal=Client();discord=Client(True);event={}
        await deliver_pending(event,'event',{'signal':signal,'discord':discord})
        self.assertTrue(event['deliveries']['signal']['accepted'])
        self.assertNotIn('discord',event['deliveries'])
        discord.fail=False
        await deliver_pending(event,'event',{'signal':signal,'discord':discord})
        self.assertEqual(signal.calls,1);self.assertEqual(discord.calls,2)
        self.assertFalse(event['deliveryErrors'])


if __name__=='__main__':unittest.main()
