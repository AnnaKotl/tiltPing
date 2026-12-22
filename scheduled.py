"""Website-only cron entry point. Keep queued alerts until the bot is paired."""
import asyncio
import os
import re

import batch
import monitor


async def main():
    rules, groups, jobs = monitor.read_config()
    if groups or not jobs:
        raise SystemExit("Website jobs only")
    stop = monitor.STATE / 'STOP'
    if stop.exists():
        return 0
    token = os.getenv('BOT_TOKEN', '')
    chat_id = os.getenv('CHAT_ID', '')
    enabled = bool(re.fullmatch(r'\d+:[\w-]{20,}', token) and re.fullmatch(r'[1-9]\d*', chat_id))
    monitor.STATE.mkdir(mode=0o700, exist_ok=True)
    with batch.exclusive(monitor.STATE):
        store = monitor.Store(monitor.STATE / 'watch.sqlite')
        try:
            print('Hourly scan. Delivery:', 'enabled' if enabled else 'pending pairing')
            result = await batch.run(store, rules, set(), jobs, stop, scan=monitor.scan,
                                     send=monitor.send if enabled else None)
            for table in ('initialized','seen','queue'):
                print(table, store.db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0])
            return result
        finally:
            store.db.close()


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
