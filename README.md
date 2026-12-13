# Asterisk Monitor for Home Assistant

A unified Home Assistant custom integration for Asterisk / FreePBX. One AMI connection powers three independently configurable modules: call parking, queues, and voicemail.

> **Development status: 0.1.1 — initial scaffold.** This is an early development release and needs testing against your Asterisk/FreePBX installation before operational use. It is not yet a migration replacement for the existing parking and queue integrations.

## Features

### Call parking
- Configurable parking lot and inclusive slot range (defaults: `default`, slots `401–403`).
- Per-slot state: `Free`, `Call Waiting`, or `Unknown`.
- Caller ID, caller name, and channel attributes.
- Total parked calls sensor.

### Queues
- Waiting calls and caller detail attributes.
- Available agents deduplicated globally by AMI interface across queues.
- Paused and in-call agents excluded from the available count.
- Abandoned-call totals from each queue's `QueueParams` snapshot.
- Configurable `QueueStatus` refresh interval (1–120 seconds; default 1 second).

### FreePBX voicemail
- Explicit mailbox list: comma-separated mailbox numbers or `mailbox@context` values.
- Configurable default context (defaults to `default`).
- Per-mailbox new, old, urgent, and total message sensors.
- Aggregate new, old, and total voicemail sensors.
- `MessageWaiting` events trigger an immediate `MailboxCount` refresh; periodic refresh reconciles message counts.
- Read-only: voicemail audio is not retrieved, played, or deleted.

## Installation via HACS

1. In Home Assistant, open **HACS → Integrations**.
2. Open the three-dot menu → **Custom repositories**.
3. Add `https://github.com/anazario93/ha-asterisk-monitor` and select **Integration**.
4. Install **Asterisk Monitor**, then restart Home Assistant.
5. Go to **Settings → Devices & services → Add integration** and select **Asterisk Monitor**.

Manual installation: copy `custom_components/asterisk_monitor` into the Home Assistant `custom_components` directory, then restart.

## Configuration

Enter the AMI host, port (normally `5038`), username, and secret. Select the modules independently.

- Parking lot and slot range.
- Queue snapshot interval.
- Default voicemail context and comma-separated mailbox list.
- Voicemail fallback refresh interval (15–3600 seconds; default 60 seconds).

For FreePBX, enter mailbox numbers configured for the extensions. A value like `100` uses the selected default context; `100@default` specifies one explicitly. The integration does not scrape FreePBX's internal database.

## AMI permissions and security

Create a dedicated AMI account with the minimum read/event permissions required by enabled modules. Exact permission categories depend on Asterisk version and manager configuration. Restrict AMI access to the Home Assistant host using FreePBX/Asterisk ACLs and firewall rules. Do not expose TCP 5038 to the public internet. Treat caller IDs and voicemail metadata as sensitive.

## Compatibility and known limitations

- Initial target: Asterisk 22 / FreePBX, using standard AMI actions/events (`QueueStatus`, `ParkingStatus`, `MailboxCount`, and `MessageWaiting`).
- Queue refresh is a full snapshot; increase the interval on larger systems if needed.
- Mailboxes are configured explicitly; automatic extension discovery is not included.
- This integration uses one AMI connection for its own modules. Existing parking and queue integrations use separate connections until removed.
- Existing entity IDs and Lovelace card compatibility must be checked during migration. Do not remove the older integrations until the new integration is validated.
- Live AMI behavior, permissions, Home Assistant compatibility, and FreePBX behavior still require testing.

## Development

The integration uses one shared AMI client and coordinator. Parking, queue, and voicemail data use the same authenticated socket and event stream.
