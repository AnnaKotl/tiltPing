import asyncio
import re
import subprocess
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


@dataclass(frozen=True)
class Item:
    key: str
    title: str
    price: int | None
    url: str


SITES = {
    "olx": ("https://www.olx.ua/uk/list/q-{}/?search%5Border%5D=created_at%3Adesc", '[data-cy="l-card"]',
            'a[data-testid="card-title-link"]', '[data-testid="ad-price"]',
            r'/d/(?:uk/)?obyavlenie/[^/]+-ID([a-zA-Z0-9]+)\.html'),
    "prom": ("https://prom.ua/ua/{}.html", '[data-qaid="product_block"]',
             'a[data-qaid="product_link"]', '[data-qaid="product_price"]',
             r'/(?:ua/)?([pm]-?\d+)-[^/]+\.html'),
    "shafa": ("https://shafa.ua/uk/{}.xhtml", '[data-testid="productCard"]',
              'a[href]', None, r'/(?:[^/]+/)*(\d{6,})-[^/]+'),
}


def pages(rule):
    for site, (template, *_) in SITES.items():
        for slug in rule.get(site, []):
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', slug):
                raise ValueError(f"Invalid {site} slug")
            yield site, template.format(slug)


def hryvnia(text):
    values = re.findall(r'(?<![\d.,])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?\s*(?:грн|₴|uah)', text, re.I)
    return int(''.join(values[0].split())) if len(values) == 1 else None


def parse(site, html):
    template, card, anchor, price, pattern = SITES[site]
    root = BeautifulSoup(html, 'html.parser')
    found = {}
    for row in root.select(card):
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
        amount = hryvnia(node.get_text(' ', strip=True)) if node else None
        key = site + "/" + match[1]
        found[key] = Item(key, title, amount, 'https://' + url.netloc + url.path)
    if not found:
        raise ValueError(f"{site} returned no recognizable cards")
    return list(found.values())


def fetch(url):
    # No redirects, credentials, downloads or links from listings.
    return subprocess.check_output(['curl', '-q', '--silent', '--show-error', '--fail',
                                    '--compressed', '--max-time', '25', '--max-filesize',
                                    '10000000', '--proto', '=https', url]).decode()


async def shafa(url):
    from playwright.async_api import async_playwright

    async def restrict(route):
        req = route.request
        u = urlsplit(req.url)
        allowed = u.scheme == 'https' and u.netloc in ('shafa.ua', 'shafa.c.prom.st')
        if allowed and (req.url == url or req.resource_type in ('script', 'fetch', 'xhr', 'stylesheet')):
            await route.continue_()
        else:
            await route.abort()

    async with async_playwright() as engine:
        browser = await engine.chromium.launch(chromium_sandbox=True)
        try:
            page = await browser.new_page(accept_downloads=False, service_workers="block")
            await page.route("**/*", restrict)
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_selector(SITES['shafa'][1] + ' a[href]', timeout=15000)
            return await page.content()
        finally:
            await browser.close()


async def scan(site, url):
    html = await shafa(url) if site == 'shafa' else await asyncio.to_thread(fetch, url)
    return await asyncio.to_thread(parse, site, html)
