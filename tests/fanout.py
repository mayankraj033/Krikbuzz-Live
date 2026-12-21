"""Measure sequenced deliveries using 50 independent WebSocket clients."""
import argparse
import asyncio
import json
import statistics
import time

from aiohttp import ClientSession, TCPConnector


async def receive_ball(socket):
    async with asyncio.timeout(8):
        while True:
            event = await socket.receive_json()
            if event.get("type") == "ball":
                return event, time.time_ns() // 1_000_000


async def run(url, count, deliveries):
    url = url.rstrip('/')
    async with ClientSession(connector=TCPConnector(limit=0)) as http:
        async with http.get(url+'/api/matches') as response:
            response.raise_for_status()
            cursor = (await response.json())['matches'][0]['seq']
        endpoint = url.replace('http', 'ws', 1) + '/ws?matchId=demo&since='
        sockets = await asyncio.gather(*(http.ws_connect(endpoint+str(cursor)) for _ in range(count)))
        try:
            latencies = []
            cadence = []
            last = None
            # Exclude any messages emitted during the connection ramp.
            async with http.get(url+'/api/matches') as response:
                ready = (await response.json())['matches'][0]['seq']
            for expected in range(cursor+1, ready+deliveries+1):
                results = await asyncio.gather(*(receive_ball(ws) for ws in sockets))
                sample = results[0][0]
                if any(b['seq'] != expected or b['timestamp'] != sample['timestamp'] for b,_ in results):
                    raise RuntimeError(f'Missing, reordered or inconsistent event at {expected}')
                if expected <= ready:
                    continue
                if last is not None:
                    cadence.append(sample['timestamp']-last)
                last = sample['timestamp']
                latencies.extend(t-last for b,t in results)
            passed = min(latencies)>=0 and max(latencies)<1000 and max(cadence, default=0)<=3000
            print(json.dumps(dict(clients=count,live_balls=deliveries,received=len(latencies),
                first_seq=ready+1,last_seq=ready+deliveries,p50_ms=statistics.median(latencies),
                p95_ms=sorted(latencies)[int(.95*(len(latencies)-1))],max_ms=max(latencies),
                max_interval_ms=max(cadence, default=0),passed=passed),indent=2))
            if not passed:
                raise RuntimeError('Check clock synchronization, cadence or delivery latency')
        finally:
            await asyncio.gather(*(ws.close() for ws in sockets))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',default='http://127.0.0.1:8080')
    parser.add_argument('--clients',type=int,default=50)
    parser.add_argument('--balls',type=int,default=8)
    args=parser.parse_args()
    asyncio.run(run(args.url,args.clients,args.balls))
