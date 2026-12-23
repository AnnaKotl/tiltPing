# Hosted bot field guide

For a running webhook installation. [Provisioning](SETUP.md#hosted-beta) and [standalone operation](SETUP.md#configure-standalone-searches) use different controls.

## Change what you track

Use the private bot chat. Commands open a new menu, so finish the current edit first. Use the newest buttons. `/restart` discards a draft and opens the menu. It cannot restart a server.

1. Send `/new`. Pick a radio model, a preset or **Власний пошук** (custom). For a different product, create a separate search with a unique name. Keep the old one paused.
2. For a custom search enter comma-separated alternatives, then optional extra terms. The rule is **one alternative AND one extra term**. Skip the second list to accept any alternative alone. Each list allows up to 12 phrases, 2–48 characters each. Use short phrases without URLs.
3. Enter a positive whole UAH amount or choose **Без ліміту**. This highlights prices up to that amount. Higher, missing and ambiguous prices remain visible. There is no general minimum price or strict range.
4. Choose 30 min, 1 h, 3 h, daily or weekly. Check **Джерела** (sources), then **Готово**. OLX and Prom serve all users. Only the owner can include their personal Telegram reader. Shafa is globally paused.
5. Save paused to review first, or activate to request a summary. Under `/menu` select the rule and use **Результати** to browse stored matches without an explicit rescan. **Перевірити сайти** requests a website preview, even for a paused rule. Previews update the baseline and can reuse the cache. An owner can request one Telegram history window (24 h, 7 d or 14 d) separately. The Mac must sync within 24 h.

### Copyable searches

Send one JSON object as plain text via `/menu` → **Імпорт**. Choose a new name if it already exists. Review the schedule and sources before saving. Prices below are example thresholds.

```json
{"name":"Radio case","any":["TX16S","TX16С"],"require":["case","чохол","кейс"],"budget_uah":800}
```

```json
{"name":"Soldering iron","any":["Pinecil","TS101"],"budget_uah":2500}
```

- Custom matches are normalized substrings. Spacing, punctuation and case are ignored. Word order inside a phrase matters. A case bundled with a radio can match a case search.
- Without explicit site slugs, at most the first two distinct generated terms query each website. Other alternatives still filter returned titles and Telegram text. Put specific terms first. Split a long list into focused searches only if the extra coverage warrants the requests.
- **Слова** edits both keyword lists. Changing a radio template's words converts it to custom. To keep model detection use **Покоління й модуль** instead. Changing the main terms clears saved page slugs. **Бюджет** and **Частота** can be edited separately. Save after editing.
- **Поділитися** creates a single-use link for an approved user, valid for 24 h. **Копія текстом** exports one rule. Portable keys are `name`, `any`, optional `require`, `budget_uah` and `radio`. A radio rule cannot also have `require`. Site slugs, `exclude`, account access, history, schedules and sources do not travel.
- Hosted rules live in SQLite on the mounted volume after initial seeding. Editing local `watch.json`, `WATCH_JSON` or `SEED_RULES` does not update existing hosted rules. Keep valid boot settings. See [standalone fields](SETUP.md#configure-standalone-searches) for local-only configuration.

## Pause and resume

| Scope | Pause | Resume | Consequence |
| --- | --- | --- | --- |
| One rule | `/menu` → rule → **Пауза** | **Увімкнути** | Keeps the rule and seen IDs. Clears pending deliveries for the rule and its history request. Local held cards may be discarded at sync. |
| All users | Owner `/admin` → **Пауза всіх перевірок** | **Відновити перевірки** | Holds scan deliveries. Menu replies still work. Queued alerts can arrive after resume. Schedules can still wake the service. |
| Owner's Mac only | `python3 mac_reader.py pause` | `python3 mac_reader.py resume` | Check `python3 mac_reader.py status`. The stop file persists. Website scans continue. Resume can run immediately. |
| Standalone process | `python monitor.py --stop` on that host | `python monitor.py --resume`, then start the process | Separate from the webhook service and the installed Mac reader. |

In-flight work may finish. Pausing can miss posts while shared cursors advance. A resumed owner rule with Telegram enabled can request a 24-hour preview if the queue is free. Website scans cover first pages only. **Видалити** deletes a rule. Revoking a guest removes their searches.

## Stop the hosted service completely

Use this only for an intentional outage affecting everyone. Disable **Actions → Railway** first and wait for any active deployment to finish. Re-enable the workflow only after recovery. Preserve the deployment source, configuration, private secrets and a verified backup of the database. Use a consistent SQLite backup including committed WAL data. Keep the volume at `/app/state`.

1. Pause all checks and wait for in-flight scans to finish. Pause the Mac reader. To prevent launches after login, unload its [LaunchAgent](SETUP.md#hourly-folder-reader-on-macos) and move its plist outside LaunchAgents.
2. Record both [Cron Triggers](scheduler/wrangler.toml). Remove both from the Worker settings or deploy an explicit empty `crons = []` list. Omitting the property can leave triggers active. Allow [up to 15 minutes](https://developers.cloudflare.com/workers/configuration/cron-triggers/) for propagation. A later deploy can re-enable them.
3. Verify the bot identity and current webhook. Call [deleteWebhook](https://core.telegram.org/bots/api#deletewebhook) with `drop_pending_updates=false`. Check that `getWebhookInfo.url` is empty. Keep long polling off. Telegram retains undelivered [incoming updates](https://core.telegram.org/bots/api#getting-updates) for at most 24 hours. Pending commands may run on reconnect.
4. Stop any other wake sources. In Railway remove only the [active deployment](https://docs.railway.com/deployments/reference) under Deployments. Preserve the service, project and volume. Verify no active deployment, automatic redeploy or cron. Storage can still consume credit.
5. Restore in reverse dependency order. Deploy the known working build with the same volume and credentials. Verify the domain, mounted state, `/health`, authenticated `/status` and global pause. If the database looks empty, stop and check the mount. Restore the [webhook and scheduler](SETUP.md#provision), then the synced reader. Confirm `/menu` works and review queued work before resuming all checks. Verify one natural cycle and its source reports.

## Diagnose before spending

| Symptom | First action |
| --- | --- |
| Empty or incomplete results | Check `/stats` (UTC) and the last report. Distinguish a successful zero from a failed page, a cache hit and a paused rule. Recheck title terms and sources. Cached fallback matches are dated and never generate fresh alerts. |
| Bot silent | Check quiet hours (01:00–08:00 Kyiv), global pause, webhook pending count and deployment state. Sleeping is expected. A cold start can process overdue scans and deliveries. Check `/stats` → **Повторити доставку** for failed alerts. |
| Local reader silent | Check the Mac is awake, the agent is loaded, sync succeeded and the folder still has its original ID and title. Respect Telegram cooldowns. |
| Quick-check quota | Wait for the window to expire. The owner has 12 previews per hour and each guest has 4. Activations and some edits also count. The shared page budget is 32 per 30 minutes, with a 10-minute successful cache. |
| High monthly usage | Check the actual plan, credits, reset date and projected spend. Pause unused rules, keep one precise term and lengthen intervals. Fixed clock and sync calls still run. Use full shutdown for long breaks. |
| Memory limit or repeated restarts | Check container peak, provider memory events, scan counts and durations. Less frequent runs do not reduce a single browser peak. Temporarily deselect OLX if Firefox fallback is implicated. Confirm coverage lost and monitor several cold starts. |
| Storage nearly full | Back up before maintenance. Inspect volume usage, SQLite and its WAL. Never delete live database files, session files or queues to recover space. |
| Cloudflare errors | Check scheduled events, exceptions, CPU time and HTTP status. A 202 acknowledges the trigger only. Compare `/status.tick` with the next `scan` and `Cycle` log entries. Avoid retry loops. |

Check [Railway Free and Trial](https://docs.railway.com/pricing/free-plan), [resource limits](https://docs.railway.com/pricing/plans) and [Workers limits](https://developers.cloudflare.com/workers/platform/limits/) before changing schedules. On Free, exhausted Railway credits stop workloads until renewal. At Trial expiry check the selected plan and redeploy on Free if needed. Never assume that a sleeping deployment, a quiet chat or a paused rule means zero cost.
