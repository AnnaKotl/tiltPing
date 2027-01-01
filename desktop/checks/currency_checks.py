"""Synthetic offers and rate responses. No external access or account data."""

from concurrent.futures import Future
import csv
from datetime import datetime, timedelta
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import sites
from desktop import core, currency, history, listing, runner, telegram_scan
from desktop.telegram_reader import Source


QUOTES = {"USD": Decimal("40"), "EUR": Decimal("45")}
DAY = datetime(2026, 6, 10, 12, tzinfo=currency.KYIV)
NOW = int(DAY.timestamp())


def card(raw, key="a"):
    return currency.offer(
        f"olx/{key}",
        "iPhone 17 Pro",
        raw,
        f"https://www.olx.ua/d/uk/obyavlenie/sample-ID{key}.html",
    )


class Prices(unittest.TestCase):
    def test_explicit_quotes(self):
        for text, expected in [
            ("iPhone 17 Pro 256 GB 34 000 грн", (34000, "UAH")),
            ("128 000 грн", (128000, "UAH")),
            ("₴ 38 490", (38490, "UAH")),
            ("iPhone 17 Pro 256 GB $900", (900, "USD")),
            ("USD 899.95", (899.95, "USD")),
            ("1 200 доларів", (1200, "USD")),
            ("$1,200.99", (1200.99, "USD")),
            ("1.299,90 €", (1299.90, "EUR")),
            ("256 GB\n900 євро", (900, "EUR")),
            ("€850", (850, "EUR")),
        ]:
            with self.subTest(text=text):
                self.assertEqual(currency.parse(text), expected)
        for text in (
            "iPhone 17 Pro 256 GB",
            "900 $ + 350 грн",
            "800–950 €",
            "850 USD / 860 USD",
            "0 €",
            "900 PLN",
            "9" * 5000 + " $",
        ):
            self.assertIsNone(currency.parse(text)[0], text[:25])

    def test_desktop_parser_leaves_hosted_default_unchanged(self):
        html = """<div data-cy="l-card"><a data-testid="card-title-link"
          href="/d/uk/obyavlenie/sample-IDa.html">iPhone 17 Pro</a>
          <span data-testid="ad-price">850 USD</span></div>"""
        self.assertIsNone(sites.parse("olx", html)[0].price)
        self.assertEqual(sites.parse("olx", html, make_item=currency.offer)[0], card("850 USD"))

    def test_validate_daily_response_and_fixed_request(self):
        entries = [
            {"cc": cc, "rate": float(value), "exchangedate": "10.06.2026"}
            for cc, value in QUOTES.items()
        ]
        with patch("desktop.currency.http.client.HTTPSConnection") as connect:
            client = connect.return_value
            reply = client.getresponse.return_value
            reply.status = 200
            reply.read.return_value = json.dumps(entries).encode()
            self.assertEqual(currency.fetch(DAY.date()), QUOTES)
            self.assertEqual(connect.call_args.args, ("bank.gov.ua",))
            self.assertEqual(
                client.request.call_args.args,
                ("GET", "/NBUStatService/v1/statdirectory/exchange?date=20260610&json"),
            )
            client.close.assert_called_once()
        for bad in (
            [],
            entries[:1],
            entries * 2,
            [*entries[:1], dict(entries[1], rate=-10)],
            [*entries[:1], dict(entries[1], exchangedate="09.06.2026")],
        ):
            with self.assertRaises(ValueError):
                currency.decode(json.dumps(bad), DAY.date())


class Conversions(unittest.TestCase):
    def setUp(self):
        self.db = core.database(":memory:")
        self.addCleanup(self.db.close)
        self.cfg = core.criteria(
            "iPhone 17 Pro", "", "", "40000", ["olx"], 15, minimum_price="30000", strict_budget=True
        )
        self.ident = core.save(self.db, self.cfg)
        self.token, self.pages = next(iter(core.plan(self.db, 0).items()))
        self.db.rates.day = self.db.rates.today = DAY.date()
        self.db.rates.quotes = QUOTES.copy()

    def scan(self, *items, stamp=1):
        return core.apply(self.db, self.token, {self.pages[0]: list(items)}, stamp)

    def test_comparison_sort_export_and_unavailable(self):
        self.scan(
            card("$1000"),
            card("750 USD", "b"),
            card("€800", "c"),
            card("33000 грн", "d"),
            card("€900", "e"),
        )
        rows = history.rows(self.db, self.ident, False, cfg=self.cfg, sort="price")
        self.assertEqual([r["uah"] for r in rows], [30000, 33000, 36000, 40000])
        self.assertIn("4 / 5", history.analysis(self.db, self.ident, self.cfg))
        out = io.StringIO()
        history.export_csv(out, self.db, self.ident, False, cfg=self.cfg, sort="price")
        csv_rows = list(csv.reader(io.StringIO(out.getvalue())))
        self.assertEqual(csv_rows[1][1], "750")
        self.assertEqual(csv_rows[1][-3:], ["USD", "30000.0", "2026-06-10"])
        self.db.rates.day = None
        self.assertEqual(len(list(history.rows(self.db, self.ident, False, cfg=self.cfg))), 1)
        self.assertEqual(len(list(history.rows(self.db, self.ident, False))), 5)
        self.assertFalse(self.scan(card("$850")))
        self.assertIsNone(self.db.rates.uah(850, "USD"))

    def test_same_currency_only_and_no_exchange_rate_alerts(self):
        self.scan(card("40 000 грн"))
        self.assertFalse(self.scan(card("$1050"), stamp=2))
        self.assertEqual(self.scan(card("$950"), stamp=3), [(card("$950"), 1050)])
        self.db.rates.quotes["USD"] = Decimal("50")
        self.assertFalse(self.scan(card("$950"), stamp=4))
        self.db.rates.quotes["USD"] = Decimal("39")
        self.assertFalse(self.scan(card("$950"), stamp=5))
        self.assertFalse(self.scan(card("37 000 грн"), stamp=6))
        self.assertFalse(self.scan(card("950 USD"), stamp=7))
        self.assertIsNone(history.rows(self.db, self.ident, False).fetchone()["previous"])
        _, _, rows = listing.timeline(self.db, self.ident, "olx/a")
        self.assertEqual(
            rows,
            [
                (7, 950, None, "USD"),
                (6, 37000, None, "UAH"),
                (3, 950, 1050, "USD"),
                (2, 1050, None, "USD"),
                (1, 40000, None, "UAH"),
            ],
        )
        self.assertEqual(core.price_delta(950.03, 950.01, "USD"), "(−0.02 USD)")

    def test_telegram_uses_original_price_and_stays_in_memory(self):
        source = Source("a" * 64, "Demo", "Sample", (1,))
        cfg = dict(self.cfg, chats=[source.token])

        def record(raw):
            offer = currency.offer(f"tg/{source.token}/1", "iPhone 17 Pro", raw, "")
            return telegram_scan.record(self.db, self.ident, cfg, source, [offer], 10)

        self.assertFalse(record("€950"))
        self.assertFalse(record("€900"))
        messages = list(telegram_scan.phone_messages(record("€800")))
        self.assertIn("900 EUR → 800 EUR", messages[0])
        self.assertNotIn("iPhone", messages[0])
        self.assertFalse(self.db.execute("SELECT 1 FROM listings").fetchone())
        self.assertFalse(self.db.execute("SELECT 1 FROM events").fetchone())
        self.assertEqual(history.rows(self.db, self.ident, False).fetchone()["uah"], 36000)
        telegram_scan.forget(self.db)
        self.assertIsNone(history.rows(self.db, self.ident, False).fetchone())

    def test_shared_fetch_expiry_retry_and_clear(self):
        rates = self.db.rates
        rates.day = None
        result = Future()
        background = Mock(return_value=result)
        for _ in range(2):
            self.assertFalse(rates.ready(self.db, NOW, background))
        background.assert_called_once_with(currency.fetch, DAY.date())
        result.set_result(QUOTES)
        self.assertTrue(rates.ready(self.db, NOW, background))
        cached = currency.Rates(self.db)
        self.assertEqual(cached.quotes, QUOTES)
        retry = Future()
        retry.set_result(None)
        background.return_value = retry
        later = int((DAY + timedelta(days=7)).timestamp())
        self.assertFalse(cached.ready(self.db, later, background))
        self.assertTrue(cached.ready(self.db, later, background))
        self.assertTrue(cached.ready(self.db, later + 899, background))
        self.assertEqual(background.call_count, 2)
        self.assertEqual(cached.uah(850, "USD"), 34000)
        self.assertFalse(cached.ready(self.db, later + 86400, background))
        self.assertIsNone(cached.uah(850, "USD"))
        core.clear_data(self.db)
        self.assertIsNone(currency.Rates(self.db).day)
        self.assertIsNone(self.db.rates.day)

    def test_unrelated_prices_do_not_request_rates(self):
        self.db.rates.day = None
        task = runner.Runner(self.db)
        task.jobs = {self.token: self.pages}
        task.pages = {self.pages[0]: [currency.offer("olx/b", "Laptop", "850 USD", card("").url)]}
        with patch("desktop.runner.background") as background:
            self.assertEqual(task.tick(NOW), {self.ident: []})
            background.assert_not_called()

    def test_defer_web_batch_until_rate_available(self):
        self.db.rates.day = None
        task = runner.Runner(self.db)
        task.jobs = {self.token: self.pages}
        task.pages = {self.pages[0]: [card("€800")]}
        future = Future()
        with patch("desktop.runner.background", return_value=future) as background:
            self.assertIsNone(task.tick(NOW))
            background.assert_called_once_with(currency.fetch, DAY.date())
            future.set_result(QUOTES)
            self.assertEqual(task.tick(NOW + 1), {self.ident: []})
        self.assertEqual(history.rows(self.db, self.ident, False).fetchone()["uah"], 36000)

    def test_legacy_rows_are_uah(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.db"
            db = core.database(path)
            ident = core.save(db, self.cfg)
            token, pages = next(iter(core.plan(db, 0).items()))
            for stamp, text in enumerate(("39000 грн", "36000 грн"), 1):
                core.apply(db, token, {pages[0]: [card(text)]}, stamp)
            db.close()
            import sqlite3

            legacy = sqlite3.connect(path)
            legacy.executescript("""ALTER TABLE listings DROP COLUMN currency;
                ALTER TABLE events DROP COLUMN currency;
                ALTER TABLE events DROP COLUMN switched;
                ALTER TABLE observations DROP COLUMN first_currency;""")
            legacy.close()
            db = core.database(path)
            try:
                self.assertEqual(
                    listing.timeline(db, ident, "olx/a")[2],
                    [(2, 36000, 39000, "UAH"), (1, 39000, None, "UAH")],
                )
            finally:
                db.close()
