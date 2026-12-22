import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import history
import mac_reader
import menu
import monitor
import searches


def event(text=None, user=101, chat=101, kind='private', data=None):
    sender = {'id': user}
    message = {'chat': {'id': chat, 'type': kind}}
    if data:
        return {'callback_query': {'id': 'cb', 'from': sender, 'message': message, 'data': data}}
    return {'message': {**message, 'from': sender, 'text': text}}


class MenuTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / 'state'
        self.state.mkdir()
        self.base = self.root / 'watch.json'
        self.cfg = json.loads((monitor.ROOT / 'watch.example.json').read_text())
        self.cfg['searches'][0].update(photo_price_groups=['testgroup'], photo_min_uah=4000)
        self.base.write_text(json.dumps(self.cfg))
        self.bot = menu.Menu(self.root, self.state, 101)
        self.initial = self.base.read_bytes()
        self.bot.home()

    def click(self, key):
        return self.bot.handle(event(data=self.bot.nonce + ':' + key))

    def say(self, text):
        return self.bot.handle(event(text))

    async def test_owner_only_and_no_forward(self):
        self.click('open0')
        for args in [dict(user=102), dict(chat=102), dict(kind='group')]:
            self.assertIsNone(self.bot.handle(event('/start', **args)))
            with patch('monitor.api') as api:
                await menu.dispatch(self.bot, event(data=self.bot.nonce + ':pause', **args))
                api.assert_not_called()
        self.assertIsNone(self.bot.handle({'edited_message': event('abc')['message']}))
        self.assertEqual(self.bot.rule()['name'], 'TX16S')
        self.assertFalse((self.state / 'searches.json').exists())

    def test_private_command_shortcuts(self):
        for command in menu.COMMANDS:
            self.assertIsNone(self.bot.handle(event('/' + command, user=102, chat=102)))
            self.assertIn('/' + command + ' —', menu.help_text())
        self.assertIn('Мої пошуки', self.say('/menu')['text'])
        self.assertIn('Активні пошуки', self.say('/stats')['text'])
        self.assertIn('Налаштування', self.say('/settings')['text'])
        self.assertIn('Як назвати', self.say('/new')['text'])
        self.assertIn('Мої пошуки', self.say('/start')['text'])
        self.assertEqual(self.initial, self.base.read_bytes())

    def test_help_preserves_draft_and_current_keyboard(self):
        self.say('/new')
        self.say('Demo')
        self.say('Demo, Test')
        nonce = self.bot.nonce
        reply = self.say('/help')
        self.assertEqual(reply['chat_id'], 101)
        self.assertNotIn('reply_markup', reply)
        self.assertEqual(nonce, self.bot.nonce)
        self.assertEqual(self.bot.draft['name'], 'Demo')
        self.assertIn('суми', self.click('skip')['text'])

    async def test_dispatch(self):
        with patch('monitor.api') as api:
            await menu.dispatch(self.bot, event('/start'))
            first = api.call_args.args[1]
            self.assertEqual(first['chat_id'], 101)
            first_button = first['reply_markup']['inline_keyboard'][0][0]
            await menu.dispatch(self.bot, event(data=first_button['callback_data']))
            self.assertEqual(api.call_args_list[-2].args[0], 'answerCallbackQuery')
            self.assertIn('Разова', str(api.call_args.args[1]))

    async def test_inline_navigation_edits_in_place(self):
        message = event(data=self.bot.nonce + ':open0')
        message['callback_query']['message']['message_id'] = 70
        with patch('monitor.api') as api:
            await menu.dispatch(self.bot, message)
            self.assertEqual(api.call_args.args[0], 'editMessageText')
            self.assertEqual(api.call_args.args[1]['message_id'], 70)
        self.click('days14')
        self.assertIsNone(self.bot.worker)

    def test_default_and_optional(self):
        self.assertEqual(searches.active(self.root,self.state)[0]['name'], 'TX16S')
        self.click('open1')
        self.click('enable')
        self.assertEqual([r['name'] for r in searches.active(self.root,self.state)], ['TX16S','ELRS module'])
        self.click('pause')
        self.assertEqual(len(searches.active(self.root,self.state)), 1)
        self.assertEqual(self.initial, self.base.read_bytes())

    def test_custom_with_own_price(self):
        self.click('new')
        self.say('Батки')
        self.say('18650, 21700')
        self.say('Molicel, Samsung')
        self.assertEqual(self.bot.step, 'amount')
        self.say('-5')
        self.assertEqual(self.bot.step, 'amount')
        self.say('1 000')
        self.assertEqual(len(self.bot.rules()), 4)
        self.click('save')
        self.assertFalse(self.bot.rule()['enabled'])
        self.click('enable')
        rule = self.bot.rule()
        self.assertEqual(rule['budget_uah'], 1000)
        self.assertTrue(monitor.matches(rule, 'Samsung 21700'))
        self.assertFalse(monitor.matches(rule, '18650 holder'))
        self.assertEqual(self.initial, self.base.read_bytes())
        self.assertEqual(self.bot.rules()[0]['budget_uah'], 10000)

    def test_copy_does_not_expose_folder(self):
        self.click('open0')
        txt = self.click('copy')['text']
        self.assertNotIn('testgroup', txt)
        self.assertNotIn('olx', txt)
        self.click('home')
        self.click('import')
        self.assertIn('назва вже', self.say(txt)['text'])
        self.say(txt.replace('"name": "TX16S"', '"name": "Radio"'))
        self.click('save')
        self.assertFalse(self.bot.rule()['enabled'])
        self.assertEqual(self.bot.rule()['name'], 'Radio')

    def test_unsafe_input(self):
        for value in ('https://example.org', '@demo', '..', 'one,', 'a', 'x'*60, 'a/b'):
            with self.assertRaises(ValueError):
                searches.words(value)
        for x in ['[]','{}','null','{"name":"demo","any":["item"],"groups":["foo"]}',
                  '{"name":"demo","any":"abc"}','{"name":"demo","any":[42]}']:
            with self.assertRaises(ValueError):
                searches.imported(x)

    def test_budget_no_filter_and_preserves_photos(self):
        self.click('open0')
        self.click('price')
        self.click('none')
        self.click('save')
        rule = self.bot.rule()
        self.assertIsNone(rule['budget_uah'])
        self.assertEqual(monitor.photo_price(rule, 'testgroup','5000'),5000)
        self.assertIsNone(monitor.photo_price(rule, 'testgroup','50000'))
        self.assertTrue(monitor.matches(rule, 'TX16S 14000 грн'))

    def test_stale_and_cancel(self):
        self.click('open0')
        old = self.bot.nonce + ':pause'
        self.click('price')
        self.say('300')
        self.click('home')
        self.bot.handle(event(data=old))
        self.assertFalse((self.state/'searches.json').exists())
        self.assertEqual(self.initial, self.base.read_bytes())

    async def test_preview_from_paused_search(self):
        self.click('open1')
        self.click('period')
        with patch('history.preview', new=AsyncMock(return_value=['first', 'second'])) as check, \
                patch('monitor.api') as api:
            self.click('days14')
            await self.bot.worker
            self.assertEqual(check.await_args.args[1],14)
            self.assertEqual(api.call_args.args[1]['chat_id'],101)
            self.assertIn('second', self.click('page1')['text'])
            self.assertFalse(self.bot.rule()['enabled'])

    def test_stats_are_counts_only(self):
        self.assertIn('наступної', self.click('stats')['text'])
        self.click('home')
        searches.save(self.state/'last-scan.json', dict(time=100, total=5, ok=4, added=3))
        self.assertIn('4/5', self.click('stats')['text'])

    def test_defaults_and_edited_terms_retain_original_rule(self):
        self.click('open0')
        self.click('edit')
        self.say('TX16S, TX16С')
        self.click('skip')
        self.say('12000')
        self.click('save')
        rule = self.bot.rule()
        self.assertTrue(monitor.matches(rule, 'тх-16с'))
        self.assertEqual(rule['photo_price_groups'], ['testgroup'])
        self.assertEqual(rule['flags'], self.cfg['searches'][0]['flags'])
        self.assertEqual(self.base.read_bytes(), self.initial)

    def test_menu_restart_keeps_agent_registered(self):
        for file in (self.root / 'menu.py', self.root / '.env', self.state / 'folder.json'):
            file.touch()
        with patch.object(mac_reader, 'APP', self.root), patch.object(mac_reader, 'STATE', self.state), \
                patch.object(mac_reader, 'PLIST', self.root / 'reader.plist'), \
                patch.object(mac_reader, 'loaded', return_value=True), patch('mac_reader.subprocess.run') as run:
            mac_reader.menu_service(True)
            run.assert_called_once_with(['launchctl', 'kickstart', '-k', mac_reader.DOMAIN + '/app.tiltping.menu'],
                                        check=True)

    def test_keep_reader_job_separate(self):
        agent = mac_reader.menu_job()
        self.assertNotEqual(agent['Label'], mac_reader.job()['Label'])
        self.assertNotIn('EnvironmentVariables',agent)
        self.assertTrue(agent['KeepAlive'])


class HistoryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stop = Path(tmp.name) / 'STOP'
        self.end = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
        self.rule = dict(name='TX16S', any=['TX16S','TX16С'], budget_uah=12000)
        self.cancelled = asyncio.Event()

    def msg(self, num, age, text='TX-16S 6000 грн https://example.org', out=False):
        return SimpleNamespace(id=num, date=self.end-timedelta(seconds=age), out=out,
                               sender_id=900, media=None, raw_text=text)

    async def collect(self, iterator, days, names=('testgroup',)):
        return await history.collect(SimpleNamespace(iter_messages=iterator),
                                     {n:SimpleNamespace(entity=n) for n in names},
                                     self.rule, days, self.end, self.stop, self.cancelled)

    async def test_boundaries_and_isolation(self):
        for days in (1, 7, 14):
            async def iterator(entity, **kwargs):
                self.assertIsNone(kwargs['limit'])
                yield self.msg(9, -1)
                yield self.msg(8, 0)
                yield self.msg(8, 0)
                yield self.msg(7, 1, out=True)
                yield self.msg(6, 2, text='TX12 only')
                yield self.msg(5, days * 86400, text='ТХ16С 18000 грн')
                yield self.msg(4, days * 86400 + 1)
            with patch.object(monitor,'STATE',self.stop.parent), patch('monitor.api') as api:
                page, = await self.collect(iterator, days)
                api.assert_not_called()
                self.assertFalse(any(self.stop.parent.iterdir()))
            self.assertEqual(page.count('https://t.me/'),2)
            self.assertNotIn('example.org', page)
            self.assertIn('18 000', page)
            self.assertIn('у межах', page)
            self.assertLess(page.index('testgroup/8'),page.index('testgroup/5'))

    async def test_full_period_without_hourly_cap_or_seller_text(self):
        async def iterator(entity, **kwargs):
            for i in range(1100):
                yield self.msg(i+1, i*1000, 'TX12' if i<1099 else 'TX16S https://example.org')
        page, = await self.collect(iterator, 14)
        self.assertIn('Повідомлень 1100', page)
        self.assertIn('testgroup/1100', page)
        self.assertNotIn('example.org', page)
        short, = await self.collect(iterator, 7)
        self.assertIn('Збігів немає', short)

    async def test_partial_and_paging(self):
        async def iterator(entity, **kwargs):
            if entity == 'missing':
                raise ConnectionError()
            for i in range(1,8):
                yield self.msg(i, 60*i)
        pages = await self.collect(iterator, 7, ['testgroup','missing'])
        self.assertEqual(len(pages),2)
        self.assertIn('Неповна',pages[0])
        self.assertIn('Схожий повтор',pages[1])
        self.assertIn('1/2',pages[0])

    async def test_stop_and_bad_day(self):
        async def iterator(*args, **kwargs):
            yield self.msg(10,4)
        with self.assertRaises(history.PreviewStopped):
            await self.collect(iterator, 2)
        self.cancelled.set()
        with self.assertRaises(history.PreviewStopped):
            await self.collect(iterator, 1)
        self.cancelled.clear()
        self.stop.touch()
        with self.assertRaises(history.PreviewStopped):
            await self.collect(iterator, 14)


class OperationalTests(unittest.IsolatedAsyncioTestCase):
    async def test_rule_changes_and_manual_history_do_not_move_live_cursors(self):
        import batch
        import folder_reader
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            state = root / 'state'
            state.mkdir()
            (root / 'watch.json').write_text((monitor.ROOT / 'watch.example.json').read_text())
            db = monitor.Store(state / 'watch.sqlite')
            self.addCleanup(db.db.close)
            batch.setup(db)
            source = dict(testgroup=SimpleNamespace(id=91, entity='testgroup'))
            setup = dict(title='Gear', id=100)
            client = SimpleNamespace(get_messages=AsyncMock(return_value=[SimpleNamespace(id=4)]))
            log = []

            async def timeline(peer, **options):
                log.append((peer, options.get('min_id')))
                for num, text in [(5, 'TX16S'), (6, 'модуль ELRS'), (7, 'Meteor75')]:
                    if num > options.get('min_id', 0):
                        yield SimpleNamespace(id=num, date=datetime.now(timezone.utc), out=False,
                                              sender_id=10, raw_text=text, media=None)

            client.iter_messages = timeline
            stop = state / 'STOP'

            async def run():
                return await folder_reader.scan_folder(client, db, searches.active(root, state), setup, stop)

            with patch('folder_reader.sources', new=AsyncMock(return_value=(100, source))):
                self.assertTrue(await run())
                searches.update(root, state, 'ELRS module', {'enabled': True})
                self.assertTrue(await run())
                live = db.db.execute('SELECT text FROM queue').fetchall()
                self.assertEqual(len(live), 2)
                self.assertIn('TX16S', live[0][0])
                self.assertIn('ELRS module', live[1][0])
                hits = await history.collect(client, source, searches.catalog(root,state)[-1], 7,
                                             datetime.now(timezone.utc)+timedelta(seconds=1),stop,asyncio.Event())
                self.assertIn('/7', hits[0])
                self.assertEqual(db.db.execute('SELECT text FROM queue').fetchall(),live)
                self.assertEqual(db.db.execute('SELECT last_id FROM cursors').fetchone(),(7,))
                self.assertTrue(await run())
                self.assertEqual(log, [('testgroup',4), ('testgroup',None), ('testgroup',7)])
                self.assertEqual(db.db.execute('SELECT text FROM queue').fetchall(),live)

    async def test_history_respects_hourly_cooldown_and_lock(self):
        import batch
        import time
        with tempfile.TemporaryDirectory() as temp, patch.object(monitor, 'STATE', Path(temp)):
            state = Path(temp)
            searches.save(state / 'folder.json', dict(title='Test', id=11, api_id='1', api_hash='x'))
            searches.save(state / 'history-wait.json', time.time()+60)
            with patch('monitor.client') as client:
                with self.assertRaises(history.PreviewStopped):
                    await history.preview({}, 1, asyncio.Event())
                searches.save(state / 'history-wait.json', 0)
                with batch.exclusive(state):
                    with self.assertRaises(history.PreviewStopped):
                        await history.preview({}, 1, asyncio.Event())
                client.assert_not_called()
