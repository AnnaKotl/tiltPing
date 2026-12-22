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
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.request import Request, build_opener, HTTPRedirectHandler

from sites import Item, hryvnia, pages, scan

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state'
INTERVAL = {'olx': 180, 'prom': 600, 'shafa': 900}
REPEAT = 'Схожий повтор'
KYIV = ZoneInfo("Europe/Kyiv")


def digest_due(timestamp):
    local = datetime.fromtimestamp(timestamp, KYIV)
    if 1 <= local.hour < 8:
        return int(local.replace(hour=8, minute=0, second=0, microsecond=0).timestamp())
    return 0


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


RADIOS = {
    'TX16S': ['TX16S', 'TX16С'],
    'TX15': ['TX15'],
    'TX12': ['TX12'],
    'Pocket': ['Pocket', 'Покет', 'Покєт'],
    'Boxer': ['Boxer', 'Боксер'],
}
GENERATIONS = ('', 'MK2', 'MK3')
PROTOCOLS = ('', 'ELRS', '4-in-1', 'Без ELRS')
MODEL_PATTERNS = {
    'TX16S': r'[tт][\s_-]*[xх][\s_-]*16[\s_-]*[sс]',
    'TX15': r'[tт][\s_-]*[xх][\s_-]*15',
    'TX12': r'[tт][\s_-]*[xх][\s_-]*12',
    'Pocket': r'pocket(?!book)|пок[еє]т(?!бук)',
    'Boxer': r'boxer|боксер(?!ськ|ск)',
}
MODELS = {k: re.compile(r'(?<![0-9])(?:' + v + r')(?!\d)', re.I) for k, v in MODEL_PATTERNS.items()}
ELRS = r'(?:[eеє][\s.-]*[lл][\s.-]*[rр][\s.-]*[sс]|express[\s-]*lrs)'
NEGATED = re.compile(
    r'\b(?:без|no|without|не)\s+(?:(?:вбудованого|встроенного|модуля|internal)\s+)*' + ELRS
    + '|' + ELRS + r'\s*(?:нема[є]?|відсутн\w*|нет)\b'
)
MULTI = re.compile(r'4[\s-]*(?:in|в|у)[\s-]*1(?!\d)')


def radio_specs(title):
    text = unicodedata.normalize('NFKC', title).casefold().replace('і', 'i')
    gens = set()
    for v in re.findall(r'(?:[mм][kк]|mark)[\s._-]*(iii|ii|[23])(?![i\d])', text):
        gens.add('MK2' if v in ('ii', '2') else 'MK3')
    protocols = set()
    if NEGATED.search(text):
        protocols.add('Без ELRS')
    if re.search(ELRS, NEGATED.sub('', text)):
        protocols.add('ELRS')
    if MULTI.search(text):
        protocols.add('4-in-1')
    return gens, protocols


def mixed_radios(title):
    other = re.search(r'\b(?:[ag]x[\s-]*1[25]|zorro|jumper|t20|t14|tx10|mt12)\b', title, re.I)
    return int(bool(other)) + sum(bool(p.search(title)) for p in MODELS.values()) > 1


def group_price(rule, title):
    text = title.casefold()
    if re.search(r'\b(?:в асортименті|в ассортименте|різні моделі|разные модели|ціни від|цены от|starting at)\b', text):
        return True
    if not radio_search(rule):
        return False
    gens, protocols = radio_specs(text)
    return (mixed_radios(text) or len(gens) > 1
            or ('ELRS' in protocols and '4-in-1' in protocols
                and not re.search(r'зовнішн|внешн|external', text))
            or bool(re.search(r'\b(?:пульти|пульты|пультів|пультов|transmitters)\b', text))
            or bool(re.search(r'\b(?:mk|мк)\s*(2|3|iii|ii)\s*[,+/]\s*(?:mk|мк)\s*\1\s*[mм][аa][хx]\b', text)))


def price_change(rule, item, old):
    if group_price(rule, item.title):
        return False, None
    previous = old[0] if old else None
    return bool(previous and item.price and item.price < previous), item.price or previous


def radio_notes(radio, title):
    model = radio['model']
    notes = []
    gens, protocols = radio_specs(title)
    if model in ('Pocket', 'Boxer') and not protocols and not re.search(
            r'radio[\s-]*master|радіомастер|радиомастер|пульт|апаратура|fpv|edgetx|gimbal', title):
        notes.append('уточни, чи це пульт RadioMaster')
    for key, label, found in [('generation', 'покоління', gens), ('protocol', 'модуль', protocols)]:
        want = radio.get(key)
        if not want:
            continue
        if not found:
            notes.append(f'не вказано {label} ({want})')
        elif key == 'protocol' and 'ELRS' in found and (
                len(found) > 1 or re.search(r'зовнішн|внешн|external|під elrs', title)):
            notes.append('уточни вбудований модуль')
        elif len(found) > 1 and key == 'generation':
            notes.append('вказано кілька поколінь')
        elif want not in found and not (want == 'Без ELRS' and '4-in-1' in found):
            notes.append(f'вказано {sorted(found)[0]}, бажано {want}')
    return notes


def matches(rule, text):
    value = norm(text)
    def hit(words):
        return any(norm(word) and norm(word) in value for word in words)
    radio = rule.get('radio')
    main = bool(MODELS[radio['model']].search(unicodedata.normalize('NFKC', text))) if radio else hit(rule['any'])
    return (main and (not rule.get('require') or hit(rule['require']))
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


PIN = '📍'
MAYBE = '▫️'
UNKNOWN = 'ціна потребує уточнення'
CHECK = 'Потрібно уточнити'


def radio_search(rule):
    if rule.get('radio'):
        return True
    # A model can also be a compatibility keyword in an accessory search.
    aliases = {'tx16s', 'tx16c', 'radiomastertx16s', 'radiomastertx16c'}
    variants = {'mk2', 'mk3', 'mkii', 'mkiii', 'elrs', 'max', 'ag01', '4in1', 'm2'}
    return (norm(rule['name']) in aliases
            and all(norm(term) in aliases for term in rule.get('any', []))
            and all(norm(term) in variants for term in rule.get('require', [])))


def match_notes(rule, item, *, grouped=None):
    title = item.title.casefold()
    notes = []
    if re.search(r'\b(?:продан[оийаі]|sold)\b', title):
        notes.append('є згадка про продаж у минулому')
    if re.search(r'\b(?:куплю|шукаю|ищу|придбаю|wtb)\b', title):
        notes.append('можливо, шукають')
    if re.search(r'на запчастини|на запчасти|під ремонт|несправн|не працює|for parts', title):
        notes.append('можлива несправність')
    if grouped is None:
        grouped = group_price(rule, title)
    if grouped:
        target = (rule.get('radio') or {}).get('model') or rule['name']
        notes.append(f'Групове оголошення · перевір ціну для {target} в описі')
    if radio_search(rule):
        radio = rule.get('radio') or {'model': 'TX16S'}
        if not grouped:
            notes.extend(radio_notes(radio, title))
        if radio['model'] == 'TX16S' and item.price and item.price <= 1000:
            notes.append('низька ціна для TX16S, можливо, запчастина')
        elif re.search(r'для (?:пульта|апаратури|radiomaster|[tт][xх]|boxer|боксер|pocket|пок[еє]т)|підходить до|'
                       r'сумісн\w* з (?:пультом|radiomaster|[tт][xх])|'
                       r'запчастин|захисн\w* (?:скло|плівка)|stick end|'
                       r'^\W*(?:продам\s+)?(?:чохол|стік|перемикач|підвіси|тумблер|акумулятор|'
                       r'кейс|корпус|плата|тримач|кріплення|mount|holder|case|gimbal|зовнішній модуль|модуль)|'
                       r'(?:tx\s*-?\s*(?:16[sс]|12|15)|radiomaster|pocket|boxer|боксер|пок[еє]т)\s+(?:case|чохол|корпус|кейс|плата|тримач|mount|holder)\b', title):
            notes.append('можливий аксесуар')
    for flag in rule.get('flags', []):
        if flag['all'] and all(norm(word) in norm(title) for word in flag['all']):
            notes.append(flag['label'])
    return notes


def alert(rule, item, drop=False, *, stale=False, repeated=False):
    # Only allowlisted model tokens and the post permalink leave the Telegram reader.
    tg = item.key.startswith('tg/')
    grouped = group_price(rule, item.title)
    notes = match_notes(rule, item, grouped=grouped)
    strong = bool(item.price and not (notes or stale or repeated))
    name = rule['name']
    if tg:
        source = '@' + item.url.split('/')[-2]
        model = next((v for v in rule.get('any', []) if norm(v) in norm(item.title)
                      and any(c.isdigit() for c in v) and norm(v) not in norm(name)
                      and re.fullmatch(r'[a-zA-Z0-9 -]{2,32}', v)), None)
        if model:
            name += ' ' + model
        tokens = ('MKIII', 'MKII', 'MK2', 'MK3', 'MAX', 'ELRS', '4in1', 'AG01')
        if radio_search(rule):
            name = (rule.get('radio') or {}).get('model', 'TX16S')
            gens, protocols = radio_specs(item.title)
            tokens = ('MAX', 'AG01')
            if grouped:
                gens, protocols, tokens = set(), set(), ()
            if len(gens) == 1:
                gen = next(iter(gens))
                roman = 'MKII' if gen == 'MK2' else 'MKIII'
                name += ' ' + (roman if roman in item.title.upper() else gen)
            if len(protocols) == 1:
                name += ' ' + next(iter(protocols))
        name += ''.join(' ' + token for token in tokens
                        if re.search(r'(?i)\b' + token + r'\b', item.title) and norm(token) not in norm(name))
    else:
        source = item.key.split('/')[0].upper()
        name = ' '.join(re.findall(r'[\w+–-]+', item.title))[:120].strip() or name
    price = f'{item.price:,} грн'.replace(',', ' ') if item.price else UNKNOWN
    heading = f'{PIN if strong else MAYBE} {name} · {UNKNOWN if grouped else price}'
    meta = [source]
    if grouped and item.price:
        meta.append(('Ціна в дописі' if tg else 'Ціна картки') + ' · ' + price)
    if drop and not grouped:
        meta.append('Зниження ціни')
    if strong and rule.get('budget_uah') and item.price <= rule['budget_uah']:
        meta.append('у межах бюджету')
    if not tg and norm(rule['name']) not in norm(name):
        meta.append(rule['name'])
    reason = ' · '.join(([CHECK] if item.price and not grouped else []) + notes) if notes else ''
    return '\n'.join(x for x in [heading, reason, ' · '.join(meta), item.url] if x)


def public_card(text):
    if not isinstance(text, str) or not 0 < len(text) <= 1000:
        return False
    body, _, url = text.rpartition('\n')
    return (body.removeprefix(REPEAT + '\n').startswith((PIN + ' ', MAYBE + ' '))
            and '://' not in body and re.fullmatch(r'https://t\.me/[a-z][a-z0-9_]{3,31}/[1-9]\d{0,18}', url) is not None)


def listing_entities(text):
    """Style only generated listing lines. Telegram offsets count UTF-16 units."""
    def size(value):
        return len(value.encode('utf-16-le')) // 2

    entities = []
    offset = 0
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        def span(kind, start, value):
            if value:
                entities.append(dict(type=kind, offset=offset + size(line[:start]), length=size(value)))
        heading = re.fullmatch(r'(?:\d{2}\.\d{2} \d{2}:\d{2} · )?(📍|▫️) (.+?) · ([\d ]+ грн|ціна потребує уточнення)(?: · було .*)?', line)
        if heading:
            marker, name, price = heading.groups()
            span('bold' if marker == PIN else 'italic', heading.start(2), name)
            span('underline' if price == UNKNOWN else 'bold', heading.start(3), price)
        elif 'Групове оголошення · ' in line:
            span('underline', line.index('Групове оголошення'), 'Групове оголошення')
        elif line.startswith(CHECK + ' · '):
            span('underline', 0, CHECK)
            span('italic', len(CHECK)+3, line[len(CHECK)+3:])
        elif line.startswith('🕓 Збережено '):
            span('italic', 0, line)
        offset += size(raw)
    return entities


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
                drop, price = price_change(rule, item, old)
                if ready and (not old or drop):
                    self.add(alert(rule, item, drop))
                self.db.execute('INSERT OR REPLACE INTO seen VALUES (?,?,?)', (name, item.key, price))
            self.db.execute('INSERT OR IGNORE INTO initialized VALUES (?,?)', (name, url))

    def telegram(self, rules, group, msg_id, sender, text, photo=False, *, posted_at=None):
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
                    self.add(f'{MAYBE} Фото без назви · {price:,} грн\n{CHECK} · модель невідома\n{item.url}'.replace(',', ' '))
                    continue
                fresh = self.db.execute('INSERT OR IGNORE INTO recent VALUES (?,?)', (digest, now)).rowcount
                self.add(('' if fresh else REPEAT + '\n') + alert(rule, item, repeated=not fresh))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(method, data):
    if method in ('sendMessage', 'editMessageText') and 'entities' not in data and 'parse_mode' not in data:
        entities = listing_entities(data.get('text', ''))
        if entities:
            data = dict(data, entities=entities)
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
