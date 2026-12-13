"""Constants for Asterisk Monitor."""
from homeassistant.const import Platform

DOMAIN = "asterisk_monitor"
PLATFORMS = [Platform.SENSOR]

CONF_HOST = "host"
CONF_PORT = "port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_PARKINGLOT = "parkinglot"
CONF_SLOT_START = "slot_start"
CONF_SLOT_END = "slot_end"
CONF_QUEUE_INTERVAL = "queue_refresh_interval"
CONF_MAILBOXES = "mailboxes"
CONF_DEFAULT_CONTEXT = "default_context"
CONF_MAILBOX_INTERVAL = "mailbox_refresh_interval"
CONF_ENABLE_PARKING = "enable_parking"
CONF_ENABLE_QUEUES = "enable_queues"
CONF_ENABLE_VOICEMAIL = "enable_voicemail"

DEFAULT_PORT = 5038
DEFAULT_PARKINGLOT = "default"
DEFAULT_SLOT_START = 401
DEFAULT_SLOT_END = 403
DEFAULT_QUEUE_INTERVAL = 1
DEFAULT_MAILBOX_INTERVAL = 60
DEFAULT_CONTEXT = "default"
RECONNECT_SECONDS = 10
MAX_SLOT_COUNT = 200
