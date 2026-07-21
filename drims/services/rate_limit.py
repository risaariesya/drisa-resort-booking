import re
import threading
import time
from collections import deque
from functools import wraps

from flask import abort, current_app, request


_LOCK = threading.Lock()


def _config_key(bucket):
    return "RATE_LIMIT_{}".format(re.sub(r"[^A-Z0-9]+", "_", bucket.upper()))


def rate_limit(bucket, default_limit, window_seconds=60):
    """Apply a small per-process/IP limit until a shared limiter is introduced."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            limit = int(current_app.config.get(_config_key(bucket), default_limit))
            if limit < 1:
                abort(429, "Terlalu banyak permintaan. Sila cuba sebentar lagi.")

            now = time.monotonic()
            identity = request.remote_addr or "unknown"
            state = current_app.extensions.setdefault("drims_rate_limits", {})
            key = (bucket, identity)
            with _LOCK:
                attempts = state.setdefault(key, deque())
                cutoff = now - window_seconds
                while attempts and attempts[0] <= cutoff:
                    attempts.popleft()
                if len(attempts) >= limit:
                    abort(429, "Terlalu banyak permintaan. Sila cuba sebentar lagi.")
                attempts.append(now)
            return view(*args, **kwargs)

        return wrapped

    return decorator
