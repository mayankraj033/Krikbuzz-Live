import asyncio
import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from aiohttp.test_utils import TestServer

from server import Match
from verify_live import check


class VerifyLive(unittest.IsolatedAsyncioTestCase):
    async def test_verifier_with_fake_model(self):
        with patch.dict(os.environ,ADMIN_EMAIL='',ADMIN_PASSWORD='',REDIS_URL='',LLM_API_KEY=''):
            match=Match(':memory:',interval=0.15)
            async with TestServer(match.application()) as server:
                match.ai.key='fixture'
                async def choice(task,data,options):
                    return options[0]
                match.ai.choose=choice
                output=StringIO()
                with redirect_stdout(output):
                    await asyncio.wait_for(check(str(server.make_url('/')),attempts=2),15)
                self.assertIn('"received": 600',output.getvalue())
                self.assertIn('grounded_at_seq',output.getvalue())
