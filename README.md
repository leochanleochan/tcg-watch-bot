# TCG Watch Bot

Monitor Costco waiting rooms and Target/Walmart drawing opportunities for Pokemon and One Piece trading cards. The Linux server sends confirmed alerts to Discord and Signal and runs independently of the Windows computer.

## Features

- Costco: discover additional Pokemon card listings through public searches about every five minutes, follow available result-page links within a per-cycle budget, and check saved and newly discovered products for waiting-room redirects. This is limited search coverage, not a scan of every Costco page.
- Target: search for new Pokemon TCG and One Piece TCG candidates every 10 minutes and check candidates for enabled drawing-entry controls in the same cycle. Saved products are checked about every five minutes.
- Target drawing reports: a separate server timer checks public Pokemon and One Piece drawing reports every 10 minutes and sends clearly labeled reported-open alerts with per-channel deduplication. These reports supplement direct checks and can lag Target.
- Walmart: watch the collectibles drawing hub for upcoming entry windows and openings. Closed sections and results dates do not trigger entry alerts.
- Notifications: separate delivery receipts and retries for Discord and Signal. Discord uses the sender name **TCG Watch Bot**. Signal messages include a "Sent by ChatGPT" footer.
- Operation: a user systemd service checks about every five minutes and backs off after rate limits or human-verification challenges.

An optional Chrome/Edge extension watches Costco pages and sends Android notifications through ntfy.

## Coverage limits

A running service does not prove a retailer is accessible. Costco can rate-limit server requests; Target can hide drawing controls from signed-out visitors; Walmart can require human verification. These conditions remain unknown or blocked and do not trigger availability alerts. The monitor does not bypass challenges, enter drawings, reserve stock, or make purchases.

Notification acceptance by Discord or Signal is separate from someone seeing a phone notification. Keep the Linux server powered on and connected to the internet.

## Repository layout

| Path | Purpose |
| --- | --- |
| `server/` | Linux monitor, retailer detection, Discord/Signal senders, service unit and tests |
| `catalog.js` | Public Costco product watch list |
| `target-catalog.json` | Public Target watch list and discovery URLs |
| `server/catalog.json` | Generated server watch-list configuration |
| `manifest.json`, `background.js`, `content.js`, `dashboard.*` | Optional Costco browser extension |
| `signal_bridge.py` | Earlier Windows Signal sender |
| `docs/browser-extension.md` | Browser-extension and Android setup |

## Server setup

See [server/README.md](server/README.md) for service operation, linking Signal, configuring the Discord webhook, and activating delivery. Dependencies are listed in [server/requirements.txt](server/requirements.txt). The Signal helper expects signal-cli 0.14.11 and a Java 25 runtime under `server/runtime/`; downloaded runtimes and account data are deliberately excluded from Git.

To regenerate the server watch list after editing the source catalogs, run from the repository root:

```sh
node server/build-catalog.mjs
```

Deploy server files to the service's configured application directory. The supplied unit uses `~/apps/pokemon-tcg-watch`. Preserve `.private/`, the runtime, the virtual environment, and any server-discovered catalog entries when updating an existing installation.

## Checks

From the repository root:

```sh
python -m unittest discover -s server/tests -v
node --test --test-isolation=none tests/watch.test.cjs
```

These fixture tests do not send messages or submit drawing entries. Real delivery setup uses explicitly labeled test messages.

## Local data

`.gitignore` excludes Discord webhook URLs, Signal account keys, browser profiles, runtime status, downloaded packages, deployment archives and generated Python caches. Credentials stay on the machine where the sender runs. Never commit `.private/` or paste credentials into source files.

Walmart drawing entry may authorize an automatic purchase if selected. Review the retailer's rules before entering manually.
