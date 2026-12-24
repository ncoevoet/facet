"""Give a new file or folder its final name although Windows still holds it.

Windows refuses to rename or replace a file while another program, usually a virus scanner, reads it.
"""

import os
import time

# How long a virus scanner may hold a new file. Elsewhere a refusal is final.
HELD_SECONDS = 10 if os.name == "nt" else 0
# The same for a file that only saves time later: it is not worth a long wait.
CACHE_HELD_SECONDS = 2


def retry_while_held(action, seconds):
    """Call ``action`` until it is not refused any more, for at most ``seconds``."""
    give_up = time.monotonic() + seconds
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= give_up:
                raise
            time.sleep(0.1)


def replace_file(source, target, *, cache=False):
    """``os.replace`` that waits for a held file, shorter for a ``cache`` file."""
    retry_while_held(lambda: os.replace(source, target),
                     min(CACHE_HELD_SECONDS, HELD_SECONDS) if cache else HELD_SECONDS)
