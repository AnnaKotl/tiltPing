# tiltPing

**Watch OLX and Prom from your computer. Open the deal on your phone.**

A seller drops a price from **9 500 грн to 7 500 грн**. tiltPing remembers the previous price, records the change and, if you connect your own Telegram bot, sends a link straight to the listing.

[Run on your computer](SETUP.md#desktop) · [Connect Telegram](SETUP.md#phone-alerts) · [Host a shared bot](SETUP.md#hosted-beta) · [Bot commands](OPERATIONS.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/preview-dark.png">
  <img src="desktop/preview-light.png" alt="tiltPing Desktop in Ukrainian. The Changes tab shows new listings and price drops from OLX and Prom." width="1090">
</picture>

*Desktop with sample listings. Prices within the selected budget are highlighted.*

## Choose where searches run

| | Desktop | Hosted bot |
| --- | --- | --- |
| Who runs it | You, on Windows or macOS | A bot operator, on their server |
| Where you work | A Ukrainian desktop app | A private Telegram chat |
| When it checks | While the app is open and the computer is awake and online | On the server schedule, even with your computer off |
| What you need | The app. Telegram is optional | An approved invite, or your own deployment and bot token |
| Where searches live | Your local SQLite database | The operator's persistent database |

Both editions use the same marketplace parsers and matching rules. Each installation has its own searches and history. Desktop has no account, hosted backend or subscription. It contacts marketplaces directly.

## First search

1. [Open Desktop](SETUP.md#desktop). Enter `TX16S`, exclude `чохол, ремкомплект` and set a budget of `8000`. Try a different product with any title keyword.
2. Pick OLX, Prom or both. Set the interval and click **Почати пошук**. The first successful scan fills **Знайдено** without sending alerts.
3. Look in **Зміни** for new matches and price drops. Double-click a row to open it. Press **⌘C** or **Ctrl+C** to copy the selected link.

**Going out?** [Pair a personal bot](SETUP.md#phone-alerts), send a test, then minimize the window. Leave the computer awake. Closing the app stops the checks. Your history stays on the computer.

Desktop checks the first page of each query. The minimum interval is **3 minutes for OLX** or **10 minutes with Prom**. Short-lived listings can disappear between checks. A newly seen listing may have moved up from another page.

## Build from source

Use Python 3.13 and a clean virtual environment. On Windows, `Start-Windows.cmd` sets up the desktop environment for you.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: -r desktop/requirements.txt
python desktop_app.py
```

[Windows setup, local data and portable builds](SETUP.md#desktop) · [Shared bot deployment](SETUP.md#hosted-beta)

## Use the hosted bot

The shared bot is in private beta. Guests use Telegram only. Self-hosting requires Python 3.11+, a dedicated bot token and persistent SQLite storage.

1. Open a personal invite and tap **Start**. The owner approves each guest.
2. Send `/new`, pick a template or enter keywords, set a budget and select a schedule. Choose OLX, Prom or both. Shafa is paused for all users.
3. Activate the search for a first-page summary. Use `/menu` for results, changes, sharing and pauses. Use `/stats` for source errors and `/restart` to abandon a draft.

Use **Пульти** for a TX16S, TX15, TX12, Pocket or Boxer. Select one model per search. Generation and radio protocol are optional preferences. Missing, mixed or conflicting details stay visible with a note. For a part, use a custom search with the model and a required word such as 'mount'.

📍 marks a title match with a price and no detected warnings. ▫️ marks uncertain matches, including possible accessories and offers at or below 1,000 UAH in the dedicated TX16S radio search. A compatibility keyword alone never applies the radio warning. There is no minimum price for keyword matches. 🕓 marks cached results when a source fails. These labels do not verify sellers or stock.

For a detected multi-model offer, the card price is shown for reference only. It never triggers a budget highlight or a price drop. Check the exact version in the description. Detection uses titles and Telegram captions.

The budget highlights matches. Higher and unknown prices stay visible. A search link copies the keywords, radio preferences and budget for another approved user. Delivery history and access stay separate.

| Mode | Sources | Schedule |
| --- | --- | --- |
| [Hosted beta](SETUP.md#hosted-beta) | Marketplace pages | 30 min, 1 h, 3 h, daily or weekly |
| [Personal reader](SETUP.md#hourly-folder-reader-on-macos) | Selected public Telegram groups and channels | Owner only, while the Mac is awake |
| [Standalone](SETUP.md#scheduled-scans) | Configured pages and optional Telegram sources | Continuous or scheduled |

**Quiet hours.** From 01:00 to 08:00 Kyiv time, the hosted bot collects automatic alerts and keeps commands available. At 08:00 it sends a private digest with links if there are updates. Long digests continue in silent messages. Public Telegram matches synced after the cutoff arrive separately.

The hosted website service operates independently of the owner's computer. Guests can view recommended public markets under `/settings`. Only the owner can query their local Telegram folder.

## Try it without a Telegram account

Use Python 3.11+, curl and a POSIX shell. Run from the project root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install firefox
export SITE_BROWSER=firefox
cp -n watch.example.json watch.json
python -m unittest -q
python monitor.py --probe
```

The probe requests the configured public pages, prints counts and sample links, then exits. It does not read Telegram, send messages or update the baseline. Firefox is optional for OLX fallback. Prom uses HTTP only. Linux hosts may need [Playwright system dependencies](https://playwright.dev/python/docs/browsers#install-system-dependencies).

## Run the standalone monitor

1. Edit `watch.json` to select products and sources. The [example](watch.example.json) enables one radio search and includes optional module, battery and whoop searches.
2. Follow the [setup guide](SETUP.md) to pair a dedicated Telegram bot. Reading Telegram groups is optional.
3. Run `python monitor.py --test` to verify delivery. Choose one mode per installation. Run `python monitor.py` for continuous monitoring or schedule [hourly scans](SETUP.md#scheduled-scans).

On macOS, the [hourly folder reader](SETUP.md#hourly-folder-reader-on-macos) can follow a Telegram folder while a separate host scans websites. Add or remove public chats in Telegram to change the next scan.

The standalone [private Telegram menu](SETUP.md#private-telegram-menu) lets the paired owner create searches, set a budget, pause individual rules and preview 24 hours, 7 days or 14 days of folder history. It runs on the Mac and does not change website jobs.

To share a search, [copy a single rule](SETUP.md#share-a-search) into a separate installation. Keep `.env`, `watch.json` and `state/` private. The optional Telegram reader creates a full user session. Website monitoring only needs the bot.

Standalone scans set a silent initial baseline. Later runs alert on new IDs or price drops. A new result may be an older listing that moved onto the first page.

## Limits

- Only the first page of each configured result set is scanned. Layout changes or access restrictions can interrupt a source.
- Prices are estimates in UAH. A match does not verify availability, condition or seller identity.
- Photo candidates use captions only. The Telegram reader does not download media, follow seller links or contact sellers.
- While the local reader sleeps, personal folder checks pause. Scheduled scans can recover accessible Telegram posts after wake. Listings removed between scans may be missed.

See [configuration, deployment and recovery](SETUP.md) for operating details.
