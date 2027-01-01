# tiltPing

[Українською](README.uk.md)

tiltPing Desktop tracks listings and price changes on OLX, Prom and selected Telegram chats.
You can start with marketplace searches and connect Telegram later for chat search or phone alerts.

## Use tiltPing on your computer

| If you have… | What to do |
| --- | --- |
| A Desktop package for your OS | Get it from [GitHub Releases](https://github.com/AnnaKotl/tiltPing/releases). Check the OS and chip, [verify the download](DISTRIBUTION.md#verify-a-download), then extract the entire ZIP. Open `tiltPing.app` on macOS or `tiltPing.exe` on Windows. |
| A source archive | Install Python and follow the [source setup](SETUP.md#run-desktop-from-source) for macOS or Windows. |

The current public release offers source archives. Choose the source setup to try it today.

1. Enter a product name and pick a source.
2. Set a check interval and an optional budget in UAH. USD and EUR prices are compared using approximate [NBU conversions](SETUP.md#desktop-privacy).
3. Start the search. The first successful check fills **Matches** without sending alerts.

Press **⌘F / Ctrl+F** to search saved results. Use the clock to see price history.

Keep the app running and your computer awake and online. Marketplace searches work without a Telegram account.

[Desktop guide](SETUP.md#desktop) · [Telegram chats](SETUP.md#telegram-chats) · [Phone alerts](SETUP.md#phone-alerts) · [Local data and reset](SETUP.md#clear-local-data)

## Work with the repository

Clone the project to explore it, or fork it first if you want to send changes.

```sh
git clone https://github.com/AnnaKotl/tiltPing.git
cd tiltPing
```

| Goal | Start here |
| --- | --- |
| Run or modify Desktop | [Python setup](SETUP.md#run-desktop-from-source) and [Desktop checks](SETUP.md#build-and-verify) |
| Run the monitor from a terminal or on a schedule | [Standalone CLI](SETUP.md#standalone-cli-and-shared-service) |
| Run your own shared Telegram bot | [Self-hosting](SETUP.md#hosted-beta) and [operations](OPERATIONS.md) |
| Contribute a fix or build a package | [Contributing](CONTRIBUTING.md) and [distribution](DISTRIBUTION.md) |

You can reuse the project under [AGPL-3.0-only](LICENSE). Brand, artwork and third-party terms are covered separately in [NOTICE](NOTICE.md). Check the license in the revision you use.

[Report a bug, ask a question or suggest a feature](https://github.com/AnnaKotl/tiltPing/issues/new/choose) · [Private security reports](SECURITY.md)
