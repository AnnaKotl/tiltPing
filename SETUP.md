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
| `photo_price_groups` | Optional lowercase group names from `groups`. A photo with only a price caption between `photo_min_uah` and `budget_uah` can trigger an unverified alert without a keyword match. Set both bounds. |
| `flags` | Optional labels for matching terms, e.g. `[{"all":["demo","unit"],"label":"Check condition"}]`. |

Use the part of an existing OLX address between `q-` and the final slash. For Prom and Shafa, use the catalog filename without `.html` or `.xhtml`. Slugs accept ASCII letters, digits, hyphens and underscores. Run `python monitor.py --probe` after edits.

## Optional Telegram reader

Bot delivery and group reading use separate credentials. For websites alone, leave `READ_GROUPS=0`.

1. On a trusted host, obtain `API_ID` and `API_HASH` using [Telegram's instructions](https://core.telegram.org/api/obtaining_api_id). Add both to `.env`.
2. Join the selected groups manually and add their public usernames to `groups`.
3. Run `python monitor.py --login`. Enter credentials only in the interactive terminal. Set `READ_GROUPS=1` and start the monitor.

The reader checks joined dialogs at startup and processes new incoming messages only in configured chats. It skips edits and history. During a 24-hour window, a repeated post ID is ignored. Similar posts with different IDs retain separate links and may arrive silently.

**Protect `state/reader.session`.** It grants account access even though tiltPing only reads posts. See [Telethon session security](https://docs.telethon.dev/en/stable/concepts/sessions.html). To split workloads, use `READ_SITES=1` and `READ_GROUPS=0` on the website host, then reverse those values on the trusted reader host. Each host needs its own state directory. Keep user credentials and session files off the website host.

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
- Keep `state/watch.sqlite` across restarts. It holds the baseline and outgoing queue. Failed deliveries retry after 60 seconds. Three consecutive page failures trigger an alert and polling backs off to at most one hour.
- If a session leaks, terminate the **tiltPing reader** session under Telegram **Settings → Devices** from a trusted device. Revoke exposed bot tokens through BotFather. Stopping the process does not revoke credentials.
