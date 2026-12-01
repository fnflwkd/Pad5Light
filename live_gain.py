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

    def wrap(self, factory):
        mailbox = self
        class Pipeline:
            def __init__(self, *args, **kwargs):
                self.inner = factory(*args, **kwargs)

            def process(self, *args, **kwargs):
                with mailbox._lock:
                    pending, mailbox._pending = mailbox._pending, None
                    if mailbox.lease is None or mailbox.lease.cancelled.is_set():
                        pending = None
                if pending is not None:
                    processing = self.inner.processing
                    processing.studio = replace(processing.studio, intensity=pending[0], haptics_gain=pending[1])
                return self.inner.process(*args, **kwargs)
        return Pipeline
