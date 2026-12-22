"""One read-only folder preview with a separate in-memory alert queue."""

import asyncio
import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from telethon.errors import FloodWaitError
from telethon.tl.types import MessageMediaPhoto

import batch
import folder_reader
import monitor
from searches import PERIODS, save


class PreviewStopped(Exception):
    pass


def check(stop, cancelled):
    if stop.exists() or cancelled.is_set():
        raise PreviewStopped('Перевірку зупинено.')


async def collect(client, dialogs, rule, days, end, stop, cancelled):
    if days not in PERIODS or not dialogs:
        raise PreviewStopped('Перевір папку та період.')
    start = end - timedelta(days=days)
    store = monitor.Store(':memory:')
    results, failed = [], []
    count = 0
    try:
        for name, dialog in dialogs.items():
            check(stop, cancelled)
            try:
                async for msg in client.iter_messages(dialog.entity, offset_date=end + timedelta(seconds=1),
                                                      limit=None, wait_time=1):
                    check(stop, cancelled)
                    if msg.date < start:
                        break
                    if msg.out or msg.date > end:
                        continue
                    count += 1
                    store.telegram([rule], name, msg.id, msg.sender_id, msg.raw_text,
                                   isinstance(msg.media, MessageMediaPhoto))
                    row = store.db.execute('SELECT id, text FROM queue LIMIT 1').fetchone()
                    if row:
                        store.db.execute('DELETE FROM queue WHERE id=?', (row[0],))
                        results.append((msg.date, row[1]))
            except (PreviewStopped, FloodWaitError):
                raise
            except Exception as exc:
                print('Preview source failed:', type(exc).__name__, flush=True)
                failed.append(name)
    finally:
        store.db.close()
    check(stop, cancelled)
    results.sort(key=lambda row: (row[1].startswith(monitor.PIN), row[0]), reverse=True)
    title = (f'{rule["name"]} · {PERIODS[days]} · Telegram\n'
             f'Джерела {len(dialogs)-len(failed)}/{len(dialogs)} · Повідомлень {count} · Збігів {len(results)}')
    if failed:
        title += '\nНеповна перевірка · ' + ', '.join('@'+s for s in failed[:6])
    if not results:
        return [title + ('\nНемає результатів із перевірених джерел.' if failed else '\nЗбігів немає.')]
    return [title + '\n\n' + '\n\n'.join(
        dt.astimezone().strftime('%d.%m %H:%M') + ' · ' + text for dt, text in results[i:i+5]
    ) for i in range(0, len(results), 5)]


def check_cooldown(state):
    path = state / 'history-wait.json'
    until = json.loads(path.read_text()) if path.exists() else 0
    if (state / 'watch.sqlite').exists():
        db = sqlite3.connect((state / 'watch.sqlite').as_uri() + '?mode=ro', uri=True)
        try:
            row = db.execute("SELECT until FROM cooldown WHERE service='telegram'").fetchone()
            if row:
                until = max(until, row[0])
        finally:
            db.close()
    if time.time() < until:
        raise PreviewStopped('Telegram попросив паузу. Спробуй пізніше.')


async def preview(rule, days, cancelled):
    state = monitor.STATE
    stop = state / 'STOP'
    check(stop, cancelled)
    check_cooldown(state)
    folder = json.loads((state / 'folder.json').read_text())
    os.environ.update(API_ID=folder['api_id'], API_HASH=folder['api_hash'])
    # Yield the shared session before the hourly LaunchAgent needs it.
    end = datetime.now(timezone.utc).replace(microsecond=0)
    local = end.astimezone()
    seconds = ((17 - local.minute) * 60 - local.second) % 3600
    if seconds < 90:
        raise PreviewStopped('Скоро плановий запуск. Спробуй після 17-ї хвилини.')
    try:
        with batch.exclusive(state):
            client = monitor.client(live=False)
            client.flood_sleep_threshold = 0
            try:
                async with asyncio.timeout(min(1500, seconds - 45)):
                    await client.connect()
                    me = await client.get_me()
                    if not me or me.id != int(os.environ['CHAT_ID']):
                        raise PreviewStopped('Перевір особистий акаунт читача.')
                    _, dialogs = await folder_reader.sources(client, folder['title'], folder['id'])
                    return await collect(client, dialogs, rule, days, end, stop, cancelled)
            finally:
                await client.disconnect()
    except SystemExit:
        raise PreviewStopped('Зараз триває інша перевірка. Спробуй трохи пізніше.') from None
    except TimeoutError:
        raise PreviewStopped('Не встиг завершити перевірку. Спробуй коротший період або повтори після планового запуску.') from None
    except FloodWaitError as exc:
        save(state / 'history-wait.json', int(time.time()) + exc.seconds + 1)
        raise PreviewStopped('Telegram попросив паузу. Спробуй пізніше.') from None
