# Setup and operations

## Desktop

Choose one route. Desktop runs on your computer without a hosting account. It does not load the shared bot's `.env`, `watch.json`, Telegram session or database.

| Route | Steps |
| --- | --- |
| macOS package | Extract a trusted Mac build for your chip and open `tiltPing.app`. The audited Apple Silicon build targets macOS 26. Check the specific release before downloading. |
| Windows package | Extract the entire Windows x64 ZIP. Open `tiltPing.exe` inside the extracted folder. Keep `_internal` beside it. |
| Source code | Follow [Run Desktop from source](#run-desktop-from-source) on Windows or macOS. |

Local and workflow builds are test packages without publisher signing or Apple notarization. See [download verification](DISTRIBUTION.md#verify-a-download). Use a source build if your OS blocks a package. Keep security checks enabled. Compare SHA-256 against a trusted checksum before opening a downloaded build.

### Run Desktop from source

Download and extract a source archive from [GitHub Releases](https://github.com/AnnaKotl/tiltPing/releases)
or clone the repository. Use the setup and license from the revision you downloaded.

**Windows x64.** Install [Python 3.13](https://www.python.org/downloads/) with the `py`
launcher. Open the extracted project folder and double-click `Start-Windows.cmd`.
The first run installs dependencies into a per-user virtual environment.

**macOS.** Install [Python 3.13](https://www.python.org/downloads/) for your Mac.
Open Terminal in the extracted or cloned project directory. Run these commands.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: --no-binary=pyaes -r desktop/requirements.txt
python desktop_app.py
```

On later runs, use `.venv/bin/python desktop_app.py` from the same directory.

### Desktop preferences

Open the sliders at the bottom left. Choose **Мова → English** or **Language → Українська** and **System**, **Light** or **Dark** under **General**. The selection is saved locally in `appearance.ini`. Language affects Desktop and newly composed personal bot alerts. Listing text, marketplace locale, currency and the hosted bot stay unchanged. To add a locale, supply a catalog alongside `desktop/english.py`, register it in `desktop/i18n.py` and run the Desktop checks.

Use **⌘N / Ctrl+N** to create a search and **F1** for help, GitHub and LinkedIn. Share copies only the repository URL. The keyword filters can be expanded when creating or editing a search.

**General → Check for updates** contacts the public GitHub Releases API only on request.
It sends no search data. Review the release notes, verify a matching package, quit the app,
then replace the app or the entire extracted Windows folder. Local data is separate.
Development builds display `dev` and do not claim that a tagged version is newer.

**Notifications** controls system messages independently of phone alerts. System support and
permissions vary. Text previews for website results are off by default. Clicking the tray
notification focuses the latest alert in the app where supported. Multiple alerts open Changes.
Use the tray or menu bar to reopen the window, check active searches, pause all or quit.
If there is no tray, closing the window exits. Use **General** to change the close action.

### Desktop privacy

**Without Telegram.** Start the app and choose OLX or Prom. There is no Telegram login, API key or bot requirement. On a mixed search, signing out stops the chat checks and clears chat matches. Scheduled marketplace checks and an independently paired bot continue. A chat-only search waits for sign-in. Copying or opening a link is a separate action.

**Connections.** Desktop requests public listings over HTTPS from `www.olx.ua` and `prom.ua` when selected. OLX starts checked. Each selected site receives up to two distinct main phrases in request URLs. To keep chat keywords off the sites, clear both checkboxes. The reader uses Telegram's account API to load dialogs and selected history. The optional bot uses `api.telegram.org` for pairing and delivery. Pair only a bot you control. Pairing can return other pending bot updates. In-flight sends may complete after disconnect. No tiltPing server or analytics service receives Desktop searches.

**Currency rates.** When Desktop encounters USD or EUR prices, it requests [official NBU rates](https://bank.gov.ua/ua/open-data/api-dev) over HTTPS from `bank.gov.ua` for the current Kyiv date. The request contains no search terms, prices, budgets or Telegram data. Desktop caches the last successful date and both rates locally. After a failure it can reuse rates up to seven days old and retry after 15 minutes. Clearing results or resetting Desktop clears this cache.

**Local state.** The search database is unencrypted. Keep it and its backups private. Before upgrading, quit Desktop and back up the database if you need to return to an earlier build. Desktop migrates existing prices as UAH. Older builds cannot write the upgraded schema. The app uses [SQLite temporary storage](https://www.sqlite.org/pragma.html#pragma_temp_store) for chat matches. If memory storage cannot be confirmed, chat sign-in stays disabled. User credentials, QR images and chat results are kept out of the app's persistent data. The OS can still retain information through swap, crash reports, clipboard history or screenshots. Use a trusted computer, lock the screen when away and review active Telegram devices after an abnormal exit.

**Verify locally.** In a desktop development environment, run `python -m desktop.checks -q`. [Privacy checks](desktop/checks/privacy_checks.py) simulate HTTPS and Telegram connections, inspect SQLite files and check logout and mixed searches. [Reader tests](desktop/checks/chat_checks.py) cover account isolation, protected posts and alert content. These tests use synthetic data. They cannot certify the OS, a third-party binary or a real account.

### Clear local data

Open **Settings → Data and privacy** on the computer where Desktop runs.

- Save marketplace rules to private JSON and restore them as additional paused searches.
  The file contains keywords, names, filters and alert choices. It omits chat selections,
  chat-only searches, credentials, marks and history. Keep exported files private.
- **Clear results** removes the current marketplace and chat results and resets their scan baselines.
  Searches, change history and listing marks stay. The next successful scan builds a silent baseline.
- **Delete local data** permanently removes this installation's searches, price history, marks and
  preferences, then disconnects the Telegram account and bot. Export anything you need before
  confirming. CSV exports, backups and Telegram messages stay where they were saved. In-flight
  sends may finish. Check Telegram **Settings → Devices** if logout could not be confirmed.
- Both actions apply to this Desktop installation. The shared bot and the standalone reader have
  separate data. Desktop keeps current page responses in memory during a batch. There is no
  persistent HTTP cache to clear.

### Searches and history

Try one example per search. Adjust the terms to match listings you want to see.

| Product | Extra keywords | Exclude |
| --- | --- | --- |
| iPhone 17 Pro, Айфон 17 Про | 256 | Pro Max, Про Макс, чохол для, скло для, на запчастини |
| MacBook Pro | M1 Pro | запчастини, for parts |
| Nike Vomero 5 | EU 39, 39 розмір | репліка, replica |
| TX16S | MK3, MK III | чохол, ремкомплект |


- Enter up to six names separated by commas. Up to two distinct queries go to each selected website.
  All local alternatives can match returned titles or chat text. Local matching ignores case, spacing
  and punctuation. Extra keywords require one match. Any excluded keyword skips the result.
- Minimum and maximum prices are optional and inclusive. The default budget highlights prices
  and keeps other results visible. **Only show prices in budget** restricts the table and CSV to known,
  comparable prices in range. Set alerts separately for new listings, drops or entering the range
  from either side. Uncheck all three to silence the search. Older strict searches initially keep
  their budget restriction on alerts.
- Prices stay in UAH, USD or EUR as listed. Hover over a foreign price to see the approximate
  UAH equivalent and rate date. Budgets, sorting, statistics and CSV estimates use the latest
  available rate, including for older rows. Without a usable rate the original price stays visible
  outside strict filters and is excluded from budget matches and statistics. Rate changes alone
  never trigger alerts. A switch of currency starts a new comparison without a rise or drop.
  Several quoted amounts or an unclear price may appear as a dash.
- Pick 15 or 30 minutes, 1, 3, 6 or 12 hours, 1 day or 7 days. Previously saved valid intervals
  remain available when editing. Website and chat scans have separate queues. Searches due together
  share identical page and chat reads. Each queue starts one request at a time. Large batches can
  take longer than the chosen interval.
- A page's first successful response establishes its baseline. **Знайдено** keeps the last observed price and time for each listing. **Зміни** records new matches, price drops and increases. Increases are silent unless they enter the budget and that alert is enabled. Older entries can be unavailable now.
- Use **+** for another search. The sidebar has pause, duplicate and delete actions for the selected search. A duplicate copies the search rules and starts with its own empty history. Editing keywords resets both baselines. Changing the site list resets web results. Changing chat selection clears that search's Telegram matches and changes. Web event history survives edits. Deleting a search removes its local history after confirmation.
- **↻ Check now / Перевірити зараз** or the system Refresh shortcut queues the selected search once. It uses the usual rate limits, current session, first-scan rules and alert preferences. A busy search cannot be queued twice. Active searches count the next interval from completion. A paused search stays paused. Requests can wait for a running batch.
- Click a column heading to sort the full result set. Use the star for favorites and the filter button or a column heading’s context menu to narrow by source or price. CSV uses the same filters and order for website rows.
- Pause the pointer over a listing title to read it in full. Icon buttons show their labels on hover and keyboard focus.
- Minimize to keep checking. Quitting, sleeping or shutting down stops checks. Reopen manually after a restart. Due searches run once on wake or launch. Failed pages retain their last results and retry at the next interval. There is no catch-up for listings that disappeared while offline.

### Listing controls

Press **Enter** or comma to add a phrase. The optional search name defaults to the first phrase.
Rozetka is a disabled preview. It receives no requests. Use **⌘F / Ctrl+F** to search saved
titles locally, **Esc** to clear that query, **F** in the table to favorite, and right-click
for actions. Search filters are kept per watch for this session. The sidebar and column
sizes are saved locally. Source timestamps show successful checks. Hover for the latest attempt.

A dot marks an unread listing or price change after the silent baseline. Clicking a row
acknowledges that listing. **Mark all as read** applies to the selected search. The clock
opens its local price history. Green ↓ marks a price drop and red ↑ a rise.
Under the current price, the percentage change appears alongside the previous price.
Hover over the price to see the difference in UAH. Missing first-seen dates for legacy records remain unknown.
Telegram records are session-only. Undo appears briefly after hiding, closing or muting a result.


Select a result or a change. Click a control again to undo it. The category menu filters both tabs. Select several categories to show listings that match any of them. Use **Main** or **All** to reset the selection. Tab counts show totals before filtering.

| Control | Effect within this search |
| --- | --- |
| Eye | Pin in Matches and find under Watching. All matching listings already have price tracking. |
| Star | Add to Favorites. |
| Chat | Mark as Contacted. This sends nothing to the seller. |
| Minus / cross | Mark as Not interested or Closed. Hide from Main and stop future alerts for that ID. These are personal labels. |
| Crossed-out bell | Hide and mute this title and repeats. To reverse, filter by Muted, select a match and click the bell again. Previously queued alerts may still arrive. |

A possible repeat is a different ID with identical text after normalization of case, whitespace and Unicode, within the same marketplace or Telegram chat. Chat matching uses the full post or caption. Different sellers can use the same title. Edited text can evade the rule. A repeat label alone never suppresses an alert. Web labels are local to the search and survive restarts. Chat labels live in memory and clear with chat results.

The thin green down arrow and red up arrow compare the price with the previous known amount for that ID. The chart shows the minimum, median and count within budget across all saved matches, including repeats and closed listings. Unknown and recognized multi-product prices are excluded. This is a summary of asking prices.

Export writes a UTF-8 CSV of the current tab and filter, including rows beyond the first 100. CSV timestamps use ISO 8601 in UTC. Desktop shows local time. Only validated OLX and Prom links are included. Formula-like titles are prefixed with an apostrophe. No Telegram rows, credentials or private labels are exported. Treat the file as private.

### Telegram chats

This optional Desktop reader connects directly to Telegram. It runs on the computer with the app. It does not use the hosted service, another person's API credentials or the standalone reader's session. Use an account and chats you are authorized to access. Follow Telegram's [API terms](https://core.telegram.org/api/terms) and group rules.

1. Get your own **API ID** and **API Hash** under [my.telegram.org](https://my.telegram.org) → **API development tools**. See [Telegram's registration guide](https://core.telegram.org/api/obtaining_api_id). Keep the hash private.
2. Click **Telegram…** on the search form or **Пошук у Telegram** in the sidebar. Enter both values and click **Отримати QR**. On your phone use Telegram → **Settings → Devices → Link Desktop Device**. Only scan the code from your own app. If prompted, enter your Telegram two-step password locally.
3. Choose a folder and click **Вибрати папку** or check individual channels and groups. Filter by name to select only visible rows. Selections accumulate across folders. Review **Вибрані чати**, click **Застосувати**, then save the search. Uncheck OLX and Prom to search Telegram alone.
4. The first successful check per chat in each session fills **Знайдено** silently. Subsequent checks record new matches and price changes on the same post in **Зміни**. The search alert rules apply to chat matches too. If you want them on your phone, enable **Сповіщати про збіги через мого бота** for that search and [pair your bot](#phone-alerts) with the same account.
5. Click **Вийти з акаунта** to stop the reader and clear chat results. Website checks and the bot connection are independent. On the next launch, sign in again to resume saved chats. To refresh folder membership, sign out and back in, reselect and save.

**What the reader can see.** QR authorization creates a full user session. Telegram has no per-folder login scope. Listing dialogs returns metadata and message previews, including for personal conversations. The app keeps a picker of eligible channels and groups. Private one-to-one chats, bots, departed groups and chats flagged as protected, restricted, fake or scam are excluded. Folder filters use the dialog snapshot at login and may differ from the Telegram app. Joining another chat never expands a saved search automatically.

**What a scan reads.** Only selected chats receive history requests. Matching runs locally on up to 100 latest messages per chat, including captions. The reader skips protected messages and service actions. It does not download media, mark messages read, post to chats or follow links in messages. Open a result to follow its numeric Telegram link. Basic groups without message links show a local preview only. Access can change, and an old match may no longer exist. Busy groups may move past the 100-message window between scans. Large selections take longer. Telegram rate limits delay requests.

**What survives exit.** The app uses a [Telethon memory session](https://docs.telethon.dev/en/stable/concepts/sessions.html) and in-memory SQLite tables for Telegram results. It does not save the QR code, password, API credentials, session keys, chat titles or posts to the app database. Search terms, intervals, alert preferences and account-specific hashes of selected chat IDs persist. Hashes are pseudonyms, not encryption. Treat the computer and backups as sensitive. If logout fails, the app crashes or the computer loses power, check **Telegram → Settings → Devices** and end the **tiltPing Desktop** session. Copies you make, browser history and delivered alerts can outlive the app.

### Phone alerts

1. Create a separate bot with `/newbot` in [@BotFather](https://t.me/BotFather). Use an idle bot without a webhook or other polling client. Never share its token.
2. Click **Сповіщення на телефон**. Paste the token into the password field. Send the displayed one-time code to your own bot in a private chat within five minutes. Click **Підключити**.
3. Click **Надіслати тест** and check your phone. Leave the app running. Use the source link to open the offer where available.

Pairing checks private messages via [getUpdates](https://core.telegram.org/bots/api#getupdates). Delivery uses [sendMessage](https://core.telegram.org/bots/api#sendmessage). For marketplace matches, the bot receives the search name, price, listing details and link. For opted-in chat matches, the bot receives price information and the Telegram message link when available. A link reveals the numeric chat and message IDs. The bot never needs membership in your groups. Pairing alone does not start the reader. The token and pending sends stay in memory. Disconnecting drops queued sends. Pair again after exit. Delivery is best effort. Check **Зміни** if a message fails.

### Data and removal

Desktop stores `searches.sqlite3` and `appearance.ini` in the current user's folder. Treat the database as private. It is not encrypted by the app.

- macOS · `~/Library/Application Support/tiltPing Desktop/`
- Windows · `%LOCALAPPDATA%\tiltPing Desktop\`

Quit before copying the database for backup. Removing the app leaves history intact. To erase local history, remove the data folder after quitting. The Windows source launcher also keeps its isolated environment there.

### Sources and buying decisions

tiltPing is an independent search tool. Check price, condition, seller and availability at the source
before buying. tiltPing does not process purchases or verify sellers. A source can change, become
unavailable or omit results from the first page. Names and listings from other services remain
subject to their respective rights and terms.

[OLX rules](https://help.olx.ua/olxuahelp/s/article/%D0%BF%D1%80%D0%B0%D0%B2%D0%B8%D0%BB%D0%B0-%D1%81%D0%B5%D1%80%D0%B2%D1%96%D1%81%D1%83-olxua-V1) ·
[Prom terms](https://prom.ua/ua/terms-of-use) · [Telegram API terms](https://core.telegram.org/api/terms) ·
[Report a problem](https://github.com/AnnaKotl/tiltPing/issues/new/choose) · [Private security reports](SECURITY.md)

### Build and verify

In a dedicated desktop environment with Python 3.13, run from the repository root on the target OS.

```sh
python -m pip install --require-hashes -r desktop/bootstrap.txt
python -m pip install --require-hashes --no-build-isolation --only-binary=:all: --no-binary=pyaes -r desktop/build.txt
python -m pip check
python -m unittest -q desktop.checks.distribution_checks
python -m desktop.checks -q
python desktop_app.py --smoke-test
python -m desktop.sources --fetch
python -m desktop.package
```

The tests use synthetic listings and a simulated Telegram API. The smoke test opens a temporary, offline window and exits. Optional `python desktop_app.py --probe` reads public OLX and Prom pages and prints counts without storing data.

The source step downloads hash-checked third-party archives to `build/sources/`. Packaging works offline with this cache. It tests the extracted app and writes the app ZIP, upstream source ZIP, inventory and checksums under `dist/`. The [manual workflow](.github/workflows/desktop.yml) builds test artifacts only. See [distribution and release checks](DISTRIBUTION.md) before sharing a build.

## Standalone CLI and shared service

For an existing shared bot, start with [daily operations](OPERATIONS.md). See [Hosted beta](#hosted-beta)
for provisioning. Use Python 3.11+, curl and a POSIX shell. Run commands from the project root
with the virtual environment active.

```sh
python3 -m venv .venv-cli
. .venv-cli/bin/activate
python -m pip install -r requirements.txt
cp -n watch.example.json watch.json
python -m unittest -q
python monitor.py --probe
```

The probe checks the public pages configured in `watch.json` and exits. It reads no Telegram
history, sends no messages and leaves the baseline unchanged. Use the example in a clean
checkout to probe sample searches. For the optional OLX fallback, run
`python -m playwright install firefox` and set `SITE_BROWSER=firefox`. Prom uses HTTP only.
On Linux, Firefox can require [additional system packages](https://playwright.dev/python/docs/browsers#install-system-dependencies).

For continuous monitoring, configure searches and pair your own bot below, then run
`python monitor.py`. For one-shot jobs see [Scheduled scans](#scheduled-scans).
Keep `.env`, `watch.json`, Telegram sessions and `state/` private.

## Pair a Telegram bot

1. Create a dedicated bot with [BotFather](https://t.me/BotFather) using `/newbot`. Pairing uses `getUpdates` and requires a bot with no webhook or competing polling client.
2. Run `cp -n .env.example .env && chmod 600 .env`. Set `BOT_TOKEN` in `.env`. Use plain `KEY=value` lines without quotes. Existing environment variables take precedence.
3. Run `python monitor.py --pair`. Send the generated command to the bot in a private chat within two minutes. Copy the printed `CHAT_ID` into `.env`.
4. Run `python monitor.py --test`. Confirm that the test message reached the expected chat.

To deliver to a private channel instead, grant the bot permission to post there. Keep `CHAT_ID` configured and set `CHANNEL_ID` to the numeric channel ID starting with `-100`. Check the membership and repeat the delivery test. The bot checks the channel type and rejects public usernames.

## Configure standalone searches

Edit the local `watch.json` and restart the process after changes. See [watch.example.json](watch.example.json) for a working example.

| Field | Meaning |
| --- | --- |
| `groups` | Top-level array of public Telegram usernames, without links. Defaults to an empty list. |
| `searches[].name` | Unique label and storage key. Renaming a search resets its website baseline. |
| `enabled` | Defaults to true. Disable a search without deleting it. |
| `any` | At least one keyword must match. Matching ignores case, punctuation and spacing. |
| `require` / `exclude` | If provided, require one additional keyword or reject any listed keyword, respectively. |
| `budget_uah` | Highlight prices at or below this amount. Higher and unknown prices still appear. |
| `olx` / `prom` | Arrays of page slugs. Omit a site to skip it. |
| `photo_price_groups` | Optional lowercase usernames of monitored Telegram sources. A photo with only a price caption between `photo_min_uah` and `budget_uah` can trigger an unverified alert without a keyword match. Set both bounds. |
| `flags` | Optional labels for matching terms, e.g. `[{"all":["demo","unit"],"label":"Check condition"}]`. |

Use the part of an existing OLX address between `q-` and the final slash. For Prom, use the catalog filename without `.html`. Shafa is paused globally. Existing Shafa settings are retained and skipped for scheduled scans, manual checks and probes. Slugs accept ASCII letters, digits, hyphens and underscores. Run `python monitor.py --probe` after edits.

### Share a search

1. Copy one object from `searches` in [watch.example.json](watch.example.json). Review the keywords, budget, labels and page slugs. Remove any personal identifiers and `photo_price_groups` before sharing.
2. The recipient adds the object to their own `searches` array, chooses a unique name and sets `enabled` to `true`. Each installation uses its own bot, chat and optional Telegram session.
3. Check the JSON with `python -m json.tool watch.json > /dev/null`. Use `python monitor.py --probe` to verify website pages. A website only checks the listed slugs. Telegram applies keywords to all selected sources.
4. Restart a continuous process, run `python3 mac_reader.py prepare` for a Mac folder reader, or update the website service's `WATCH_JSON` and redeploy. A local file edit does not update a remote job.

Example budgets are illustrative. Keep `exclude` empty for broad coverage. A flag adds context while preserving the link. For example, the radio rule labels some compatible modules. A single listing can match several searches.

## Hourly folder reader on macOS

Use a private Telegram chat paired with your own bot. Obtain an [API ID and hash](https://core.telegram.org/api/obtaining_api_id) for the same account. Create a uniquely named Telegram folder and explicitly add public groups and channels.

From the project root, replace `Gear` with the exact folder name.

```sh
python3 mac_reader.py prepare
python3 mac_reader.py connect 'Gear'
python3 mac_reader.py status
```

Enter your API ID and hash at the prompts or set `API_ID` and `API_HASH` in the project `.env` before connecting. Enter your international phone number, login code and optional two-step password in Terminal. Input is hidden. The reader verifies the account against the paired private chat ID before reading. It uses a [full user session](https://docs.telethon.dev/en/stable/concepts/sessions.html). Keep the runtime directory private and off cloud storage.

- The LaunchAgent runs at login and at minute 17 each hour. macOS coalesces missed calendar runs after sleep. Check `~/Library/Application Support/tiltPing/state/reader.log` for scan results.
- Each run checks the original folder ID and exact title. Renaming, deleting or duplicating the title prevents reading. Run `connect` again to bind another folder. Select only one folder per installation.
- Only explicit or pinned public supergroups and channels are eligible. Exclusions win. Private chats, bots, automatic categories and the static group list are ignored. A first scan records each new source's latest ID. Later runs check up to 500 newer messages per source. Pending alerts can still arrive after removal.
- Run `python3 mac_reader.py prepare` again after changing code, search rules or bot credentials. It copies the reader code, searches and private bot settings into `~/Library/Application Support/tiltPing`. Website scans and personal Telegram credentials stay separate.
- Use `python3 mac_reader.py pause` or `python3 mac_reader.py resume`. Pausing skips reads and delivery. In-flight requests may finish. To revoke access, terminate **tiltPing reader** in Telegram under **Settings → Devices**.
- To disable automatic startup, run `launchctl bootout "gui/$(id -u)/app.tiltping.reader"` and move `~/Library/LaunchAgents/app.tiltping.reader.plist` out of LaunchAgents.

## Private Telegram menu

Use this section only for standalone installations. The hosted bot uses a webhook.

This optional macOS agent accepts commands only from the paired owner in the paired private bot chat. Use a dedicated bot with no webhook or other polling client. Complete folder setup first. Run these commands from the checkout after an update.

```sh
python3 mac_reader.py prepare
python3 mac_reader.py menu-on
```

Send `/start` or `/menu` to list searches. Use `/new` to create one, `/stats` for scan counts and `/settings` for the schedule. The `/help` guide preserves an unfinished draft. The interface is in Ukrainian. The menu uses long polling while the Mac is awake. Hourly monitoring runs separately. Railway and website rules are independent.

- Select a template or create a search. Enter a name, comma-separated alternatives, optional additional terms and a separate UAH budget. One alternative and one additional term must match if both lists are present. The budget highlights matches. Price-only photos keep their original range.
- New and imported searches start paused. Preview a paused rule or enable it for future folder scans. Changes apply on the next hourly run. A running scan and pending alerts can still finish. The shared folder cursor advances even when a rule is paused.
- Select a rule and run a one-time preview for 24 hours, 7 days or 14 days. Only accessible Telegram history is checked. Results use local timestamps and a temporary queue. Browse five matches per page. The last preview is held in memory until replaced or restarted. Source failures are marked. A preview stops after 25 minutes or before the next scheduled scan. Telegram rate limits may delay further reads.
- Copy a rule as JSON text. Review the name, terms and budget before sharing it. The importer accepts `name`, `any`, optional `require` and `budget_uah`. A radio template uses a validated `radio` object (model, generation and protocol) instead of `require`. Source lists, access details, exclusions and labels stay local. Import creates a separate rule with a unique name. No files or links are required.
- The menu stores local overrides in `state/searches.json` under the Mac runtime directory. Back up this private file before resetting settings. An override for a field takes precedence over the installed rule of the same name. New rules never modify the project watchlist. Run `menu-on` again to restart after upgrades.
- Run `python3 mac_reader.py menu-off` to unload only the menu. Run `python3 mac_reader.py pause` to pause both local processes. Use `resume` to clear the pause. The website job has its own controls.

## Optional Telegram reader

Bot delivery and group reading use separate credentials. For websites alone, leave `READ_GROUPS=0`.

1. On a trusted host, obtain `API_ID` and `API_HASH` using [Telegram's instructions](https://core.telegram.org/api/obtaining_api_id). Add both to `.env`.
2. Join the selected groups manually and add their public usernames to `groups`.
3. Run `python monitor.py --login`. Enter credentials only in the interactive terminal. Set `READ_GROUPS=1` and start the monitor.

The reader checks joined dialogs at startup. Continuous mode handles new incoming messages in configured chats. It skips edits and history. During a 24-hour window, a repeated post ID is ignored. Similar posts with different IDs retain separate links and may arrive silently.

**Protect `state/reader.session`.** It grants account access even though tiltPing only reads posts. See [Telethon session security](https://docs.telethon.dev/en/stable/concepts/sessions.html). To split workloads, use `READ_SITES=1` and `READ_GROUPS=0` on the website host, then reverse those values on the trusted reader host. Each host needs its own state directory. Keep user credentials and session files off the website host.

## Scheduled scans

Run `python monitor.py --once` from a scheduler on Linux or macOS. Standard cron expression `17 * * * *` runs hourly at minute 17. Use the absolute paths to the Python interpreter and monitor.py for cron. Keep the same working copy and persistent `state/` directory. Use either continuous or scheduled mode per directory. Avoid sharing one Telegram session across hosts.

- The first successful run records the latest post ID for each joined group and establishes website baselines. It sends no initial backlog.
- Later runs read up to 500 newer messages per group in ascending ID order, then resume at the next run. Deleted messages and edits to older posts cannot be recovered. A new rule applies to future group posts only.
- Each run attempts up to 30 queued deliveries. Failed deliveries stay queued. A source or delivery failure produces a nonzero exit code. Let the next scheduled run retry. Do not enable automatic restart loops.
- A sleeping device will not deliver on schedule. The next batch catches up on available group history. Only the first page of each website is checked.
- The persistent stop flag works with scheduled scans. To stop scheduler invocations entirely, disable the schedule itself.

### Optional website-only cloud job

Use a private environment with a persistent volume mounted at `/app/state` if the app is under `/app`. Use one replica and no public endpoint. Install Python dependencies and curl. The Docker image uses Firefox for OLX when the HTTP response has no usable cards. Test browser support and memory limits before deployment.

Provide `WATCH_JSON` as a secret environment variable containing a JSON object like watch.example.json. It overrides watch.json and must be set in the process environment. Leave groups empty and omit personal group filters. Set `READ_SITES=1`, `READ_GROUPS=0`, `BOT_TOKEN` and `CHAT_ID`. Keep user sessions and API credentials on the trusted group reader only. Use the same bot for delivery after pairing locally. Test the job manually before enabling a recurring schedule.

## Run continuously on Linux

Use a persistent disk, outbound internet access and a non-root user. The provided user service expects a checkout at `~/tiltPing` with its own `.venv`. Adjust the paths in [watch.service](watch.service) if necessary. No HTTP listener is required.

```sh
mkdir -p ~/.config/systemd/user
cp watch.service ~/.config/systemd/user/
sudo loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now watch.service
journalctl --user -u watch.service -n 30
```

Use `systemctl --user restart watch.service` after config changes and `systemctl --user disable --now watch.service` to disable automatic startup.

## Stop and recover

The commands below apply to standalone installations. For a shared bot use [hosted pause and recovery](OPERATIONS.md#pause-and-resume).

- Run `python monitor.py --stop` on each host to set a persistent stop flag. In-flight requests may finish. Run `python monitor.py --resume` to clear the flag, then explicitly start the process or service again.
- Keep `state/watch.sqlite` across restarts. It holds the baseline and outgoing queue. In continuous mode failed deliveries retry after 60 seconds. Three consecutive page failures trigger an alert and polling backs off to at most one hour. Scheduled jobs retry on the next run.
- If a session leaks, terminate the **tiltPing reader** session under Telegram **Settings → Devices** from a trusted device. Revoke exposed bot tokens through BotFather. Stopping the process does not revoke credentials.

## Hosted beta

Use one bot, one Railway replica, one persistent volume and one Cloudflare scheduled Worker. Keep the Telegram user session on the owner's Mac. Website scanning and guest accounts work without a Mac.

### Provision

1. [Pair the bot](#pair-a-telegram-bot) with a private owner chat. Generate three independent URL-safe secrets of at least 32 characters. Keep them in a secret manager. Use the following service variables.

| Variable | Value |
| --- | --- |
| `BOT_TOKEN`, `CHAT_ID`, `BOT_USERNAME` | Bot credentials, positive owner ID and bot username without @ |
| `WEBHOOK_SECRET` | Telegram webhook verification token |
| `CLOCK_SECRET` | Scheduled invocation key |
| `READER_SECRET` | Key for the owner's outbound sync |
| `WATCH_JSON` | Initial website config with empty groups. Omit private filters. |
| `SEED_RULES` | Optional JSON array of search rules including paused rules. Overrides initial website config once. |
| `RECOMMENDED` | Optional comma-separated public market usernames |
| `PORT` | 8080 |

2. Deploy the Dockerfile with a volume at `/app/state`. Disable Railway cron, enable serverless sleep and select on-failure restarts with three retries. Use the generated HTTPS domain on the configured port. Verify the live settings after upload. Set them explicitly in Railway for new services. Existing services stop reading `railway.json` on 2027-01-01 according to the [migration guide](https://docs.railway.com/infrastructure-as-code). Without `WEBHOOK_SECRET` the image runs the standalone one-shot job.
3. Confirm `GET /health` returns 200 and unauthenticated POST requests to `/tick`, `/reader` and `/bot` return 403. The first boot imports settings and preserves existing website keys and prices. Subsequent changes live in SQLite. Protect the volume and its backups.
4. From `scheduler/`, run `node test.mjs`, then `wrangler deploy --secrets-file /private/path/clock.json`. Use a private JSON object with only `ORIGIN` (the HTTPS Railway origin) and `CLOCK_SECRET`. Choose a unique Worker name for your installation. The Worker has no public route. It posts to `/tick` at minutes 17 and 47 UTC and once at 08:00 Kyiv time. Both UTC morning slots are configured. The Worker selects the current offset using `Europe/Kyiv`.
5. Stop any long poller for this bot. For the local agent use `python3 mac_reader.py menu-off`. Use Telegram [setWebhook](https://core.telegram.org/bots/api#setwebhook) with the HTTPS origin plus `/bot`, `secret_token` matching `WEBHOOK_SECRET`, `max_connections=1` and allowed updates `message` and `callback_query`. Keep pending updates. Confirm the URL with getWebhookInfo and open `/menu`. Register the commands in `pilot.COMMANDS` for private chats and add `/admin` for the owner.
6. Check `GET /status` with a bearer clock key for counters and the last trigger. A POST to `/tick` with the same key requests one cycle of due rules. HTTP 202 acknowledges the request. Check `/stats` for source outcomes. Startup, approved bot interactions and authenticated owner sync also resume overdue checks. These do not update the clock timestamp.

### Deploy from GitHub Actions

Provision the existing `listings` service in `production` first. Keep Railway's direct GitHub deploy trigger off. In GitHub, restrict the `production` environment to the `main` branch. Add a [Railway project token](https://docs.railway.com/cli/deploying) for this environment as the environment secret `RAILWAY_TOKEN`. Never copy bot credentials, database files or Telegram sessions into Actions.

The [Railway workflow](.github/workflows/railway.yml) runs on pushes to `main` that touch the service or deployment files. Documentation, test-only edits, Mac-only changes, scheduler-only changes and tags skip it. Use **Actions → Railway → Run workflow** on `main` for a deliberate redeploy. Both paths run the Python suite, scheduler tests and shell checks before uploading the tested revision. Keep the workflow paths, `.railwayignore`, `.dockerignore` and Dockerfile in sync.

A green deployment confirms the new Railway deployment reached success or sleep. Verify the next scheduled scan separately. The Worker and Mac reader have separate release steps. If deployment times out, check the deployment message against the commit SHA before retrying.

### Quiet hours

The hosted bot keeps the configured scan intervals. From 01:00 until 08:00 Kyiv time it queues automatic listing alerts, price drops and scan notices in SQLite. Manual requests still work. Scheduled delivery groups pending updates by recipient and morning. No updates means no message. Long digests split between cards. A missed trigger is recovered at the next wake. Use a system timezone database that includes `Europe/Kyiv` (installed in Docker).

### Optional owner sync

Connect the [local folder reader](#hourly-folder-reader-on-macos) first. Run `python3 mac_reader.py prepare` after code updates. Unload the reader using the command above. In its runtime directory, create `state/sync.json` with mode 600 and only `ORIGIN` and `READER_SECRET`. Move the previous reader plist to a private backup, then run `python3 mac_reader.py resume` to install the new schedule.

Update the server before the reader. At night the synced reader uploads generated cards for matched public posts to the owner's digest over the authenticated reader endpoint. Only the rule ID, morning timestamp and formatted card with its public link are sent. The local outbox retries unacknowledged cards. Raw posts, the source list, history and the Telegram session remain local. If the Mac sleeps or a scan finishes late, late matches are grouped after sync.

The reader pulls owner settings at minutes 18 and 48. It opens Telegram only when needed. Slower rules hold matches locally until their delivery slot. If the service cannot confirm the active rules, the reader skips that run. History requests expire after a day. One pending request is supported at a time. Local previews return up to 25 matches. Only the owner receives them.

### Operations

- Invite up to three guests via `/admin`. Approve each guest separately. Revoke access to remove their searches, results and pending deliveries. Guests can keep three searches each. Invite and copy links are single-use and expire after 24 hours.
- Select **Пульти** to create a model search. Use **Покоління й модуль** on an existing radio search to change priorities. The choices classify listing text and do not validate manufacturer configurations. M2 alone never implies MK2. A missing protocol does not mean the radio lacks ELRS. A 4-in-1 listing can match the non-ELRS preference. Editing the keywords converts the template to a custom search.
- Source URLs come from fixed templates. Custom searches query the first two distinct terms on OLX and Prom. All alternatives filter the resulting titles. Put the most specific model first. Configured catalog slugs take precedence. An unrecognized page is reported as unavailable.
- The Docker scanner processes pages sequentially. OLX fallback runs with page scripts disabled. On Linux the browser driver inherits a single CPU when the runtime permits it. The bot restores its original CPU set after starting the driver.
- After each cycle, compare `container_peak_mib` in the service logs with the memory limit. It is the cgroup high-water mark since container startup, including browser processes. A missing reading appears as `None`. Verify the card counts for all sources alongside this value.
- Identical successful pages are reused for ten minutes. On failure, dated matches from the last successful page can appear separately for up to seven days (256 cached pages). Cached fallback matches never trigger new listing alerts. A shared window allows 32 page requests per 30 minutes. Manual checks and activations share a fixed-window quota of four per hour per guest and twelve for the owner. These limits do not guarantee a hosting budget. Check peak memory, credit use and failed scans before adding users.
- Failed alerts retry on later cycles. After five failed attempts, open `/stats` to retry your own queue. Use `/admin` to pause scans, `/restart` to reset a dialog and the provider dashboard to recover a stopped container. In-flight requests may complete. To roll back, disable the Worker schedule, remove the webhook without dropping updates, unload the synced reader, back up and remove its sync file and restore the standalone reader schedule. Start only one polling process. Keep the database and export changed searches before switching modes.
