"""Run against a Krikbuzz server you own. Requires Python 3.11+ and aiohttp."""
import asyncio
import json
import sys
from urllib.parse import urlsplit

from aiohttp import ClientSession
from fanout import run, receive_ball


async def check(base, require_model=True, attempts=45):
    base = base.rstrip('/')
    parsed=urlsplit(base)
    if parsed.scheme not in ('https','http') or not parsed.netloc or parsed.path or parsed.username:
        raise ValueError('Expected a server origin without a path.')
    async with ClientSession(raise_for_status=True) as session:
        async def get(path):
            async with session.get(base+path, timeout=6, allow_redirects=False) as resp:
                return await resp.json()
        for attempt in range(attempts):
            try:
                if await get('/api/health')=={'status':'ok'}:
                    state=await get('/api/matches/demo/centre')
                    if state.get('id')=='demo' and state['seq']>=4:
                        break
            except Exception:
                pass
            await asyncio.sleep(4)
        else:
            raise RuntimeError('The match did not become reachable.')
        print('Match reachable. Checking replay and the next live delivery.',flush=True)
        high=state['seq']
        endpoint=base.replace('http','ws',1)+'/ws?matchId=demo&since='+str(high-4)
        async with session.ws_connect(endpoint) as ws:
            balls=[(await receive_ball(ws))[0] for _ in range(5)]
            if [b['seq'] for b in balls] != list(range(high-3,high+2)):
                raise RuntimeError('WebSocket replay gap')
        history=(await get('/api/matches/demo/balls?since='+str(high-4)))['balls']
        for i,b in enumerate(balls):
            if any(b[k]!=history[i][k] for k in ('seq','score','game','event')):
                raise RuntimeError('Stored history and socket disagree')
        print('HTTP and WebSocket agree across the replay boundary.',flush=True)
        await run(base,50,12)
        if not require_model:
            return
        for _ in range(attempts):
            recent=(await get('/api/matches/demo/balls?since='+str(high)))['balls']
            if any(b.get('source')=='model' for b in recent):
                break
            await asyncio.sleep(4)
        else:
            raise RuntimeError('No verified model commentary after the test began. Check the provider.')
        async with session.post(base+'/api/matches/demo/ask',json={'question':'Current score?'},
                                timeout=12,allow_redirects=False) as response:
            answer=await response.json()
        if answer.get('source')!='model':
            raise RuntimeError('Question used the fallback instead of the configured model.')
        b=(await get('/api/matches/demo/balls?since='+str(answer['seq']-1)))['balls'][0]
        score=b['score']
        expected=f"{b['team']} are {score['runs']}/{score['wickets']} after {score['overs']} overs."
        if answer['answer'] not in (expected,'This innings — '+expected):
            raise RuntimeError('The answer did not match the stored score.')
        print(json.dumps({'commentary':'model','question':'model','grounded_at_seq':answer['seq']}))


if __name__=='__main__':
    asyncio.run(check(sys.argv[1]))
