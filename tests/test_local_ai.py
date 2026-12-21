import json
import os
import unittest
from unittest.mock import patch
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from cricket import initial, deliver
from intelligence import Intelligence


class LocalAI(unittest.IsolatedAsyncioTestCase):
    async def test_constrained_selection_no_key_forwarded(self):
        choices = iter(['0','1','0','99'])
        requests=[]
        async def choose(request):
            requests.append((dict(request.headers),await request.json()))
            return web.json_response({'message':{'content':json.dumps({'choice':next(choices)})}})
        app=web.Application()
        app.router.add_post('/api/chat',choose)
        async with TestServer(app) as server, ClientSession() as http:
            with patch.dict(os.environ,LLM_TRANSPORT='ollama',LLM_API_KEY='must-not-leak',
                            LLM_URL=str(server.make_url('/api/chat'))):
                ai=Intelligence(http)
            self.assertEqual(ai.status(),'starting')
            s=initial()
            ball=deliver(s,1,4)
            self.assertEqual(await ai.commentary(ball),'Four! A boundary for Rohit Sharma.')
            self.assertEqual(ai.status(),'ready')
            self.assertFalse(await ai.allow('A hidden violation'))
            answer,source=await ai.answer('Who is the top scorer?',s,[dict(ball,commentary='Four')])
            self.assertIn('4 runs',answer)
            self.assertEqual(source,'model')
            self.assertIsNone(await ai.commentary(ball))
            for headers,body in requests:
                self.assertNotIn('Authorization',headers)
                self.assertFalse(body['stream'])
                self.assertIn('choice',body['format']['properties'])
