# tiltPing

**Watch OLX, Prom and selected Telegram chats from one window.**

Track a phone, a laptop, a pair of sneakers or FPV gear by name. Set a budget, compare price changes and save promising listings. Pair a personal Telegram bot to get new matches and price drops on your phone.

[Run on your computer](SETUP.md#desktop) · [Choose Telegram chats](SETUP.md#telegram-chats) · [Phone alerts](SETUP.md#phone-alerts) · [Host a shared bot](SETUP.md#hosted-beta) · [Bot commands](OPERATIONS.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/preview-dark.png">
  <img src="desktop/preview-light.png" alt="Sample camera listings with favorites, price changes and a possible repeat in tiltPing Desktop." width="1090">
</picture>

*Desktop in English with sample listings. Highlighted prices are within budget. [Dark theme](desktop/preview-dark.png) · [Light theme](desktop/preview-light.png)*

## Choose where searches run

| | Desktop | Hosted bot |
| --- | --- | --- |
| Who runs it | You, on Windows or macOS | A bot operator, on their server |
| Where you work | Desktop in Ukrainian or English | A private Telegram chat |
| When it checks | While the app is open and the computer is awake and online | On the server schedule, even with your computer off |
| What you need | The app. Telegram is optional | An approved invite, or your own deployment and bot token |
| Where searches live | Local SQLite for searches and marketplace history. Telegram posts stay in memory | The operator's persistent database |

Both editions use the same marketplace parsers and matching rules. Each installation has its own searches and history. Desktop talks directly to the sites you choose. It runs without a tiltPing account, hosting or a subscription. Only chat search needs a Telegram user session.

## Desktop privacy

| What you use | What you need | What leaves the computer |
| --- | --- | --- |
| OLX or Prom | No Telegram login or keys | Search phrases go to the selected sites. Filters and budget are evaluated locally. |
| Marketplace alerts on your phone | Personal bot token and private pairing code | Telegram receives the search name, listing details, price and link. |
| Search in groups and channels | Your Telegram API ID, API Hash and account login | Telegram sees the account and requested chats. Desktop matches keywords locally. |
| Chat alerts on your phone | Both connections on the same account and per-search opt-in | Telegram gets the price information and a message link when available. |

A mixed search keeps checking the sites when you sign out of Telegram. Account login lets Telegram return dialog previews, including personal ones. Only selected groups and channels are queried for history. [Read the data flow and limits](SETUP.md#desktop-privacy) before signing in.

## First search

1. [Open Desktop](SETUP.md#desktop). For English, use the sliders at the bottom left and select **Мова → English → Застосувати**.
2. Enter a product name. Expand **Keyword filters** to narrow the results. Try one row per search.

   | Product name | Additional terms | Exclude |
   | --- | --- | --- |
   | `iPhone 16 Pro` | `256 GB, 256 ГБ` | `Pro Max, чохол, case` |
   | `MacBook Pro` | `M1 Pro` | `запчастини, for parts` |
   | `Nike Vomero 5` | `EU 39, 39 розмір` | `репліка, replica` |
   | `TX16S` | `MK3, MK III` | `чохол, ремкомплект` |

   Each comma separates alternatives. One main phrase and one additional term (if provided) must match. Any exclusion skips the listing. Keywords match text in marketplace titles or Telegram posts and captions. Verify specifications and sizes with the seller.
3. Pick OLX, Prom, **Telegram chats…** or a combination. Choose an interval and click **Start search**. The first successful scan fills **Matches** silently.
4. Open **Changes** for new matches, price drops and increases. Double-click a result to open it or press **⌘C** / **Ctrl+C** to copy its link.

**Check now.** Click ↻ beside the search name for a one-off check. A paused search stays paused.

**Shortlist a deal.** Select a row. The eye pins it, the star saves it and the chat icon records that you contacted a seller. Use the crossed-out bell to [mute a recurring title](SETUP.md#listing-controls). Undo it from **Muted**. The chart summarizes the search. CSV exports include filtered website results only.

**Make it yours.** Open the sliders in the lower left to switch language and theme. Press **F1** for help. **Share** copies [this repository](https://github.com/AnnaKotl/tiltPing) without any search data. [Author on LinkedIn](https://www.linkedin.com/in/ankotliar/).

**Going out?** [Pair a personal bot](SETUP.md#phone-alerts), send a test, then minimize the window. Leave the computer awake. Closing the app stops the checks. Web history stays on the computer. Chat results disappear when you sign out or quit.

Desktop checks the first page of each marketplace query and up to 100 recent messages per selected chat. The minimum interval is **3 minutes for OLX or Telegram** and **10 minutes with Prom**. Short-lived listings can disappear between checks. A newly seen listing may have moved up from another page.

## Pick the chats for each search

Keep camera deals in one search and second-hand books in another. Open **Telegram chats…**, [sign in with your own Telegram API credentials and QR code](SETUP.md#telegram-chats), then select a folder or individual channels and groups. A folder selects its current chats. Future additions need your approval.

<img src="desktop/preview-chats.png" width="500" alt="Telegram picker showing a sample folder, two selected chats and an optional phone alert setting.">

The reader uses a full Telegram account session. tiltPing requests message history only for the chosen chats. The session and matches live in memory, so you sign in again on each launch. Desktop saves your search settings and account-specific chat hashes locally. Each selected marketplace receives the main search phrases. For chat-only matching, uncheck both sites.

**Phone alerts are separate.** You can search chats without a bot or get marketplace alerts without signing in to read chats. To forward a chat match, opt in for that search and pair your bot from the same Telegram account. The alert shows the price and a link when available. Post text stays out of the alert.

## Contribute

[Report a bug](https://github.com/AnnaKotl/tiltPing/issues/new?template=01-bug.yml) · [Suggest a feature](https://github.com/AnnaKotl/tiltPing/issues/new?template=02-feature.yml) · [Ask a question](https://github.com/AnnaKotl/tiltPing/issues/new?template=03-question.yml) · [Send a pull request](CONTRIBUTING.md)

English and Ukrainian are welcome. Use fictional examples in public.
[Report vulnerabilities privately](SECURITY.md) and follow the [code of conduct](CODE_OF_CONDUCT.md).

## License and downloads

The original software and technical documentation are licensed under
[AGPL-3.0-only](LICENSE). [Brand, artwork and third-party terms](NOTICE.md) apply separately.
This notice covers this revision. Check the terms in the tag you use.

Use the [source instructions](#build-from-source) unless the
[release](https://github.com/AnnaKotl/tiltPing/releases) lists a verified package
for your platform. GitHub's automatic source archives require Python.
[Build, verify and redistribute Desktop](DISTRIBUTION.md).

## Build from source

Use Python 3.13 and a clean virtual environment. On Windows, `Start-Windows.cmd` sets up the desktop environment for you.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: --no-binary=pyaes -r desktop/requirements.txt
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
