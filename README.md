# tiltPing

Track FPV gear listings on Ukrainian marketplaces and in Telegram groups. Get a Telegram message with the source link when a listing appears or its price drops.

**Status** · Experimental. Alerts are in Ukrainian. The process runs on your machine or server and needs persistent local storage.

| Source | Input | Default schedule |
| --- | --- | --- |
| OLX Ukraine | Search results sorted by newest | 3 min |
| Prom.ua | Catalog pages | 10 min |
| Shafa | Catalog pages rendered in Chromium | 15 min |
| Telegram | New posts in selected public groups and channels | While connected |

The first successful scan of each page sets a baseline without sending alerts. Later scans compare listing IDs and prices against SQLite. A new result can be an older listing that moved onto the first page. Telegram posts are processed as they arrive, without history replay.

## Try it without a Telegram account

Use Python 3.11+, curl and a POSIX shell. Run from the project root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
cp -n watch.example.json watch.json
python -m unittest -q
python monitor.py --probe
```

The probe requests the configured public pages, prints counts and sample links, then exits. It does not read Telegram, send messages or update the baseline. Only Shafa requires Chromium. Linux hosts may need [Playwright system dependencies](https://playwright.dev/python/docs/browsers#install-system-dependencies).

## Run the monitor

1. Edit `watch.json` to select products and sources.
2. Follow the [setup guide](SETUP.md) to pair a dedicated Telegram bot. Reading Telegram groups is optional.
3. Run `python monitor.py --test` to verify delivery, then `python monitor.py` to start monitoring.

Keep `.env`, `watch.json` and `state/` private. The optional Telegram reader creates a full user session. Website monitoring only needs the bot.

## Limits

- Only the first page of each configured result set is scanned. Layout changes or access restrictions can interrupt a source.
- Prices are estimates in UAH. A match does not verify availability, condition or seller identity.
- Photo candidates use captions only. The Telegram reader does not download media, follow seller links or contact sellers.
- A sleeping host misses live posts. Use a persistent host for continuous monitoring.

See [configuration, deployment and recovery](SETUP.md) for operating details.
