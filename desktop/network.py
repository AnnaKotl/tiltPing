"""Public first pages only. No cookies, account, redirects or persistent cache."""

import http.client
import json
import re
import ssl
import time
from urllib.parse import urlsplit

import certifi

import sites
import subscriptions
from desktop import currency

LIMIT = 10_000_000
HOSTS = {"olx": "www.olx.ua", "prom": "prom.ua"}


def fetch(site, url):
    target = urlsplit(url)
    if target.scheme != "https" or target.netloc != HOSTS[site]:
        raise ValueError("Unexpected host")
    context = ssl.create_default_context(cafile=certifi.where())
    conn = http.client.HTTPSConnection(target.hostname, timeout=15, context=context)
    deadline = time.monotonic() + 25
    try:
        path = target.path + ("?" + target.query if target.query else "")
        conn.request("GET", path, headers={"User-Agent": "tiltPing/1.0", "Accept": "text/html"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        body = bytearray()
        while chunk := response.read1(65536):
            if len(body) + len(chunk) > LIMIT or time.monotonic() > deadline:
                raise ValueError("Response limit")
            body.extend(chunk)
        return sites.parse(site, body.decode("utf-8"), make_item=currency.offer)
    finally:
        conn.close()


def probe():
    failed = False
    for site, url in subscriptions.pages(
        {"name": "iPhone 17 Pro", "any": ["iPhone 17 Pro"], "sources": list(HOSTS)}
    ):
        try:
            print(site, len(fetch(site, url)))
        except (OSError, ValueError, http.client.HTTPException) as exc:
            print(site, type(exc).__name__, str(exc)[:70])
            failed = True
    return int(failed)


def telegram(token, method, payload):
    if not re.fullmatch(r"[0-9]{5,20}:[A-Za-z0-9_-]{25,100}", token):
        raise ValueError("Invalid token")
    conn = http.client.HTTPSConnection(
        "api.telegram.org", timeout=12, context=ssl.create_default_context(cafile=certifi.where())
    )
    try:
        conn.request(
            "POST",
            f"/bot{token}/{method}",
            json.dumps(payload).encode(),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Telegram unavailable")
        data = json.loads(response.read(2_000_000))
        if not data.get("ok"):
            raise ValueError("Telegram refused")
        return data["result"]
    finally:
        conn.close()


def pair(token, code):
    updates = telegram(token, "getUpdates", {"timeout": 0, "limit": 100})
    for update in updates:
        msg = update.get("message", {})
        chat = msg.get("chat", {})
        if (
            msg.get("text") == code
            and chat.get("type") == "private"
            and chat.get("id")
            and chat["id"] == msg.get("from", {}).get("id")
        ):
            return chat["id"]
    raise ValueError("Private code missing")


def notify(account, text):
    token, chat = account
    telegram(
        token,
        "sendMessage",
        {
            "chat_id": chat,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        },
    )
