"""Independent delivery receipts let either channel retry without duplicating the other."""
import asyncio
from datetime import datetime,timezone
import discord_client
import signal_client
import json


def clients():
    return {name:module for name,module in [('signal',signal_client),('discord',discord_client)] if module.ready()}


def activated():
    try:
        return json.loads((signal_client.PRIVATE/'activation.json').read_text()).get('enabled') is True
    except (OSError,ValueError):return False


async def deliver_pending(event,message,destinations=None):
    receipts=event.setdefault('deliveries',{})
    errors=event.setdefault('deliveryErrors',{})
    destinations=clients() if destinations is None else destinations
    async def send(name,client):
        if receipts.get(name,{}).get('accepted'):return
        try:
            await asyncio.to_thread(client.deliver,message)
            receipts[name]={'accepted':True,'acceptedAt':datetime.now(timezone.utc).isoformat()}
            errors.pop(name,None)
        except Exception as error:
            errors[name]=type(error).__name__
    await asyncio.gather(*(send(name,client) for name,client in destinations.items()))
