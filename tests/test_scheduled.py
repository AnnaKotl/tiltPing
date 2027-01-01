import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import monitor
import scheduled
from sites import Item


class ScheduledTests(unittest.IsolatedAsyncioTestCase):
    async def test_before_and_after_pairing(self):
        baseline = Item("olx/a", "TX16S", 12000, "https://www.olx.ua/a")
        added = Item("olx/b", "TX16S", 6500, "https://www.olx.ua/b")
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(monitor, 'STATE', Path(directory) / 'state'), \
                patch.dict(os.environ, {'WATCH_JSON': (monitor.ROOT / "watch.example.json").read_text()}, clear=True), \
                patch.object(monitor, 'send') as send, \
                patch.object(monitor, 'scan', new=AsyncMock(return_value=[baseline])) as scan, \
                patch('batch.asyncio.sleep', new=AsyncMock()):
            self.assertEqual(await scheduled.main(), 0)
            self.assertTrue((monitor.STATE / 'watch.sqlite').is_file())
            scan.return_value = [baseline, added]
            self.assertEqual(await scheduled.main(), 0)
            send.assert_not_called()
            os.environ.update(BOT_TOKEN='1:' + 'x' * 26, CHAT_ID='123')
            self.assertEqual(await scheduled.main(), 0)
            self.assertEqual(await scheduled.main(), 0)
            send.assert_called_once()
            self.assertIn('6 500', send.call_args.args[0])
            self.assertIn(added.url, send.call_args.args[0])
