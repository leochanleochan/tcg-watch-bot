# Costco Pokémon Watch for Android

A Chrome/Edge extension reads the real Costco page in dedicated tabs and sends stock/queue alerts to the ntfy Android app. No Costco password is stored. No automatic buying or queue bypassing.

Version 1.0.1 supports Costco's custom `wr.costco.com` waiting-room host, including Perfect Order redirects. After updating, reload the extension from the browser's extensions page. Existing queue tabs are left alone; do not reload a queue tab just to activate the update. Newly loaded monitored pages use the updated detector. Session-specific queue links and tokens are never stored in the catalog or sent in alerts.

## Install on your Windows computer

1. Open `edge://extensions` or `chrome://extensions`.
2. Enable **Developer mode**, choose **Load unpacked**, and select this `costco-alerts` folder (the one containing manifest.json).
3. Click the extension's toolbar icon to open its dashboard. Pin it if needed.

## Connect your Android phone

1. Install [ntfy from Google Play](https://play.google.com/store/apps/details?id=io.heckel.ntfy). Allow notifications.
2. In the dashboard, save the randomly generated topic and copy it. Treat it as a secret: the default ntfy.sh service uses public topics, so anyone who knows the topic can read and publish messages.
3. In ntfy on your phone, tap **+** and subscribe to that exact topic on the default **ntfy.sh** server.
4. Click **Send test alert** on the computer. Confirm it arrives on your phone and opens Costco when tapped.
5. Click **Watch this product** for each desired listing. It opens one dedicated background tab per product. Inspect the tab and sign into Costco or choose your delivery location if required. If the page was initially unknown, reload it manually after setup.

## Behavior and limits

- Unavailable product pages refresh about every minute. A page script also reads visible state every 10 seconds. Sleep, browser scheduling, loading, and network delays affect timing. Keep Windows awake and the browser running. Disable browser sleeping-tab/memory-saver behavior for the watched Costco tabs if needed.
- Alerts identify an observed waiting room, enabled Add to Cart button, or a blocked page needing attention. No queue position or stock is guaranteed. Phone alerts link to the original Costco product, never a token-bearing desktop queue URL. Join the queue on your phone; a desktop session may not transfer.
- Queue, available, blocked, removed, and unrecognized pages are not automatically refreshed. This preserves a potential queue session, but unknown pages require manual inspection. If Costco changes markup or uses an unsupported queue host, detection may fail; the dashboard's timestamp indicates stale readings.
- Watches stop when their tabs close. Stop watching leaves tabs open. Existing watches may need restarting after a browser restart because tab IDs can change. The dashboard is authoritative; check it before a drop.
- Repeated identical alerts are suppressed until a confirmed unavailable reading resets the event. Failed sends retry while the same actionable state remains visible. Delivery acceptance by ntfy does not prove the phone displayed the alert; test the full path first.
- The 17 catalog entries were discovered on Costco.com or supplied by the user on December 11, 2026. Some are old listings and may never return. This is not an exhaustive or automatically updated catalog, and prices are not cached. Use the Costco search link for new listings. Galar Powers is Costco's page title although its product description references Paldea Friends.
- Only item names, event type, topic, and original public Costco product URLs are sent to ntfy.sh. The topic and watch history are saved locally in this browser profile. Pages are read locally; no Costco cookies, membership numbers, or queue tokens are sent to ntfy.

## Validation

Run `node --test --test-isolation=none tests/watch.test.cjs` from this folder. Fixture tests check state precedence and background integration with mocked browser APIs and notification delivery. A real browser extension/phone test is still required after installation. No actual phone notification is sent by the automated tests.

References: [Chrome alarms](https://developer.chrome.com/docs/extensions/reference/api/alarms), [ntfy publishing](https://docs.ntfy.sh/publish/), [Android subscription setup](https://docs.ntfy.sh/subscribe/phone/).
