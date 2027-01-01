import os
import unittest
from unittest.mock import AsyncMock, patch

import sites


class CardParsing(unittest.TestCase):
    def test_same_fields_for_cards_and_full_document(self):
        for site, body, key in [
            (
                "olx",
                '<section data-cy="l-card"><a data-testid="card-title-link" href="/d/uk/obyavlenie/model-IDabc.html?ad=1"><b>TX16S</b> MK2</a><p data-testid="ad-price">6 500 ₴</p></section>',
                "olx/abc",
            ),
            (
                "prom",
                '<li data-qaid="product_block"><a data-qaid="product_link" href="/ua/p-765-model.html?ad=1"><b>TX16S</b> MK2</a><span data-qaid="product_price">6500 грн</span></li>',
                "prom/p-765",
            ),
            (
                "shafa",
                '<article data-testid="productCard"><a href="/uk/x/654321-model?ad=1"></a><a href="/uk/x/654321-model?ad=1"><b>TX16S</b> MK2</a><span>6&nbsp;500 грн</span></article>',
                "shafa/654321",
            ),
        ]:
            with self.subTest(site=site):
                noise = (
                    "<script>" + "ignore" * 30000 + "</script><footer>1 грн</footer>"
                )
                full = (
                    "<html><body>"
                    + noise
                    + "<main>"
                    + body * 2
                    + "</main>"
                    + noise
                    + "</body></html>"
                )
                self.assertEqual(sites.parse(site, full), sites.parse(site, body))
                (item,) = sites.parse(site, full)
                self.assertEqual(
                    (item.key, item.title, item.price), (key, "TX16S MK2", 6500)
                )
                self.assertNotIn("?", item.url)
                with self.assertRaises(ValueError):
                    sites.parse(site, noise)

    def test_missing_or_multiple_prices_are_never_invented(self):
        for price in ("", "500 грн, 6500 грн"):
            html = f'<div data-testid="productCard"><a href="/uk/654321-test">Model</a>{price}</div>'
            self.assertIsNone(sites.parse("shafa", html)[0].price)


class BrowserFallback(unittest.IsolatedAsyncioTestCase):
    @patch.dict(os.environ, SITE_BROWSER="firefox")
    async def test_static_first_and_browser_fallback(self):
        markup = '<div data-cy="l-card"><a data-testid="card-title-link" href="/d/uk/obyavlenie/test-IDa.html">TX16S</a></div>'
        with (
            patch(
                "sites.fetch",
                side_effect=[
                    markup,
                    "<div>empty</div>",
                    sites.subprocess.CalledProcessError(22, "curl"),
                ],
            ) as fetch,
            patch("sites.render", new=AsyncMock(return_value=markup)) as render,
        ):
            expected = sites.parse("olx", markup)
            url = sites.SITES["olx"][0].format("tx16s")
            self.assertEqual(await sites.scan("olx", url), expected)
            render.assert_not_called()
            self.assertEqual(await sites.scan("olx", url), expected)
            self.assertEqual(await sites.scan("olx", url), expected)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(render.await_count, 2)

    @patch.dict(os.environ, SITE_BROWSER="firefox")
    async def test_paused_source_never_starts_browser(self):
        self.assertEqual(list(sites.pages({"shafa": ["test"]})), [])
        with patch("sites.render") as render, patch("sites.fetch") as fetch:
            with self.assertRaisesRegex(ValueError, "paused"):
                await sites.scan("shafa", sites.SITES["shafa"][0].format("test"))
            render.assert_not_called()
            fetch.assert_not_called()

    @patch("sites.PAUSED", frozenset())
    async def test_shafa_requires_real_cards(self):
        with (
            patch("sites.fetch") as fetch,
            patch("sites.render", new=AsyncMock(return_value="")),
        ):
            with self.assertRaises(ValueError):
                await sites.scan("shafa", sites.SITES["shafa"][0].format("test"))
            fetch.assert_not_called()


@patch.dict(os.environ, SITE_SINGLE_CPU="1")
class BrowserAffinity(unittest.TestCase):
    def test_restore_bot_after_driver_startup_failure(self):
        with (
            patch.object(os, "sched_getaffinity", return_value={4, 7}, create=True),
            patch.object(os, "sched_setaffinity", create=True) as set_cpu,
        ):
            with self.assertRaises(RuntimeError), sites.driver_cpu():
                set_cpu.assert_called_once_with(0, {4})
                raise RuntimeError("launch failed")
            self.assertEqual(
                [c.args for c in set_cpu.call_args_list], [(0, {4}), (0, {4, 7})]
            )

    def test_restricted_container_still_runs_the_scan(self):
        with (
            patch.object(os, "sched_getaffinity", return_value={2, 3}, create=True),
            patch.object(
                os, "sched_setaffinity", side_effect=PermissionError, create=True
            ) as set_cpu,
            sites.driver_cpu(),
        ):
            set_cpu.assert_called_once_with(0, {2})

    def test_no_change_for_single_cpu(self):
        with (
            patch.object(os, "sched_getaffinity", return_value={7}, create=True),
            patch.object(os, "sched_setaffinity", create=True) as set_cpu,
            sites.driver_cpu(),
        ):
            set_cpu.assert_not_called()


class CardIsolation(unittest.TestCase):
    def test_foreign_and_unrelated_links_are_ignored(self):
        external = '<a href="https://other.invalid/123456-model">Model</a>'
        off_card = '<a href="/123456-ad">Model</a>'
        with self.assertRaises(ValueError):
            sites.parse(
                "shafa",
                f'{off_card}<article data-testid="productCard">{external}</article>',
            )


class CardRendering(unittest.IsolatedAsyncioTestCase):
    @patch.dict(os.environ, SITE_BROWSER="firefox")
    async def test_page_features_and_cleanup(self):
        from unittest.mock import MagicMock

        for site, js, selector in (
            ("olx", False, '[data-cy="l-card"]'),
            ("shafa", True, '[data-testid="productCard"]'),
        ):
            with (
                self.subTest(site=site),
                patch("playwright.async_api.async_playwright") as manager,
            ):
                engine = manager.return_value.__aenter__.return_value
                browser = AsyncMock()
                engine.firefox.launch = AsyncMock(return_value=browser)
                page = browser.new_page.return_value
                page.goto.return_value.status = 200
                page.locator = MagicMock()
                evaluate = page.locator.return_value.evaluate_all = AsyncMock(
                    return_value="<article/>"
                )
                url = sites.SITES[site][0].format("tx16s")
                self.assertEqual(await sites.render(site, url), "<article/>")
                self.assertIs(
                    browser.new_page.call_args.kwargs["java_script_enabled"], js
                )
                page.locator.assert_called_once_with(selector)
                page.content.assert_not_called()
                evaluate.assert_awaited_once()
                browser.close.assert_awaited_once()
                restrict = page.route.call_args.args[1]
                for address, kind, allowed in (
                    (url, "document", True),
                    (url + "script", "script", js),
                    (url + "asset", "image", False),
                    ("https://other.invalid/x", "script", False),
                ):
                    route = AsyncMock()
                    route.request.url, route.request.resource_type = address, kind
                    await restrict(route)
                    self.assertEqual(route.continue_.await_count, int(allowed))
                    self.assertEqual(route.abort.await_count, int(not allowed))
                page.goto.return_value.status = 429
                with self.assertRaisesRegex(ValueError, "HTTP 429"):
                    await sites.render(site, url)
                self.assertEqual(browser.close.await_count, 2)
                evaluate.assert_awaited_once()
