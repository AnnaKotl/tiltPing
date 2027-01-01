import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import batch
import monitor
from sites import Item


class BatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.stop = self.folder / 'STOP'
        self.path = self.folder / 'db'
        self.db = monitor.Store(self.path)
        self.addCleanup(lambda: self.db.db.close())
        batch.setup(self.db)
        self.rules = [{'name':'TX16S', 'any':['TX16S']}]
        self.dialog = SimpleNamespace(id=1, entity=object())

    def alerts(self):
        return [row[0] for row in self.db.db.execute('SELECT text FROM queue')]

    async def test_cursor_resumes_after_interruption(self):
        reader = Mock()
        reader.get_messages = AsyncMock(return_value=[SimpleNamespace(id=50)])
        async def check():
            await batch.catch_up(reader, self.db, self.rules, self.dialog, 'demogroup', self.stop)
        await check()
        self.assertFalse(self.alerts())
        async def history(entity, min_id, reverse, limit):
            self.assertTrue(reverse)
            for i in range(min_id + 1, 55):
                if min_id == 50 and i == 53:
                    raise TimeoutError()
                yield SimpleNamespace(id=i, raw_text='TX16S', out=i==52, sender_id=5, media=None)
        reader.iter_messages = history
        with self.assertRaises(TimeoutError):
            await check()
        self.db.db.close()
        self.db = monitor.Store(self.path)
        await check()
        await check()
        self.assertEqual([int(x.split('/')[-1]) for x in self.alerts()], [51, 53, 54])

    async def test_failed_delivery_survives(self):
        item = Item('olx/1','TX16S',9000,'https://www.olx.ua/one')
        jobs = {('olx','test'):self.rules}
        async def check(items, send):
            return await batch.run(self.db,self.rules,set(),jobs,self.stop,
                                   scan=AsyncMock(return_value=items),send=send)
        fail = Mock(side_effect=TimeoutError)
        self.assertEqual(await check([item], fail), 0)
        fail.assert_not_called()
        new = Item('olx/2','TX16S',7000,'https://www.olx.ua/two')
        self.assertEqual(await check([item,new], fail), 1)
        self.assertEqual(len(self.alerts()), 1)
        ok = Mock()
        with patch('batch.asyncio.sleep', new=AsyncMock()):
            self.assertEqual(await check([new], ok), 0)
        ok.assert_called_once()
        self.assertEqual(self.alerts(), [])

    async def test_source_failures_persist(self):
        for _ in range(3):
            batch.status(self.db, 'demo', False, 'demo')
        batch.status(self.db, 'demo', True, 'demo')
        self.assertEqual(len(self.alerts()), 2)

    async def test_lock_and_stop(self):
        with batch.exclusive(self.folder):
            with self.assertRaises(SystemExit):
                with batch.exclusive(self.folder):
                    pass
        self.stop.touch()
        send = Mock()
        self.db.add('queued')
        await batch.flush(self.db,self.stop,send)
        send.assert_not_called()

    async def test_deployment_config(self):
        with patch.dict(os.environ, {'WATCH_JSON': (monitor.ROOT / 'watch.example.json').read_text()}):
            self.assertTrue(monitor.read_config()[2])

    async def test_batch_cli_without_credentials_or_network(self):
        env = dict(BOT_TOKEN='1:' + 'x'*25, CHAT_ID='42', READ_GROUPS='0',
                   WATCH_JSON=(monitor.ROOT / 'watch.example.json').read_text())
        with patch.object(monitor, 'STATE', self.folder), patch.dict(os.environ, env, clear=True), \
                patch('sys.argv', ['monitor.py', '--once']), patch.object(monitor,'send') as send, \
                patch.object(monitor,'scan',new=AsyncMock(return_value=[])) as scan:
            self.assertEqual(await monitor.main(),0)
            self.assertCountEqual([call.args[0] for call in scan.await_args_list], ['olx', 'olx', 'prom'])
            send.assert_not_called()
