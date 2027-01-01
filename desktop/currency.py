"""Seller prices stay in their original currency. Only comparisons use NBU rates."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import http.client
import json
import re
import ssl
from zoneinfo import ZoneInfo

import certifi

import sites
from desktop.i18n import t

KYIV = ZoneInfo("Europe/Kyiv")
FOREIGN = ("USD", "EUR")
NUMBER = (
    r"(?:[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?"
    r"|[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{1,2})?"
    r"|(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]+)(?:[.,][0-9]{1,2})?)"
)
UNIT = r"(?:грн|UAH|₴|USD|\$|дол(?:ар(?:и|ів|а)?)?|EUR|€|євро|евро)"
# Don't join a model number or storage size to a price across lines.
QUOTE = re.compile(
    rf"(?<![\w.,])(?P<amount>{NUMBER})[ \t\u00a0\u202f]*(?P<unit>{UNIT})(?!\w|[ \t]+[0-9])"
    rf"|(?<!\w)(?P<prefix>{UNIT})[ \t\u00a0\u202f]*(?P<number>{NUMBER})(?!\w|[.,]\d)",
    re.I,
)


@dataclass(frozen=True)
class Offer(sites.Item):
    price: int | float | None
    currency: str = "UAH"


def code(item):
    return getattr(item, "currency", "UAH")


def parse(text):
    prices = []
    for match in QUOTE.finditer(text):
        value = match["amount"] or match["number"]
        unit = (match["unit"] or match["prefix"]).lower()
        if unit in ("грн", "₴", "uah"):
            currency = "UAH"
        elif unit in ("usd", "$") or unit.startswith("дол"):
            currency = "USD"
        else:
            currency = "EUR"
        before = text[: match.start()]
        after = text[match.end() :]
        if re.search(r"\d\s*[-–—]\s*$", before) or re.match(r"\s*[-–—]\s*\d", after):
            return None, "UAH"
        # A model or capacity followed by a three-digit sum is ambiguous.
        if (
            match["amount"]
            and len(value.split()) > 1
            and (
                re.search(r"(?:iphone|айфон|galaxy|pixel|ps)\s*$", before, re.I)
                or (
                    before.strip()
                    and currency != "UAH"
                    and value.split()[0] in {"128", "256", "512"}
                )
            )
        ):
            return None, "UAH"
        raw = "".join(value.split())
        if re.search(r"[.,]\d{1,2}$", raw):
            whole, fraction = re.split(r"[.,](?=\d{1,2}$)", raw)
            raw = whole.replace(",", "").replace(".", "") + "." + fraction
        else:
            raw = raw.replace(",", "").replace(".", "")
        if len(raw) > 12:
            return None, "UAH"
        number = Decimal(raw)
        if not 0 < number <= 999_999_999:
            return None, "UAH"
        prices.append((int(number) if number == int(number) else float(number), currency))
    # A second amount may be shipping, an instalment, or a different product.
    return prices[0] if len(prices) == 1 else (None, "UAH")


def offer(key, title, raw, url):
    amount, currency = parse(raw)
    return Offer(key, title, amount, url, currency)


def decode(body, day):
    entries = json.loads(body, parse_float=Decimal)
    if not isinstance(entries, list):
        raise ValueError("Invalid rates")
    quotes = {}
    for row in entries:
        if not isinstance(row, dict):
            raise ValueError("Invalid rate entry")
        cc = row.get("cc")
        if cc not in FOREIGN:
            continue
        rate = row.get("rate")
        if (
            cc in quotes
            or row.get("exchangedate") != day.strftime("%d.%m.%Y")
            or type(rate) not in (int, Decimal)
            or not 0 < rate < 10000
        ):
            raise ValueError("Invalid rate or date")
        quotes[cc] = Decimal(rate)
    if quotes.keys() != set(FOREIGN):
        raise ValueError("Incomplete rates")
    return quotes


def fetch(day):
    # Fixed public endpoint, no listing, chat, budget or account parameters.
    conn = http.client.HTTPSConnection(
        "bank.gov.ua", timeout=6, context=ssl.create_default_context(cafile=certifi.where())
    )
    try:
        conn.request(
            "GET",
            f"/NBUStatService/v1/statdirectory/exchange?date={day:%Y%m%d}&json",
            headers={"Accept": "application/json", "User-Agent": "tiltPing-Desktop"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Rates unavailable")
        body = response.read(128001)
        if len(body) > 128000:
            raise ValueError("Oversized response")
        return decode(body, day)
    finally:
        conn.close()


class Rates:
    """One shared daily request. Background workers never access SQLite."""

    def __init__(self, db):
        self.pending = None
        self.retry = 0
        self.quotes = {}
        self.day = None
        self.today = datetime.now(KYIV).date()
        db.execute("""CREATE TABLE IF NOT EXISTS nbu_rates(
            id INTEGER PRIMARY KEY CHECK(id=1), day TEXT, usd TEXT, eur TEXT)""")
        cached = db.execute("SELECT day,usd,eur FROM nbu_rates").fetchone()
        if cached:
            try:
                quotes = {"USD": Decimal(cached[1]), "EUR": Decimal(cached[2])}
                if all(quote.is_finite() and 0 < quote < 10000 for quote in quotes.values()):
                    self.day = date.fromisoformat(cached[0])
                    self.quotes = quotes
            except (InvalidOperation, TypeError, ValueError):
                pass  # Ignore a damaged cache and refresh it on demand.

    def usable(self):
        return self.day is not None and 0 <= (self.today - self.day).days <= 7

    def uah(self, amount, cc):
        if amount is None or cc == "UAH":
            return amount
        if not self.usable() or cc not in self.quotes:
            return None
        value = Decimal(str(amount)) * self.quotes[cc]
        return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    def set_date(self, now):
        self.today = datetime.fromtimestamp(now, KYIV).date()

    def ready(self, db, now, background):
        self.set_date(now)
        if self.pending:
            day, future = self.pending
            if not future.done():
                return False
            self.pending = None
            quotes = future.result()
            if quotes and day == self.today:
                with db:
                    db.execute(
                        "INSERT OR REPLACE INTO nbu_rates VALUES(1,?,?,?)",
                        (day.isoformat(), str(quotes["USD"]), str(quotes["EUR"])),
                    )
                self.day, self.quotes = day, quotes
            elif day == self.today:
                self.retry = now + 900
        if self.day == self.today or now < self.retry:
            return True
        self.pending = self.today, background(fetch, self.today)
        return False

    def hint(self, amount, cc):
        converted = self.uah(amount, cc)
        if converted is None:
            return t("Курс НБУ недоступний. Ціну не враховано в бюджеті.")
        number = f"{converted:,.2f}".replace(",", " ").removesuffix(".00")
        return t(
            "≈ {value} грн · НБУ {day} · 1 {cc} ≈ {rate} грн",
            value=number,
            day=self.day.strftime("%d.%m.%Y"),
            cc=cc,
            rate=str(self.quotes[cc]),
        )
