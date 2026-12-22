# tiltPing

Track FPV gear listings on Ukrainian marketplaces and in Telegram groups. Get a Telegram message with the source link when a listing appears or its price drops.

**Status** · Experimental. Alerts are in Ukrainian. The process runs on your machine or server and needs persistent local storage.

| Source | Input | Default schedule |
| --- | --- | --- |
| OLX Ukraine | Search results sorted by newest | 3 min |
| Prom.ua | Catalog pages | 10 min |
| Shafa | Catalog pages rendered in Chromium | 15 min |
| Telegram | New posts in selected public groups and channels | While connected |

For hourly checks, schedule `python monitor.py --once` with persistent storage. It scans each page once, catches up on Telegram messages since the previous batch, flushes queued alerts and exits. See [scheduled scans](SETUP.md#scheduled-scans).

The first successful scan of each page sets a baseline without sending alerts. Later scans compare listing IDs and prices against SQLite. A new result can be an older listing that moved onto the first page. Continuous mode processes incoming Telegram posts without replaying history.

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

1. Edit `watch.json` to select products and sources. The [example](watch.example.json) enables one radio search and includes optional module, battery and whoop searches.
2. Follow the [setup guide](SETUP.md) to pair a dedicated Telegram bot. Reading Telegram groups is optional.
3. Run `python monitor.py --test` to verify delivery. Choose one mode per installation. Run `python monitor.py` for continuous monitoring or schedule [hourly scans](SETUP.md#scheduled-scans).

On macOS, the [hourly folder reader](SETUP.md#hourly-folder-reader-on-macos) can follow a Telegram folder while a separate host scans websites. Add or remove public chats in Telegram to change the next scan.

The optional [private Telegram menu](SETUP.md#private-telegram-menu) lets the paired owner create searches, set a budget, pause individual rules and preview 24 hours, 7 days or 14 days of folder history. It runs on the Mac and does not change website jobs.

To share a search, [copy a single rule](SETUP.md#share-a-search) into a separate installation. Keep `.env`, `watch.json` and `state/` private. The optional Telegram reader creates a full user session. Website monitoring only needs the bot.

## Limits

- Only the first page of each configured result set is scanned. Layout changes or access restrictions can interrupt a source.
- Prices are estimates in UAH. A match does not verify availability, condition or seller identity.
- Photo candidates use captions only. The Telegram reader does not download media, follow seller links or contact sellers.
- While the host sleeps, delivery pauses. Scheduled scans can recover accessible Telegram posts after wake. Listings removed between scans may be missed.

See [configuration, deployment and recovery](SETUP.md) for operating details.
