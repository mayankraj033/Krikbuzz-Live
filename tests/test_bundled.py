import os
import unittest
from unittest.mock import patch
from cricket import deliver, initial
from intelligence import Intelligence, REFUSAL, line


@unittest.skipUnless(os.getenv('TEST_FLAN_DIR'), 'Set TEST_FLAN_DIR to verified FLAN-T5 files')
class BundledTest(unittest.IsolatedAsyncioTestCase):
    async def test_cpu_model(self):
        with patch.dict(os.environ, FLAN_MODEL_DIR=os.environ['TEST_FLAN_DIR'],
                        LLM_TRANSPORT='', LLM_API_KEY=''):
            ai = Intelligence(None)
        s = initial()
        b = deliver(s, 1, 6)
        commentary = await ai.commentary(b)
        self.assertIn(commentary, [line(b, i) for i in range(3)])
        self.assertEqual(ai.status(), 'ready')
        answer, source = await ai.answer("Who is the top scorer?", s, [dict(b,commentary=commentary)])
        self.assertEqual(source, "model")
        self.assertIn("Rohit Sharma with 6 runs", answer)
        self.assertEqual(await ai.answer('Weather tomorrow?', s, []), (REFUSAL,'guard'))
        self.assertTrue(await ai.allow("Great over!"))
        self.assertFalse(await ai.allow("You are disgusting"))
        self.assertEqual(len((await ai.summary(s, [dict(b,commentary=commentary)]))['highlights']),3)
