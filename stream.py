"""Optional Redis transport. The standalone service never imports redis-py."""
import asyncio
import json
import logging

from store import pack

CHANNEL='krikbuzz.demo.v1'


class Publisher:
    def __init__(self, url):
        self.url=url
        self.queue=asyncio.Queue(1024)

    def enqueue(self, event):
        if self.queue.full():
            # Drop backlogged notifications. A sequence gap forces fresh replay.
            self.queue.get_nowait()
        self.queue.put_nowait(pack(event))

    async def run(self):
        from redis.asyncio import Redis
        async with Redis.from_url(self.url,socket_timeout=1,socket_connect_timeout=1) as client:
            while True:
                message=await self.queue.get()
                try:
                    await client.publish(CHANNEL,message)
                except Exception:
                    logging.exception('Redis publish failed. The primary stays live.')


async def consume(hub, subscription):
    await subscription.subscribe(CHANNEL)
    async with asyncio.timeout(5):
        while True:
            ack=await subscription.get_message(timeout=1)
            if ack and ack['type']=='subscribe':
                break
    hub.ready=True
    try:
        while True:
            event=await subscription.get_message(ignore_subscribe_messages=True,timeout=6)
            if not event:
                raise ConnectionError('No match events. Reconnect for durable replay.')
            hub.publish(json.loads(event['data']))
    finally:
        hub.ready=False
        await hub.shutdown()


async def follow(hub, url):
    from redis.asyncio import Redis
    async with Redis.from_url(url,socket_connect_timeout=2) as client:
        while True:
            try:
                async with client.pubsub() as subscription:
                    await consume(hub,subscription)
            except Exception as exc:
                logging.warning('Reconnecting replica (%s)',type(exc).__name__)
                await asyncio.sleep(1)
