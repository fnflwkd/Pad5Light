"""One pending value per control and session, consumed only by its owner."""
from dataclasses import replace
import threading
from studio_gain import studio_gain


class _SessionMailbox:
    def __init__(self):
        self.lease = None
        self._lock = threading.Lock()
        self._pending = None

    def _offer(self, value):
        with self._lock:
            if self.lease is None or self.lease.cancelled.is_set():
                return False
            self._pending = value
            return True

    def take(self):
        with self._lock:
            pending, self._pending = self._pending, None
            if self.lease is None or self.lease.cancelled.is_set():
                return None
            return pending


class CurveMailbox(_SessionMailbox):
    def offer(self, curve):
        from xinput_pipeline import validate_curve
        return self._offer(validate_curve(curve))


class GainMailbox(_SessionMailbox):
    def offer(self, intensity, haptics_gain):
        studio_gain(intensity, haptics_gain, 1)
        return self._offer((intensity, haptics_gain))

    def wrap(self, factory, *, curves=None):
        """XInput owns both controls here. Bridge has no motor adapter."""
        mailbox = self
        class Pipeline:
            def __init__(self, *args, **kwargs):
                self.inner = factory(*args, **kwargs)

            @property
            def studio_settings(self):
                """Keep already applied live values when Bridge drops its DSP history."""
                return self.inner.processing.studio

            def process(self, *args, **kwargs):
                pending = mailbox.take()
                if pending is not None:
                    processing = self.inner.processing
                    processing.studio = replace(processing.studio, intensity=pending[0], haptics_gain=pending[1])
                if curves is not None:
                    curve = curves.take()
                    if curve is not None:
                        self.inner.motors.set_curve(curve)
                return self.inner.process(*args, **kwargs)
        return Pipeline
