import asyncio
import os
import re
import subprocess
from contextlib import AsyncExitStack, contextmanager
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, SoupStrainer


@dataclass(frozen=True)
class Item:
    key: str
    title: str
    price: int | None
    url: str


PAUSED = frozenset({"shafa"})

SITES = {
    "olx": ("https://www.olx.ua/uk/list/q-{}/?search%5Border%5D=created_at%3Adesc", ('data-cy', 'l-card'),
            'a[data-testid="card-title-link"]', '[data-testid="ad-price"]',
            r'/d/(?:uk/)?obyavlenie/[^/]+-ID([a-zA-Z0-9]+)\.html'),
    "prom": ("https://prom.ua/ua/{}.html", ('data-qaid', 'product_block'),
             'a[data-qaid="product_link"]', '[data-qaid="product_price"]',
             r'/(?:ua/)?([pm]-?\d+)-[^/]+\.html'),
    "shafa": ("https://shafa.ua/uk/{}.xhtml", ('data-testid', 'productCard'),
              'a[href]', None, r'/(?:[^/]+/)*(\d{6,})-[^/]+'),
}


def pages(rule):
    for site, (template, *_) in SITES.items():
        if site in PAUSED:
            continue
        for slug in rule.get(site, []):
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', slug):
                raise ValueError(f"Invalid {site} slug")
            yield site, template.format(slug)


def hryvnia(text):
    values = re.findall(r'(?<![\d.,])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?\s*(?:грн|₴|uah)', text, re.I)
    return int(''.join(values[0].split())) if len(values) == 1 else None


def parse(site, html, *, make_item=None):
    template, card, anchor, price, pattern = SITES[site]
    rows = SoupStrainer(attrs={card[0]: card[1]})
    root = BeautifulSoup(html, 'html.parser', parse_only=rows)
    found = {}
    for row in root.find_all(rows):
        link = next((a for a in row.select(anchor) if a.get_text(strip=True)), None)
        if not link or not link.get('href'):
            continue
        url = urlsplit(urljoin(template, link['href']))
        if url.scheme != 'https' or url.netloc != urlsplit(template).netloc:
            continue
        match = re.fullmatch(pattern, url.path)
        if not match or re.search(r'[\s\\]|\.{2}', url.path):
            continue
        title = link.get_text(' ', strip=True)
        node = row.select_one(price) if price else row
        raw = node.get_text(' ', strip=True) if node else ''
        key = site + "/" + match[1]
        address = 'https://' + url.netloc + url.path
        found[key] = (make_item(key, title, raw, address) if make_item
                      else Item(key, title, hryvnia(raw), address))
    root.decompose()
    if not found:
        raise ValueError(f"{site} returned no recognizable cards")
    return list(found.values())


def fetch(url):
    # No redirects, credentials, downloads or links from listings.
    return subprocess.check_output(['curl', '-q', '--silent', '--show-error', '--fail',
                                    '--compressed', '--max-time', '25', '--max-filesize',
                                    '10000000', '--proto', '=https', url]).decode()


@contextmanager
def driver_cpu():
    # The driver and browser inherit the mask. Restore the bot thread immediately.
    original = None
    if os.getenv('SITE_SINGLE_CPU') == '1' and hasattr(os, 'sched_getaffinity'):
        try:
            available = os.sched_getaffinity(0)
            if len(available) > 1:
                os.sched_setaffinity(0, {min(available)})
                original = available
        except OSError:
            print('Browser CPU affinity unavailable')
    try:
        yield
    finally:
        if original is not None:
            os.sched_setaffinity(0, original)


async def render(site, url):
    from playwright.async_api import async_playwright

    async def restrict(route):
        req = route.request
        u = urlsplit(req.url)
        hosts = ('shafa.ua', 'shafa.c.prom.st') if site == 'shafa' else ('www.olx.ua',)
        allowed = u.scheme == 'https' and u.netloc in hosts
        asset = site == 'shafa' and req.resource_type in ('script', 'fetch', 'xhr')
        if allowed and (req.url == url or asset):
            await route.continue_()
        else:
            await route.abort()

    async with AsyncExitStack() as stack:
        with driver_cpu():
            engine = await stack.enter_async_context(async_playwright())
        env = {key: os.environ[key] for key in ('HOME', 'PATH', 'LANG', 'TMPDIR') if key in os.environ}
        if os.getenv('SITE_BROWSER') == 'firefox':
            env.update(MALLOC_ARENA_MAX='2', RAYON_NUM_THREADS='1',
                       MOZ_HEADLESS_WIDTH='800', MOZ_HEADLESS_HEIGHT='600')
            browser = await engine.firefox.launch(env=env, firefox_user_prefs={
                'dom.ipc.processCount': 1, 'dom.ipc.processCount.webIsolated': 1,
                'dom.ipc.processPrelaunch.enabled': False, 'webgl.disabled': True,
                'browser.sessionhistory.max_total_viewers': 0,
                'javascript.options.ion': False, 'javascript.options.baselinejit': False,
                'browser.cache.memory.enable': False, 'layout.spellcheckDefault': 0,
                'browser.cache.disk.enable': False,
                'permissions.default.image': 2, 'layers.acceleration.disabled': True,
            })
        else:
            browser = await engine.chromium.launch(chromium_sandbox=True, env=env)
        try:
            page = await browser.new_page(accept_downloads=False, service_workers="block",
                                          java_script_enabled=site == 'shafa',
                                          viewport={"width": 800, "height": 600})
            await page.route("**/*", restrict)
            response = await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            if response and response.status >= 400:
                raise ValueError(f'{site} HTTP {response.status}')
            attr, value = SITES[site][1]
            selector = f'[{attr}="{value}"]'
            await page.wait_for_selector(selector + ' a[href]', state='attached', timeout=15000)
            return await page.locator(selector).evaluate_all(
                "rows => rows.map(row => row.outerHTML).join('')"
            )
        finally:
            await browser.close()


async def scan(site, url):
    if site in PAUSED:
        raise ValueError("Source is paused")
    if site != 'shafa':
        try:
            html = await asyncio.to_thread(fetch, url)
            return await asyncio.to_thread(parse, site, html)
        except (subprocess.CalledProcessError, ValueError):
            if site != 'olx' or os.getenv('SITE_BROWSER') != 'firefox':
                raise
    html = await render(site, url)
    return await asyncio.to_thread(parse, site, html)
