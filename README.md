# Asterisk Monitor for Home Assistant

A unified Home Assistant custom integration for Asterisk and FreePBX. A single AMI connection powers three independently configurable monitoring modules: call parking, queues, and voicemail.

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

### Manual installation

Copy the `custom_components/asterisk_monitor` directory into your Home Assistant `custom_components` directory, then restart Home Assistant.

## Configuration

During setup, enter the AMI server address, port (normally `5038`), username, and password. Choose which monitoring modules to enable.

Available settings include:

- **Call parking:** parking lot name and first/last parking extensions.
- **Queues:** queue update interval.
- **Voicemail:** default voicemail context, mailbox list, and voicemail update interval.

For FreePBX, enter mailbox numbers configured for the extensions. A value like `100` uses the selected default context; `100@default` specifies one explicitly. The integration does not discover mailboxes automatically from FreePBX's internal database.

## AMI permissions and security

Create a dedicated AMI account with the minimum read/event permissions required by the enabled modules. Exact permission categories depend on Asterisk version and manager configuration.

Restrict AMI access to the Home Assistant host using FreePBX/Asterisk ACLs and firewall rules. Do not expose TCP port 5038 to the public internet. Treat caller IDs and voicemail metadata as sensitive information.

## Compatibility and notes

- Uses standard AMI actions and events, including `QueueStatus`, `ParkedCalls`, `MailboxCount`, and `MessageWaiting`.
- Designed for Asterisk and FreePBX systems; tested with Asterisk 22.
- Queue monitoring uses periodic snapshots. Increase the refresh interval if needed on larger systems.
- Mailboxes are configured explicitly; automatic extension discovery is not included.
- Asterisk Monitor maintains one shared AMI connection for its enabled modules.
- Existing parking and queue integrations can remain installed while you validate your configuration and dashboards. Review entity IDs and Lovelace card compatibility before removing older integrations.
