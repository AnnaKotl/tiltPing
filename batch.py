"""One bounded scan per scheduler invocation. Persistent state lives in SQLite."""

import asyncio
import time
from contextlib import contextmanager

import monitor
from telethon.errors import FloodWaitError
from telethon.tl.types import MessageMediaPhoto


@contextmanager
def exclusive(state):
    # The OS releases the lock if the scheduler terminates the process.
    import fcntl
    with (state / 'batch.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Another scan is still active.') from None
        yield


def setup(store):
    store.db.executescript("""
        CREATE TABLE IF NOT EXISTS cursors (chat INTEGER PRIMARY KEY, last_id INTEGER);
        CREATE TABLE IF NOT EXISTS failures (source TEXT PRIMARY KEY, count INTEGER);
        CREATE TABLE IF NOT EXISTS cooldown (service TEXT PRIMARY KEY, until INTEGER);
    """)


def status(store, key, ok, label):
    with store.db:
        old = store.db.execute('SELECT count FROM failures WHERE source=?', (key,)).fetchone()
        count = old[0] if old else 0
        if ok:
            if count >= 3:
                store.add('Перевірку відновлено · ' + label)
            store.db.execute('DELETE FROM failures WHERE source=?', (key,))
        else:
            if count == 2:
                store.add('Три невдалі перевірки · ' + label)
            store.db.execute('INSERT OR REPLACE INTO failures VALUES (?,?)', (key, count + 1))


async def catch_up(reader, store, rules, dialog, name, stop):
    chat = dialog.id
    row = store.db.execute('SELECT last_id FROM cursors WHERE chat=?', (chat,)).fetchone()
    if row is None:
        latest = await reader.get_messages(dialog.entity, limit=1)
        with store.db:
            store.db.execute('INSERT INTO cursors VALUES (?,?)', (chat, latest[0].id if latest else 0))
        return
    # Read oldest first, so a partial run can resume without jumping over posts.
    async for msg in reader.iter_messages(dialog.entity, min_id=row[0], reverse=True, limit=500):
        if stop.exists():
            return
        if not msg.out:
            store.telegram(rules, name, msg.id, msg.sender_id, msg.raw_text,
                           isinstance(msg.media, MessageMediaPhoto),
                           posted_at=msg.date.timestamp() if getattr(msg, 'date', None) else None)
        with store.db:
            store.db.execute('UPDATE cursors SET last_id=max(last_id,?) WHERE chat=?', (msg.id, chat))


async def groups_once(reader, store, rules, groups, stop):
    cooldown = store.db.execute("SELECT until FROM cooldown WHERE service='telegram'").fetchone()
    if cooldown and cooldown[0] > time.time():
        return False
    reader.flood_sleep_threshold = 0
    pending = set(groups)
    success = True
    try:
        await reader.connect()
        if not await reader.is_user_authorized():
            raise RuntimeError('Run --login first')
        async for dialog in reader.iter_dialogs(ignore_migrated=True):
            if stop.exists():
                return False
            name = (getattr(dialog.entity, 'username', None) or '').lower()
            if name not in pending or not dialog.is_channel:
                continue
            pending.remove(name)
            try:
                await catch_up(reader, store, rules, dialog, name, stop)
                status(store, 'tg/' + name, True, '@' + name)
            except FloodWaitError:
                raise
            except Exception as exc:
                print('Group scan failed:', type(exc).__name__)
                status(store, 'tg/' + name, False, '@' + name)
                success = False
            if not pending:
                break
        for name in pending:
            status(store, 'tg/' + name, False, '@' + name)
        if pending:
            print(len(pending), 'configured groups unavailable')
        return success and not pending
    except FloodWaitError as exc:
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO cooldown VALUES ('telegram',?)",
                             (int(time.time()) + exc.seconds + 1,))
        print('Telegram requested a pause.')
        return False
    finally:
        await reader.disconnect()


async def flush(store, stop, send, limit=30, *, quiet_hours=False, after=0):
    for _ in range(limit):
        if quiet_hours and monitor.digest_due(time.time()):
            return True
        row = store.db.execute('SELECT id,text FROM queue WHERE id>? ORDER BY id LIMIT 1', (after,)).fetchone()
        if not row or stop.exists():
            return True
        try:
            await asyncio.to_thread(send, row[1])
        except Exception as exc:
            print('Delivery pending:', type(exc).__name__)
            return False
        with store.db:
            store.db.execute('DELETE FROM queue WHERE id=?', (row[0],))
        await asyncio.sleep(1.1)
    return True


async def run(store, rules, groups, jobs, stop, *, scan, send, client=None):
    setup(store)
    success = True
    for (site, url), selected in jobs.items():
        if stop.exists():
            return 0
        try:
            items = await asyncio.wait_for(scan(site, url), timeout=55)
            for rule in selected:
                store.snapshot(rule, url, items)
            print(site, len(items), 'cards')
            status(store, url, True, url)
        except Exception as exc:
            print(site, type(exc).__name__, str(exc).splitlines()[:1] if type(exc) is ValueError else "")
            status(store, url, False, url)
            success = False
    if client and not stop.exists():
        try:
            ok = await asyncio.wait_for(groups_once(client(), store, rules, groups, stop), timeout=120)
            status(store, 'reader', True, 'Telegram')
            success &= ok
        except Exception as exc:
            print('Reader unavailable:', type(exc).__name__)
            status(store, 'reader', False, 'Telegram')
            success = False
    delivered = await flush(store, stop, send) if send else True
    return int(not (success and delivered))
