import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
import unicodedata
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler

from sites import Item, hryvnia, pages, scan

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state'
INTERVAL = {'olx': 180, 'prom': 600, 'shafa': 900}
REPEAT = 'Схожий повтор'


def photo_price(rule, group, text):
    if group not in rule.get('photo_price_groups', []):
        return None
    caption = unicodedata.normalize('NFKC', text).strip()
    m = re.fullmatch(r'(?i)(?:(?:ціна|цена)\s*[:–-]?\s*)?(\d{1,3} ?\d{3})\s*(?:грн\.?|₴|uah)?', caption)
    if m:
        price = int(m[1].replace(' ', ''))
        if rule.get('photo_min_uah', 1) <= price <= (rule.get('photo_max_uah') or rule.get('budget_uah') or 0):
            return price
    return None


def norm(text):
    value = ''.join(x for x in unicodedata.normalize('NFKC', text).casefold() if x.isalnum())
    return value.translate(str.maketrans('тхс', 'txc'))


def matches(rule, text):
    value = norm(text)
    def hit(words):
        return any(norm(word) and norm(word) in value for word in words)
    return (hit(rule['any']) and (not rule.get('require') or hit(rule['require']))
            and not hit(rule.get('exclude', [])))


def read_config(path=None):
    if path is None and os.getenv('WATCH_JSON'):
        try:
            cfg = json.loads(os.environ['WATCH_JSON'])
        except json.JSONDecodeError:
            raise SystemExit('Invalid WATCH_JSON') from None
    else:
        path = path or ROOT / 'watch.json'
        if not path.is_file():
            raise SystemExit('Create watch.json from watch.example.json before running tiltPing.')
        cfg = json.loads(path.read_text(encoding='utf-8'))
    rules = [x for x in cfg['searches'] if x.get('enabled', True)]
    groups = {g.lstrip('@').lower() for g in cfg['groups']}
    if not all(re.fullmatch('[a-z][a-z0-9_]{3,31}', g) for g in groups):
        raise ValueError('Use public group names without URLs')
    if not rules or len({x['name'] for x in rules}) != len(rules):
        raise ValueError('Enable searches with unique names')
    jobs = {}
    for rule in rules:
        for page in pages(rule):
            jobs.setdefault(page, []).append(rule)
        if not any(norm(w) for w in rule['any']):
            raise ValueError('Missing keywords')
    return rules, groups, jobs


def alert(rule, item, drop=False):
    # Never relay arbitrary seller text or URLs from Telegram.
    label = 'Зниження ціни' if drop else 'Новий збіг'
    flags = []
    title = item.title
    if item.key.startswith('tg/'):
        flags.append('@' + item.url.split('/')[-2])
    else:
        flags.append(item.key.split('/')[0].upper())
    if re.search(r'(?i)продан[оийаі]|sold\b', title):
        flags.append('є згадка про продаж у минулому')
    if re.search(r'(?i)\b(?:куплю|шукаю|ищу|придбаю)\b', title):
        flags.append('можливо, шукають')
    if rule['name'] == 'TX16S' and re.search(r'(?i)чохол|стік|перемикач|підвіси|тумблер|акумулятор|кейс|для пульта|корпус', title):
        flags.append('можливий аксесуар')
    for flag in rule.get('flags', []):
        if flag['all'] and all(norm(word) in norm(title) for word in flag['all']):
            flags.append(flag['label'])
    if item.price and rule.get('budget_uah') and item.price <= rule['budget_uah']:
        flags.append('у межах бюджету')
    price = f'≈ {item.price:,} грн'.replace(',', ' ') if item.price else 'ціна потребує уточнення'
    if item.key.startswith('tg/'):
        keywords = [s for s in ['MKII', 'MK2', 'MK3', 'MAX', 'ELRS', '4in1', 'AG01'] if norm(s) in norm(title)]
        summary = ' · '.join(keywords)
    else:
        summary = ' '.join(re.findall(r'[\w+–-]+', title))[:140]
    return '\n'.join(x for x in [f'{label} · {rule["name"]} · {price}', ' · '.join(flags), summary, item.url] if x)


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS seen (rule, k, price, PRIMARY KEY(rule,k));
            CREATE TABLE IF NOT EXISTS initialized (rule, url, PRIMARY KEY(rule,url));
            CREATE TABLE IF NOT EXISTS recent (digest PRIMARY KEY, ts);
            CREATE TABLE IF NOT EXISTS queue (id INTEGER PRIMARY KEY, text);
        """)

    def add(self, message):
        self.db.execute("INSERT INTO queue(text) VALUES (?)", (message,))

    def snapshot(self, rule, url, items):
        with self.db:
            name = rule['name']
            ready = self.db.execute('SELECT 1 FROM initialized WHERE rule=? AND url=?', (name, url)).fetchone()
            for item in items:
                if not matches(rule, item.title):
                    continue
                old = self.db.execute('SELECT price FROM seen WHERE rule=? AND k=?', (name, item.key)).fetchone()
                drop = bool(old and old[0] and item.price and item.price < old[0])
                if ready and (not old or drop):
                    self.add(alert(rule, item, drop))
                price = item.price or (old[0] if old else None)
                self.db.execute('INSERT OR REPLACE INTO seen VALUES (?,?,?)', (name, item.key, price))
            self.db.execute('INSERT OR IGNORE INTO initialized VALUES (?,?)', (name, url))

    def telegram(self, rules, group, msg_id, sender, text, photo=False):
        if not text or not re.fullmatch('[a-z][a-z0-9_]{3,31}', group) or msg_id <= 0:
            return
        now = int(time.time())
        for rule in rules:
            match = matches(rule, text)
            price = photo_price(rule, group, text) if photo and not match else None
            if not match and not price:
                continue
            item = Item(f'tg/{group}/{msg_id}', text, hryvnia(text), f'https://t.me/{group}/{msg_id}')
            cleaned = norm(text)
            identity = '' if len(cleaned) >= 75 else str(sender or group)
            digest = hashlib.sha256(json.dumps([rule['name'], identity, cleaned]).encode()).hexdigest()
            key = f'post/{rule["name"]}/{group}/{msg_id}'
            with self.db:
                self.db.execute('DELETE FROM recent WHERE ts < ?', (now - 86400,))
                if not self.db.execute('INSERT OR IGNORE INTO recent VALUES (?,?)', (key, now)).rowcount:
                    continue
                if price:
                    self.add(f'Фото без назви · {price} грн · модель невідома\n{item.url}')
                    continue
                fresh = self.db.execute('INSERT OR IGNORE INTO recent VALUES (?,?)', (digest, now)).rowcount
                self.add(('' if fresh else REPEAT + '\n') + alert(rule, item))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(method, data):
    request = Request('https://api.telegram.org/bot' + os.environ['BOT_TOKEN'] + '/' + method,
                      data=json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
    with build_opener(NoRedirect).open(request, timeout=25) as response:
        payload = json.load(response)
        if not payload.get('ok'):
            raise ValueError('Bot API error')
        return payload['result']


def send(text):
    target = os.getenv('CHANNEL_ID') or os.environ['CHAT_ID']
    if target.startswith('-'):
        info = api('getChat', {'chat_id': int(target)})
        if info.get('type') != 'channel' or info.get('username') or info.get('active_usernames'):
            raise ValueError('Expected a private channel')
    api('sendMessage', {'chat_id': int(target), 'text': text,
                        'disable_notification': text.startswith(REPEAT),
                        'link_preview_options': {'is_disabled': True}})


def pair():
    code = secrets.token_hex(8)
    print('Send this in a private chat with your new bot within two minutes:', '/start ' + code, flush=True)
    end = time.monotonic() + 120
    offset = 0
    while time.monotonic() < end:
        for update in api('getUpdates', {'timeout': 10, 'offset': offset}):
            offset = update['update_id'] + 1
            msg = update.get('message', {})
            if msg.get('chat', {}).get('type') == 'private' and msg.get('text') == '/start ' + code:
                print('CHAT_ID=' + str(msg['chat']['id']))
                return
    raise SystemExit('Pairing expired')


async def deliver(store):
    while True:
        row = store.db.execute('SELECT id,text FROM queue ORDER BY id LIMIT 1').fetchone()
        if row:
            try:
                await asyncio.to_thread(send, row[1])
            except Exception as exc:
                print('Bot API failed, retry in 60s', type(exc).__name__)
                await asyncio.sleep(60)
                continue
            with store.db:
                store.db.execute('DELETE FROM queue WHERE id=?', (row[0],))
        await asyncio.sleep(1.1)


async def watch(store, site, url, rules):
    failures = 0
    while True:
        try:
            items = await scan(site, url)
            for rule in rules:
                store.snapshot(rule, url, items)
            print(url, len(items), 'cards')
            if failures >= 3:
                with store.db:
                    store.add('Перевірку відновлено\n' + url)
            failures = 0
        except Exception as exc:
            failures += 1
            print(url, type(exc).__name__, 'failures', failures)
            if failures == 3:
                with store.db:
                    store.add('Три невдалі перевірки. Перевір джерело вручну\n' + url)
        await asyncio.sleep(min(3600, INTERVAL[site] * 2**min(4, failures)))


def client(live=True):
    from telethon import TelegramClient
    reader = TelegramClient(str(STATE / 'reader'), int(os.environ['API_ID']), os.environ['API_HASH'],
                            device_model='tiltPing reader',
                            receive_updates=live, sequential_updates=True)
    reader.session.save_entities = False
    return reader


async def listen(store, rules, groups):
    from telethon import events
    reader = client()
    await reader.connect()
    try:
        if not await reader.is_user_authorized():
            raise SystemExit('Run --login first or set READ_GROUPS=0')
        joined = {}
        async for dialog in reader.iter_dialogs():
            name = (getattr(dialog.entity, 'username', None) or '').lower()
            if name in groups and dialog.is_channel:
                joined[dialog.id] = name
        missing = groups - set(joined.values())
        print('Reading', sorted(joined.values()), 'Missing', sorted(missing))
        if missing:
            with store.db:
                store.add('Не підключено групи зі списку\n' + ', '.join(sorted(missing)))
        @reader.on(events.NewMessage(incoming=True, chats=list(joined)))
        async def on_post(event):
            if event.chat_id in joined:
                from telethon.tl.types import MessageMediaPhoto
                store.telegram(rules, joined[event.chat_id], event.id, event.sender_id, event.raw_text,
                               isinstance(event.media, MessageMediaPhoto))
        await reader.run_until_disconnected()
        raise ConnectionError('Telegram reader disconnected')
    finally:
        await reader.disconnect()


async def run_until_stopped(tasks, stop):
    running = [asyncio.create_task(job) for job in tasks]
    try:
        while not stop.exists():
            done, _ = await asyncio.wait(running, timeout=1, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
                raise RuntimeError('A monitor task stopped')
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)


async def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_mutually_exclusive_group()
    for action in ['once', 'probe', 'login', 'test', 'pair', 'stop', 'resume']:
        actions.add_argument('--' + action, action='store_true')
    args = parser.parse_args()
    stop = STATE / 'STOP'
    if args.stop:
        STATE.mkdir(exist_ok=True, mode=0o700)
        stop.touch()
        print('Stop requested. Restart requires --resume.')
        return
    if args.resume:
        stop.unlink(missing_ok=True)
        print('Pause cleared. Start the monitor separately.')
        return
    if stop.exists() and not args.probe:
        print('Paused. Run --resume to unlock.')
        return
    rules, groups, jobs = read_config()
    if args.probe:
        failed = False
        for (site, url), selected in jobs.items():
            try:
                items = await scan(site, url)
                hits = [i for i in items if any(matches(r, i.title) for r in selected)]
                print(url, len(items), 'cards,', len(hits), 'matches')
                for item in hits[:2]:
                    print(item.price, item.url)
            except Exception as exc:
                print(url, type(exc).__name__, str(exc)[:180])
                failed = True
        return int(failed)
    env = ROOT / '.env'
    if env.exists():
        for line in env.read_text().splitlines():
            key, _, val = line.partition('=')
            if key in ('BOT_TOKEN', 'CHAT_ID', 'CHANNEL_ID', 'READ_SITES', 'READ_GROUPS', 'API_ID', 'API_HASH'):
                os.environ.setdefault(key, val.strip())
    STATE.mkdir(exist_ok=True, mode=0o700)
    if args.login:
        reader = client()
        await reader.start()
        await reader.disconnect()
        print('Reader authorized')
        return
    if not re.fullmatch(r'\d+:[\w-]{20,}', os.getenv('BOT_TOKEN', '')):
        raise SystemExit('Configure BOT_TOKEN')
    if args.pair:
        try:
            await asyncio.to_thread(pair)
        except Exception as exc:
            raise SystemExit('Pairing failed: ' + type(exc).__name__) from None
        return
    if not re.fullmatch(r'[1-9]\d*', os.getenv('CHAT_ID','')):
        raise SystemExit('Configure BOT_TOKEN and a private CHAT_ID')
    if os.getenv('CHANNEL_ID') and not re.fullmatch(r'-100\d+', os.environ['CHANNEL_ID']):
        raise SystemExit('Use a private channel ID')
    if args.test:
        try:
            await asyncio.to_thread(send, 'Тест моніторингу · ' + ', '.join(r['name'] for r in rules))
        except Exception as exc:
            raise SystemExit('Test failed: ' + type(exc).__name__) from None
        return
    if os.getenv('READ_GROUPS') == '1' and not groups:
        raise SystemExit('Add public group usernames to watch.json or set READ_GROUPS=0.')
    if args.once:
        import batch
        selected = jobs if os.getenv('READ_SITES', '1') == '1' else {}
        reader = (lambda: client(live=False)) if os.getenv('READ_GROUPS') == '1' else None
        if not selected and not reader:
            raise SystemExit('Enable at least one source')
        with batch.exclusive(STATE):
            store = Store(STATE / 'watch.sqlite')
            try:
                return await batch.run(store, rules, groups, selected, stop,
                                       scan=scan, send=send, client=reader)
            finally:
                store.db.close()
    store = Store(STATE / 'watch.sqlite')
    tasks = [deliver(store)]
    if os.getenv('READ_GROUPS') == '1':
        tasks.append(listen(store, rules, groups))
    if os.getenv('READ_SITES', '1') == '1':
        tasks.extend(watch(store, site, url, selected) for (site, url), selected in jobs.items())
    if len(tasks) < 2:
        raise SystemExit('Enable at least one source')
    await run_until_stopped(tasks, stop)


if __name__ == '__main__':
    os.umask(0o077)
    raise SystemExit(asyncio.run(main()))
