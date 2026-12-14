# Linux server monitor

Runs independently of Windows or Codex under the Linux user's systemd manager. The server itself must stay powered on and online. Only confirmed Costco waiting-room or Target drawing entry controls trigger Signal messages. This does not reserve stock or enter drawings.

The service uses a dedicated persistent Chromium profile, checks products about every five minutes, discovers Pokémon and One Piece candidates from Target search, and backs off a retailer host for 15 minutes after rate limits/challenges. Target Plus reseller listings are excluded from alerts. Public signed-out pages can hide drawing controls; those remain unknown. Costco may block server access. A running service does not mean every product can be verified.

`health.json` reports cycle timestamps, status counts and Signal/Discord setup readiness. Detailed local state, the Discord webhook URL and Signal account keys are in `.private/` (directory mode 700). No ports are exposed. Account keys and webhook secrets must never be committed, synced to this repository, printed or copied from the Windows Signal client. Link the server as its own device.

From the server app directory:

```sh
.venv/bin/python signal_client.py link
.venv/bin/python signal_client.py resolve
.venv/bin/python signal_client.py test
systemctl --user enable --now tcg-watch.service
systemctl --user status tcg-watch.service
```

Display `.private/signal-link.png` locally and scan it through Signal Settings → Linked devices. Linking grants account-level access; the sender only targets the exact, unique `Pokemon TCG Watch Room` group. Revoke the `TCG Watch Server` linked device to disconnect it. Successful test delivery means Signal accepted the message; verify display on the phone separately.

Run `.venv/bin/python monitor.py --once` for a read-only cycle; this never sends Signal alerts. Run `python -m unittest discover -s tests` for state/detection fixture tests (no network messages).

Stop with `systemctl --user disable --now tcg-watch.service`. Retain the local automation until a remote cycle and Signal test have succeeded. Scheduled chat notifications and independent web-search discovery are replaced by the server browser's direct checks and Target search discovery after cutover; there is no server-side Codex agent or chat-posting connector in this deployment.

## Discord channel

Create a webhook in Discord Server Settings → Integrations → Webhooks and select the alert channel. Pipe its URL to `.venv/bin/python discord_client.py configure`, then run `.venv/bin/python discord_client.py test`. Do not place the secret URL in shell arguments, source files or chat. The sender accepts only Discord HTTPS webhook destinations, disables mentions and requires a message receipt before marking delivery accepted.

Signal and Discord retain independent delivery status per event. If one fails, the next observed open reading retries that channel without resending to the successful channel. Server acceptance is distinct from a person seeing a phone notification.

## Walmart drawings

The public `https://www.walmart.com/shop/collectibles/draw` hub is checked each cycle for Pokémon and One Piece TCG. A validated future entry window generates an upcoming-drawing alert; its opening generates a separate entry-open alert. Each stage and destination retains its own delivery receipt. Closed sections, past windows, results dates and unrelated collectibles do not trigger alerts. Missing time zones and human-verification pages remain unverified; rate limits and challenges back off for 15 minutes. No entry buttons, verification challenges, payment fields or checkout actions are automated. Walmart drawing entry can authorize an automatic purchase if selected; the monitor never submits entries.

During migration, automatic server delivery is gated off even after an individual channel's test. Once all requested destinations are tested and the local automation is retired, write `{"enabled":true}` to `.private/activation.json` to activate the server's automatic alerts. This prevents duplicate local/server notifications during setup. Setup tests do not require activation.
