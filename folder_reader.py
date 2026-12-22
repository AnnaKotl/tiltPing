"""Read explicitly selected public Telegram peers in one user folder."""

import argparse
import asyncio
import getpass
import json
import os
import re
import sys
import time
from datetime import datetime
from types import SimpleNamespace

from telethon import functions, types, utils
from telethon.errors import FloodWaitError

import batch
import monitor
import searches


class FolderUnavailable(Exception):
    pass


def select_folder(filters, title, expected_id=None):
    found = []
    for f in filters:
        name = getattr(f, 'title', None)
        if getattr(name, 'text', name) == title:
            found.append(f)
    if len(found) != 1 or (expected_id is not None and found[0].id != expected_id):
        raise FolderUnavailable('Expected exactly one matching Telegram folder with the original ID.')
    return found[0]


async def sources(reader, title, expected_id=None):
    result = await reader(functions.messages.GetDialogFiltersRequest())
    folder = select_folder(result.filters, title, expected_id)
    excluded = {p.channel_id for p in getattr(folder, 'exclude_peers', [])
                if isinstance(p, types.InputPeerChannel)}
    peers = {p.channel_id: p for p in folder.pinned_peers + folder.include_peers
             if isinstance(p, types.InputPeerChannel) and p.channel_id not in excluded}
    selected = {}
    if peers:
        inputs = [types.InputChannel(p.channel_id, p.access_hash) for p in peers.values()]
        for offset in range(0, len(inputs), 100):
            data = await reader(functions.channels.GetChannelsRequest(inputs[offset:offset+100]))
            for channel in data.chats:
                if not isinstance(channel, types.Channel) or channel.id not in peers:
                    continue
                if channel.left or channel.scam or channel.fake or not (channel.broadcast or channel.megagroup):
                    continue
                name = (channel.username or next((u.username for u in channel.usernames or []
                                                  if u.active), '')).lower()
                if re.fullmatch('[a-z][a-z0-9_]{3,31}', name):
                    peer = peers[channel.id]
                    selected[name] = SimpleNamespace(id=utils.get_peer_id(peer), entity=peer)
    return folder.id, selected


async def scan_folder(reader, store, rules, folder, stop):
    _, dialogs = await sources(reader, folder['title'], folder['id'])
    print('Public sources:', len(dialogs), flush=True)
    if not dialogs:
        raise FolderUnavailable('No eligible public groups or channels.')
    failed = 0
    initial = store.db.execute('SELECT COUNT(*) FROM queue').fetchone()[0]
    for name, dialog in dialogs.items():
        if stop.exists():
            return False
        try:
            await batch.catch_up(reader, store, rules, dialog, name, stop)
            batch.status(store, 'tg/' + name, True, '@' + name)
        except FloodWaitError:
            raise
        except Exception as exc:
            print('Source unavailable:', type(exc).__name__)
            batch.status(store, 'tg/' + name, False, '@' + name)
            failed += 1
    if not stop.exists():
        queued = store.db.execute('SELECT COUNT(*) FROM queue').fetchone()[0]
        searches.save(stop.parent / 'last-scan.json', dict(time=int(time.time()), total=len(dialogs),
                                                          ok=len(dialogs)-failed, added=queued-initial))
    return failed == 0


def hidden(label, pattern):
    if not sys.stdin.isatty():
        raise SystemExit('Open the setup command in a private terminal.')
    value = getpass.getpass(label + ' (hidden): ').strip()
    if not re.fullmatch(pattern, value):
        raise SystemExit('Invalid ' + label + '. Run setup again.')
    return value


def save_private(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False) + '\n')
    temp.chmod(0o600)
    temp.replace(path)


def credential(key, pattern):
    value = os.getenv(key, '').strip()
    if not value:
        return hidden('Telegram ' + key, pattern)
    if not re.fullmatch(pattern, value):
        raise SystemExit('Invalid ' + key + ' in .env')
    return value


async def setup(title, config):
    api_id = credential('API_ID', r'[1-9]\d{0,9}')
    api_hash = credential('API_HASH', r'[a-fA-F0-9]{32}')
    os.environ.update(API_ID=api_id, API_HASH=api_hash)
    client = monitor.client(live=False)
    try:
        await client.start(phone=lambda: hidden('Phone with country code', r'\+\d{7,15}'),
                           code_callback=lambda: hidden('Telegram login code', r'\d{4,10}'),
                           password=lambda: getpass.getpass('Telegram 2FA password (hidden): '))
        if (await client.get_me()).id != int(os.environ['CHAT_ID']):
            raise SystemExit('This Telegram account does not match the paired private bot chat.')
        folder_id, dialogs = await sources(client, title)
        if not dialogs:
            raise FolderUnavailable('No public groups or channels explicitly included.')
        print('Eligible public sources:', len(dialogs))
        print(' '.join('@' + n for n in sorted(dialogs)))
        save_private(config, dict(title=title, id=folder_id, api_id=api_id, api_hash=api_hash))
    finally:
        await client.disconnect()


async def once(store, rules, folder, stop):
    row = store.db.execute("SELECT until FROM cooldown WHERE service='telegram'").fetchone()
    if row and row[0] > time.time():
        print('Telegram cooldown active.')
        return 1
    os.environ.update(API_ID=folder['api_id'], API_HASH=folder['api_hash'])
    client = monitor.client(live=False)
    client.flood_sleep_threshold = 0
    ok = False
    try:
        async with asyncio.timeout(240):
            await client.connect()
            me = await client.get_me()
            if not me or me.id != int(os.environ['CHAT_ID']):
                raise RuntimeError('Check authorization.')
            ok = await scan_folder(client, store, rules, folder, stop)
            batch.status(store, 'reader', True, 'Telegram')
    except FloodWaitError as exc:
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO cooldown VALUES ('telegram',?)",
                             (int(time.time()) + exc.seconds + 1,))
        print('Telegram requested a pause.')
    except Exception as exc:
        print('Reader unavailable:', type(exc).__name__)
        batch.status(store, 'reader', False, 'Telegram')
    finally:
        await client.disconnect()
    if hasattr(store, 'release') and not stop.exists():
        store.release(ok)
    sent = await batch.flush(store, stop, monitor.send, quiet_hours=hasattr(store, "upload"))
    print('Scan complete.' if sent and ok else 'Scan incomplete.', flush=True)
    return int(not (sent and ok))


async def main():
    args = argparse.ArgumentParser()
    args.add_argument('--setup', metavar='FOLDER')
    options = args.parse_args()
    state = monitor.STATE
    state.mkdir(mode=0o700, exist_ok=True)
    stop = state / 'STOP'
    if stop.exists():
        print('Paused.')
        return 0
    config = state / 'folder.json'
    env = dict(line.split('=', 1) for line in (monitor.ROOT / '.env').read_text().splitlines()
               if '=' in line)
    if not re.fullmatch(r'[1-9]\d*', env.get('CHAT_ID', '')) or not re.fullmatch(
            r'\d+:[\w-]{20,}', env.get('BOT_TOKEN', '')):
        raise SystemExit('Pair the bot with your private chat first.')
    os.environ.update(BOT_TOKEN=env['BOT_TOKEN'], CHAT_ID=env['CHAT_ID'], CHANNEL_ID='')
    if not options.setup and (state / 'sync.json').exists():
        import owner_sync
        return await owner_sync.run(config, stop, once)
    rules = searches.active(monitor.ROOT, state)
    with batch.exclusive(state):
        if options.setup:
            return await setup(options.setup, config)
        if not config.exists():
            raise SystemExit('Run folder setup first.')
        if (state / 'history-wait.json').exists() and json.loads((state / 'history-wait.json').read_text()) > time.time():
            print('Telegram cooldown active.')
            return 1
        store = monitor.Store(state / 'watch.sqlite')
        try:
            batch.setup(store)
            return await once(store, rules, json.loads(config.read_text()), stop)
        finally:
            store.db.close()


if __name__ == '__main__':
    os.umask(0o077)
    print(datetime.now().isoformat(timespec='seconds'), flush=True)
    try:
        raise SystemExit(asyncio.run(main()))
    except FolderUnavailable as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('Reader failed: ' + type(exc).__name__) from None
