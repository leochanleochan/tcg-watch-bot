# Linux server monitor

Runs independently of Windows or Codex under the Linux user's systemd manager. The server itself must stay powered on and online. Only confirmed Costco waiting-room or Target drawing entry controls trigger Signal messages. This does not reserve stock or enter drawings.

The service uses a dedicated persistent Chromium profile, checks saved products about every five minutes, attempts Pokémon TCG and One Piece TCG discovery from Target search every 10 minutes, and backs off a retailer host for 15 minutes after rate limits/challenges. New Target candidates are checked in the same cycle before Walmart checks. Discovery currently reads the configured search result pages, not every Target result page. `health.json` reports `targetDiscovery` status for each search and marks missing or blocked results as limited coverage. Target Plus reseller listings are excluded from alerts. Public signed-out pages can hide drawing controls; those remain unknown. Costco may block server access. A running service does not mean every product can be verified.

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

Signal and Discord sends run concurrently so a slow Signal operation does not delay Discord. Existing per-channel receipts still prevent repeat sends to successful destinations.

Create a webhook in Discord Server Settings → Integrations → Webhooks and select the alert channel. Pipe its URL to `.venv/bin/python discord_client.py configure`, then run `.venv/bin/python discord_client.py test`. Do not place the secret URL in shell arguments, source files or chat. The sender accepts only Discord HTTPS webhook destinations, disables mentions and requires a message receipt before marking delivery accepted.

Signal and Discord retain independent delivery status per event. If one fails, the next observed open reading retries that channel without resending to the successful channel. Server acceptance is distinct from a person seeing a phone notification.

## Walmart drawings

Enable the Walmart reminder by installing `tcg-walmart-reminders.service` and `tcg-walmart-reminders.timer` in `~/.config/systemd/user/`, running `systemctl --user daemon-reload`, and enabling it with `systemctl --user enable --now tcg-walmart-reminders.timer`. The timer sends one reminder per entry window to Discord and Signal, starting 30 minutes before entries open. A reminder can only be sent once a source has provided a start and end time.

When the official hub is blocked or unreadable, the server checks public Walmart drawing reports from Rincon TCG and Printed Price about every 10 minutes. Alerts label the source and reported status, and require a current entry window. The fallback groups reports by game, closing time, and stage, with a separate receipt for each channel. The Target drawing timer and Walmart fallback run on the server. Source freshness and coverage vary, so some drawings may be missed.

The public `https://www.walmart.com/shop/collectibles/draw` hub is checked each cycle for Pokémon and One Piece TCG. A validated future entry window generates an upcoming-drawing alert; its opening generates a separate entry-open alert. Each stage and destination retains its own delivery receipt. Closed sections, past windows, results dates and unrelated collectibles do not trigger alerts. Missing time zones and human-verification pages remain unverified; rate limits and challenges back off for 15 minutes. No entry buttons, verification challenges, payment fields or checkout actions are automated. Walmart drawing entry can authorize an automatic purchase if selected; the monitor never submits entries.

During migration, automatic server delivery is gated off even after an individual channel's test. Once all requested destinations are tested and the local automation is retired, write `{"enabled":true}` to `.private/activation.json` to activate the server's automatic alerts. This prevents duplicate local/server notifications during setup. Setup tests do not require activation.

## Costco discovery and coverage

The server checks Restockd about every five minutes for fresh Costco U.S. Pokémon product posts, including products outside the saved list. Discord and Signal receive a labeled update for listings, stock reports, open queues, and sellouts. Set `costcoAllRestockdProducts` to `false` to restrict monitoring to queue reports for the saved products.

The Costco discovery pass also searches for `pokemon 30th anniversary` and reads the visible product suggestions from the search box when available. Suggested products are checked for a queue in the same way as listings from the results page.

The server reads the Restockd Pokémon feed, page 4, and Pokémon News. An update needs a direct Costco U.S. product link and a posting time within the last 90 minutes. These pages may lag Costco.

Watched product checks run before Walmart and search discovery. Already retained waiting-room tabs are inspected without navigating or refreshing, even while the product host is in backoff.

Public Costco searches for Pokemon and Pokemon cards are attempted every five minutes, when Costco is outside backoff. The scanner follows available next-page links for those searches, with a budget of six result pages per cycle. Remaining pages resume on subsequent cycles. Matching Costco card-product links are added to the local catalog with query strings removed, and checked for a waiting room in the same cycle. A search result alone never triggers a waiting-room alert. Empty or unloaded results are marked unverified, not proof that no waiting rooms exist.

This scans public Pokemon search results, not every Costco page or an official waiting-room feed. Unlisted products, links absent from rendered search results, pagination without accessible links, and blocked pages can still be missed. `health.json` reports pages checked, discovered links, pending pages, backoff, and the limited coverage scope. A bounded or unfinished scan is not full-site coverage.

If all watched Costco readings remain blocked, deferred, or failing for at least 15 minutes, the service sends a monitoring-problem notice through each configured channel. It sends a recovery notice after readings resume, without claiming full coverage or an open queue. These notices use separate delivery receipts and do not send during `--once` checks. Detailed discovery and coverage state appears in `health.json`.

Known products and discovery are normally attempted about every five minutes, plus page processing time. Result pages beyond the per-cycle budget take additional cycles. Retailer blocks can prevent detection indefinitely; the service cannot promise immediate alerts. Verify a real queue detection and delivery on the intended network before relying on it. This process cannot report its own failure while it is stopped; independent uptime monitoring is still needed for that case.

## Target Pokemon and One Piece drawing reports every 10 minutes

`target_reports.py` supplements the existing direct Target checks. It reads the public Rincon TCG Target Pokemon drawing report and checks Printed Price for supporting Pokemon reports and One Piece Target drawings. It does not perform a general web search or scan every Target listing. Only report cards explicitly marked open, with a direct Target product link and an unexpired closing time with a time zone, can trigger messages. One Piece reports must identify Target as the retailer and a drawing as the entry method; deadline-free or ambiguous reports never generate alerts. Report pages can lag Target or omit drawings.

Messages say **reported open**, include the source and reported deadline, and explicitly say the enabled entry button has not been independently verified. Signal and Discord receipts in `.private/target-drawing-reports.json` prevent repeat alerts for the same item and deadline; failed destinations can retry while that report remains open. A new deadline is treated as a new drawing window. Missing or unrecognized source pages remain unavailable. `target-reports-health.json` records the last check and source/delivery status. Private state must be migrated with the service to preserve deduplication.

Deploy `target_reports.py` alongside the other server modules. Copy `tcg-target-reports.service` and `tcg-target-reports.timer` to `~/.config/systemd/user/`, then run:

```sh
systemctl --user daemon-reload
.venv/bin/python target_reports.py --check-only
systemctl --user enable --now tcg-target-reports.timer
systemctl --user start tcg-target-reports.service
systemctl --user list-timers tcg-target-reports.timer
```

The timer runs at :00, :10, :20, :30, :40 and :50 each hour and catches up after downtime. It runs independently of Windows or Codex while the server is online. It does not replace or stop `tcg-watch.service`. It uses the same tested notification channels and activation setting. Disable it with `systemctl --user disable --now tcg-target-reports.timer`.

## Premium Bandai USA

The server checks the Card Games category about every five minutes and sends Discord and Signal alerts when a listing becomes in stock or opens for preorder. An alert includes its price when listed and its product link. Closed preorders, drawings, and upcoming items are excluded. The server keeps notification receipts and only marks absent products unavailable after a complete read.
