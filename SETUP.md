# Setup and operations

Complete the [local setup](README.md#try-it-without-a-telegram-account) first. Run all commands in the project root with the virtual environment active.

## Pair a Telegram bot

1. Create a dedicated bot with [BotFather](https://t.me/BotFather) using `/newbot`. Pairing uses `getUpdates` and requires a bot with no webhook or competing polling client.
2. Run `cp -n .env.example .env && chmod 600 .env`. Set `BOT_TOKEN` in `.env`. Use plain `KEY=value` lines without quotes. Existing environment variables take precedence.
3. Run `python monitor.py --pair`. Send the generated command to the bot in a private chat within two minutes. Copy the printed `CHAT_ID` into `.env`.
4. Run `python monitor.py --test`. Confirm that the test message reached the expected chat.

To deliver to a private channel instead, grant the bot permission to post there. Keep `CHAT_ID` configured and set `CHANNEL_ID` to the numeric channel ID starting with `-100`. Check the membership and repeat the delivery test. The bot checks the channel type and rejects public usernames.

## Configure searches

Edit the local `watch.json` and restart the process after changes. See [watch.example.json](watch.example.json) for a working example.

| Field | Meaning |
| --- | --- |
| `groups` | Top-level array of public Telegram usernames, without links. Defaults to an empty list. |
| `searches[].name` | Unique label and storage key. Renaming a search resets its website baseline. |
| `enabled` | Defaults to true. Disable a search without deleting it. |
| `any` | At least one keyword must match. Matching ignores case, punctuation and spacing. |
| `require` / `exclude` | If provided, require one additional keyword or reject any listed keyword, respectively. |
| `budget_uah` | Highlight prices at or below this amount. Higher and unknown prices still appear. |
| `olx` / `prom` / `shafa` | Arrays of page slugs. Omit a site to skip it. |
| `photo_price_groups` | Optional lowercase usernames of monitored Telegram sources. A photo with only a price caption between `photo_min_uah` and `budget_uah` can trigger an unverified alert without a keyword match. Set both bounds. |
| `flags` | Optional labels for matching terms, e.g. `[{"all":["demo","unit"],"label":"Check condition"}]`. |

Use the part of an existing OLX address between `q-` and the final slash. For Prom and Shafa, use the catalog filename without `.html` or `.xhtml`. Slugs accept ASCII letters, digits, hyphens and underscores. Run `python monitor.py --probe` after edits.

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

This optional macOS agent accepts commands only from the paired owner in the paired private bot chat. Use a dedicated bot with no webhook or other polling client. Complete folder setup first. Run these commands from the checkout after an update.

```sh
python3 mac_reader.py prepare
python3 mac_reader.py menu-on
```

Send `/start` or `/menu` to list searches. Use `/new` to create one, `/stats` for scan counts and `/settings` for the schedule. The `/help` guide preserves an unfinished draft. The interface is in Ukrainian. The menu uses long polling while the Mac is awake. Hourly monitoring runs separately. Railway and website rules are independent.

- Select a template or create a search. Enter a name, comma-separated alternatives, optional additional terms and a separate UAH budget. One alternative and one additional term must match if both lists are present. The budget highlights matches. Price-only photos keep their original range.
- New and imported searches start paused. Preview a paused rule or enable it for future folder scans. Changes apply on the next hourly run. A running scan and pending alerts can still finish. The shared folder cursor advances even when a rule is paused.
- Select a rule and run a one-time preview for 24 hours, 7 days or 14 days. Only accessible Telegram history is checked. Results use local timestamps and a temporary queue. Browse five matches per page. The last preview is held in memory until replaced or restarted. Source failures are marked. A preview stops after 25 minutes or before the next scheduled scan. Telegram rate limits may delay further reads.
- Copy a rule as JSON text. Review the name, terms and budget before sharing it. The importer accepts only `name`, `any`, `require` and `budget_uah`. Source lists, access details, exclusions and labels stay local. Import creates a separate rule with a unique name. No files or links are required.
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

Use a private environment with a persistent volume mounted at `/app/state` if the app is under `/app`. Use one replica and no public endpoint. Install Python dependencies and curl. Shafa also needs Chromium with its sandbox available. Test browser support and memory limits before enabling Shafa.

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

- Run `python monitor.py --stop` on each host to set a persistent stop flag. In-flight requests may finish. Run `python monitor.py --resume` to clear the flag, then explicitly start the process or service again.
- Keep `state/watch.sqlite` across restarts. It holds the baseline and outgoing queue. In continuous mode failed deliveries retry after 60 seconds. Three consecutive page failures trigger an alert and polling backs off to at most one hour. Scheduled jobs retry on the next run.
- If a session leaks, terminate the **tiltPing reader** session under Telegram **Settings → Devices** from a trusted device. Revoke exposed bot tokens through BotFather. Stopping the process does not revoke credentials.

### Railway website deployment

Use a dedicated service with a persistent volume mounted at `/app/state`. Set `WATCH_JSON` as described above. No inbound domain is needed. The Linux image uses Firefox for OLX and Shafa. Local scans default to curl for OLX and sandboxed Chromium for Shafa.

The container runs `scheduled.py` once. When the bot is not yet paired, successful scans still write baselines and queue new matches. Set `BOT_TOKEN` and `CHAT_ID` in the service variables after pairing. Deploy the updated variables. The next run drains the queue. Do not upload a Telegram account session.

Verify the live cron expression `17 * * * *` and restart policy `NEVER` in Railway after deploying. For CLI uploads, the platform may require explicitly setting both service properties. Check cron history for completed runs and inspect counts per source. A successful build alone does not confirm access to listings. Deactivate the schedule when monitoring is no longer needed.
