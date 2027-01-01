import json
import os
import plistlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telethon import functions, types

import batch
import folder_reader as reader
import mac_reader
import monitor


def peer(i):
    return types.InputPeerChannel(i, i + 123)


def group(i, **kwargs):
    kwargs.setdefault('username', 'sample' + str(i))
    return types.Channel(id=i, title='Group', photo=types.ChatPhotoEmpty(),
                         date=None, megagroup=True, **kwargs)


def folder(ids, name='Gear', number=3):
    return types.DialogFilter(number, types.TextWithEntities(name, []),
                              [], [peer(i) for i in ids], [])


def replies(f, chats):
    return [SimpleNamespace(filters=[types.DialogFilterDefault(), f]),
            SimpleNamespace(chats=chats)]


class FolderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stop = Path(tmp.name) / 'STOP'
        self.store = monitor.Store(':memory:')
        self.addCleanup(self.store.db.close)
        batch.setup(self.store)
        self.rules = [dict(name='TX16S', any=['tx16s'])]
        self.cfg = dict(title='Gear', id=3, api_id='123', api_hash='x' * 32)

    async def test_scope(self):
        f = folder([1, 2, 3, 4, 5, 6])
        f.pinned_peers = [peer(1), peer(7)]
        f.exclude_peers = [peer(2)]
        f.include_peers.extend([types.InputPeerUser(10, 100), types.InputPeerChat(9)])
        f.groups = f.bots = f.contacts = True
        chats = [group(1), group(2), group(3, left=True), group(4, fake=True),
                 group(5, username=None), group(6, scam=True), group(7), group(8)]
        client = AsyncMock(side_effect=replies(f, chats))
        folder_id, found = await reader.sources(client, 'Gear', 3)
        self.assertEqual(folder_id, 3)
        self.assertEqual(set(found), {'sample1', 'sample7'})
        first, second = [c.args[0] for c in client.await_args_list]
        self.assertIsInstance(first, functions.messages.GetDialogFiltersRequest)
        self.assertIsInstance(second, functions.channels.GetChannelsRequest)
        self.assertCountEqual([p.channel_id for p in second.id], [1, 3, 4, 5, 6, 7])
        client.iter_dialogs.assert_not_called()

    async def test_no_fallback(self):
        for filters in ([], [folder([1], 'Other')], [folder([1], number=7)],
                        [folder([1]), folder([2], number=5)]):
            client = AsyncMock(return_value=SimpleNamespace(filters=filters))
            with self.assertRaises(reader.FolderUnavailable):
                await reader.sources(client, 'Gear', 3)
            client.assert_awaited_once()
        client = AsyncMock(return_value=SimpleNamespace(filters=[folder([])]))
        with self.assertRaises(reader.FolderUnavailable):
            await reader.scan_folder(client, self.store, self.rules, self.cfg, self.stop)
        client.get_messages.assert_not_called()

    async def test_reselect_and_catch_up(self):
        client = AsyncMock(side_effect=(replies(folder([1, 2]), [group(1), group(2)])
                                       + replies(folder([2, 3]), [group(2), group(3)])))
        client.get_messages.return_value = [SimpleNamespace(id=50)]
        async def history(peer, min_id, reverse, limit):
            self.assertEqual((peer.channel_id, min_id, reverse, limit), (2, 50, True, 500))
            for i in (51, 51, 52):
                yield SimpleNamespace(id=i, raw_text='TX16S 7000 грн https://example.org',
                                      out=i == 52, sender_id=20, media=None)
        client.iter_messages = history
        for _ in range(2):
            self.assertTrue(await reader.scan_folder(client, self.store, self.rules, self.cfg, self.stop))
        self.assertEqual([c.args[0].channel_id for c in client.get_messages.await_args_list], [1, 2, 3])
        (alert,) = self.store.db.execute('SELECT text FROM queue').fetchall()
        self.assertIn('https://t.me/sample2/51', alert[0])
        self.assertNotIn('example.org', alert[0])
        report = json.loads((self.stop.parent / 'last-scan.json').read_text())
        self.assertEqual((report['ok'], report['total'], report['added']), (2, 2, 1))
        self.assertNotIn('sample', str(report))

    async def test_pause(self):
        self.stop.touch()
        client = AsyncMock(side_effect=replies(folder([1]), [group(1)]))
        self.assertFalse(await reader.scan_folder(client, self.store, self.rules, self.cfg, self.stop))
        client.get_messages.assert_not_called()

    async def test_delivery_and_identity_check(self):
        client = AsyncMock(side_effect=replies(folder([1]), [group(1)]))
        client.get_me.side_effect = [SimpleNamespace(id=80), SimpleNamespace(id=12)]
        client.get_messages.return_value = [SimpleNamespace(id=300)]
        with patch.dict(os.environ, {'CHAT_ID': '12'}), patch('monitor.client', return_value=client), \
                patch('monitor.send') as send, patch('batch.asyncio.sleep', new=AsyncMock()):
            self.assertEqual(await reader.once(self.store, self.rules, self.cfg, self.stop), 1)
            client.assert_not_awaited()
            self.store.add('test')
            self.assertEqual(await reader.once(self.store, self.rules, self.cfg, self.stop), 0)
            send.assert_called_once_with('test')
            self.assertEqual(client.disconnect.await_count, 2)

    def test_credentials_from_project_without_echo_or_prompt(self):
        root = self.stop.parent
        (root / '.env').write_text('API_ID=12345\nAPI_HASH=' + 'f' * 32 + '\n')
        with patch.object(mac_reader, 'ROOT', root), patch.dict(os.environ, {}, clear=True), \
                patch('folder_reader.hidden') as prompt:
            os.environ.update(mac_reader.login_env())
            self.assertEqual(reader.credential('API_ID', r'[1-9]\d{0,9}'), '12345')
            self.assertEqual(reader.credential('API_HASH', r'[a-f0-9]{32}'), 'f' * 32)
            with self.assertRaises(SystemExit):
                reader.credential('API_HASH', r'wrong')
            prompt.assert_not_called()

    def test_job_is_hourly_and_secret_free(self):
        job = plistlib.loads(plistlib.dumps(mac_reader.job(synced=False)))
        self.assertEqual(mac_reader.job(synced=True)['StartCalendarInterval'], [{'Minute': 18}, {'Minute': 48}])
        self.assertEqual(job['StartCalendarInterval'], {'Minute': 17})
        self.assertTrue(job['RunAtLoad'])
        self.assertNotIn('EnvironmentVariables', job)
        self.assertTrue(job['ProgramArguments'][-1].endswith('/folder_reader.py'))
