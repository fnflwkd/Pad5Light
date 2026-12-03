"""Session-local, coalesced gain updates; DSP changes only on its worker."""
from dataclasses import replace
import threading
from studio_gain import studio_gain


class GainMailbox:
    def __init__(self):
        self.lease = None
        self._lock = threading.Lock()
        self._pending = None

    def offer(self, intensity, haptics_gain):
        studio_gain(intensity, haptics_gain, 1)
        with self._lock:
            if self.lease is None or self.lease.cancelled.is_set():
                return False
            self._pending = (intensity, haptics_gain)
            return True

    def take(self):
        with self._lock:
            pending, self._pending = self._pending, None
            if self.lease is None or self.lease.cancelled.is_set():
                return None
            return pending

    def wrap(self, factory):
        mailbox = self
        class Pipeline:
            def __init__(self, *args, **kwargs):
                self.inner = factory(*args, **kwargs)

            def process(self, *args, **kwargs):
                pending = mailbox.take()
                if pending is not None:
                    processing = self.inner.processing
                    processing.studio = replace(processing.studio, intensity=pending[0], haptics_gain=pending[1])
                return self.inner.process(*args, **kwargs)
        return Pipeline
