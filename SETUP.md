# Setup and operations

For an existing shared bot, start with [daily operations](OPERATIONS.md). See [Hosted beta](#hosted-beta) for provisioning. Complete the [local setup](README.md#try-it-without-a-telegram-account) first. Run all commands in the project root with the virtual environment active.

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
