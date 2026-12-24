"""What several modules need."""

from datetime import timedelta
import logging

DOMAIN = "sonnenhaus"
LOGGER = logging.getLogger(__package__)

SIGNAL_READY = f"{DOMAIN}_ready"  # an entry was (re)loaded

CONF_VALUES = "values"  # options: input key -> entity

# Sonnenhaus forgets a value after a minute, so that a crash here can't steer the house.
INTERVAL = timedelta(seconds=10)
