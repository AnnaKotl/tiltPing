import asyncio
import json
import unittest
from dataclasses import replace
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

import monitor as app
from sites import Item, parse, pages, hryvnia


class MonitorTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.store = app.Store(self.path)
        self.addCleanup(lambda: self.store.db.close())
        self.rule = dict(name='TX16S', any=['TX16S', 'TX16С'], budget_uah=10000,
                         photo_price_groups=['testgroup'], photo_min_uah=5000,
                         flags=[{'all': ['refurbished', 'demo'], 'label': 'Demo unit'}])
        self.one = Item("olx/1", "TX 16S MKII", 8100, "https://www.olx.ua/a")

    def alerts(self):
        return [x[0] for x in self.store.db.execute("SELECT text FROM queue")]

    def test_example_config(self):
        rules, groups, jobs = app.read_config(app.ROOT / 'watch.example.json')
        self.assertEqual(len(rules), 1)
        self.assertFalse(groups)
        self.assertEqual({site for site, url in jobs}, {'olx', 'prom', 'shafa'})

    def test_example_searches_can_run_together(self):
        cfg = json.loads((app.ROOT / 'watch.example.json').read_text())
        for rule in cfg['searches']:
            rule['enabled'] = True
        path = self.path.parent / 'example.json'
        path.write_text(json.dumps(cfg))
        rules, _, jobs = app.read_config(path)
        samples = {
            'ELRS module': ('Express LRS модуль', 'ELRS receiver'),
            '18650 cells': ('Акумулятори 18 650', '18650 holder'),
            'Tiny whoop': ('Meteor-75', 'Meteor 85'),
        }
        for name, (yes, no) in samples.items():
            rule = next(r for r in rules if r['name'] == name)
            self.assertTrue(app.matches(rule, yes))
            self.assertFalse(app.matches(rule, no))
            self.assertTrue(any(rule in selected for selected in jobs.values()))

        self.store.telegram(rules, 'testgroup', 1, 7, 'ELRS модуль підходить до TX16S')
        alerts = self.alerts()
        self.assertEqual(len(alerts), 2)
        self.assertTrue(any('можливий зовнішній модуль' in a and 'TX16S' in a for a in alerts))
        self.assertTrue(any('ELRS module' in a for a in alerts))

    def test_flags_require_all_terms(self):
        single = replace(self.one, title='TX16S refurbished')
        self.assertNotIn('Demo unit', app.alert(self.rule, single))

    def test_spellings(self):
        for title in ("tx 16 s", "ТX-16с", "ТХ16S", "TX16S Max", "TX‑16 S"):
            self.assertTrue(app.matches(self.rule, title), title)
        self.assertFalse(app.matches(self.rule, "TX15S"))

    def test_other_product(self):
        rule = dict(any=["ELRS", "ExpressLRS"], require=["module", "модул"], exclude=["куплю"])
        self.assertTrue(app.matches(rule, "продам модуль Express LRS"))
        self.assertFalse(app.matches(rule, "куплю модуль ELRS"))
        self.assertFalse(app.matches(rule, "пульт ELRS"))

    def test_persistent_baseline_and_price(self):
        for url in ('a','b'):
            self.store.snapshot(self.rule, url, [self.one])
        self.store.db.close()
        self.store = app.Store(self.path)
        self.store.snapshot(self.rule, 'a', [self.one])
        self.assertFalse(self.alerts())
        for url in ('a','b'):
            self.store.snapshot(self.rule, url, [replace(self.one, price=7000)])
        self.assertEqual(len(self.alerts()), 1)
        self.assertIn('Зниження', self.alerts()[0])
        self.assertIn('у межах', self.alerts()[0])
        self.store.snapshot(self.rule, 'b', [replace(self.one, key='olx/2', price=14000)])
        self.assertEqual(len(self.alerts()), 2)

    def test_telegram(self):
        text = ('TX16S refurbished demo controller. Includes original packaging '
                'and a spare cable. 8500 грн https://example.org')
        for g, sender in [('groupa', 1), ('groupb', 2)]:
            self.store.telegram([self.rule], g, 50, sender, text)
        self.store.telegram([self.rule], 'groupa', 50, 1, text)
        self.assertEqual(len(self.alerts()), 2)
        self.assertTrue(self.alerts()[1].startswith(app.REPEAT))
        self.assertIn('https://t.me/groupb/50', self.alerts()[1])
        alert = self.alerts()[0]
        self.assertIn('https://t.me/groupa/50', alert)
        self.assertIn('Demo unit', alert)
        self.assertNotIn('example.org', alert)
        self.assertIn('8 500', alert)

    def test_no_price_and_separate_sellers(self):
        for sender in (1,2):
            self.store.telegram([self.rule], 'testgroup', sender, sender, 'TX16S чорний')
        self.assertEqual(len(self.alerts()), 2)
        self.assertIn('уточнення', self.alerts()[0])

    def test_photo_candidates(self):
        for i, caption in enumerate(['5000', 'Ціна: 10 000 грн', '9000₴', '4000', '10001', '']):
            self.store.telegram([self.rule], 'testgroup', i+1, 1, caption, True)
        self.store.telegram([self.rule], 'testgroup', 80, 2, '6000')
        self.store.telegram([self.rule], 'other', 81, 2, '6000', True)
        self.assertEqual(len(self.alerts()), 3)
        self.assertTrue(all('модель невідома' in a for a in self.alerts()))

    def test_budgets(self):
        self.assertIn('у межах', app.alert(self.rule, replace(self.one, price=10000)))
        self.assertNotIn('у межах', app.alert(self.rule, replace(self.one, price=10001)))

    def test_safe_delivery(self):
        with patch.dict(app.os.environ, {'CHANNEL_ID': '-100111'}), patch.object(app, 'api') as api:
            api.return_value = {'type': 'channel', 'username': 'public'}
            with self.assertRaises(ValueError):
                app.send('test')
            self.assertEqual(api.call_count, 1)
            api.return_value = {'type': 'channel'}
            app.send(app.REPEAT + '\nlink')
            method, data = api.call_args.args
            self.assertEqual(method, 'sendMessage')
            self.assertTrue(data['disable_notification'])
            self.assertEqual(data['chat_id'], -100111)

    def test_stop(self):
        stop = self.path.parent / 'STOP'
        closed = []
        async def job():
            try:
                stop.touch()
                await asyncio.sleep(5)
            finally:
                closed.append(True)
        asyncio.run(app.run_until_stopped([job()], stop))
        self.assertEqual(closed, [True])
        with patch.object(app, 'STATE', stop.parent), patch('sys.argv', ['monitor.py']), patch('builtins.print'):
            asyncio.run(app.main())
        self.assertTrue(stop.exists())

    def test_prices(self):
        self.assertEqual(hryvnia('6 599 ₴'), 6599)
        self.assertIsNone(hryvnia('7000 грн і 8000 грн'))

    def test_known_urls(self):
        cases = [
            ('olx','<div data-cy="l-card"><a data-testid="card-title-link" href="/d/uk/obyavlenie/test-ID123.html?src=x">TX16S</a><p data-testid="ad-price">7 000 грн</p></div>'),
            ('prom','<div data-qaid="product_block"><a data-qaid="product_link" href="/ua/m-456-test.html">TX16S</a><div data-qaid="product_price">7000 ₴</div></div>'),
            ('shafa','<div data-testid="productCard">7000 грн<a href="/uk/abc/123456-test">TX16S</a></div>')]
        for site, html in cases:
            item, = parse(site, html)
            self.assertEqual(item.price, 7000)
            self.assertNotIn('?', item.url)
            with self.assertRaises(ValueError):
                parse(site, html.replace('href="/', 'href="https://example.org/'))

    def test_reject_url_in_config(self):
        with self.assertRaises(ValueError):
            list(pages({'olx':['https://example.org']}))

    def test_pair_private_only(self):
        result = [{'update_id': 2, 'message': {'chat': {'type': 'group','id': -1}, 'text': '/start abc'}},
                  {'update_id': 3, 'message': {'chat': {'type': 'private','id': 123}, 'text': '/start abc'}}]
        with patch.object(app, 'api', return_value=result), patch.object(app.secrets, 'token_hex', return_value='abc'), patch('builtins.print') as output:
            app.pair()
            output.assert_called_with('CHAT_ID=123')
