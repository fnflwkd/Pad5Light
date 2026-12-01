"""Bounded offline fixtures for Bridge capture/processing/output exercises.

Import after the runner isolates APPDATA/LOCALAPPDATA. These simulations expose
the explicitly fictional neutral/lease/flush contracts; they are not a Windows
renderer, Bridge control implementation, or firmware compatibility evidence.
No DSP is implemented here. Long runs retain counters, a rolling SHA256 and at
most diagnostic_limit recent events/packets, never an expanding PCM history.
"""
from collections import Counter, deque
from dataclasses import replace
import hashlib
import json

from bridge_output import (BridgeBinding, BridgeObservation, OfflineBridgeTransport,
                           REQUIRED_SIMULATED_CAPABILITIES, TemporarySettingsSnapshot)


class ManualClock:
    def __init__(self, now=10.):
        self.now = float(now)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)
        return self.now


def capture_device(channels=2, rate=48000, **changes):
    """Synthetic WASAPI row, with the existing verified-7.1 layout contract."""
    row = dict(index=4, name='Synthetic speakers [Loopback]', maxInputChannels=channels,
               defaultSampleRate=rate, hostApi=7, isLoopbackDevice=True,
               endpoint_id='capture-endpoint', channel_mask=0x63f if channels == 8 else 3,
               mix_channels=channels, is_default=True)
    row.update(changes)
    return row


def _limit(value):
    if type(value) is not int or value < 0:
        raise ValueError('diagnostic_limit must be a nonnegative integer')
    return value


class _Events:
    def _init_events(self, diagnostic_limit):
        self.counts = Counter()
        self.events = deque(maxlen=_limit(diagnostic_limit))
        self.hooks = {}
        self.failures = {}
        self.acks = {}

    def event(self, name):
        self.counts[name] += 1
        self.events.append(name)
        if name in self.hooks:
            self.hooks[name]()
        if name in self.failures:
            raise self.failures[name]
        return self.acks.get(name, True)


class SimulatedBridgeTransport(OfflineBridgeTransport, _Events):
    """Synchronous non-retaining sink with bounded optional diagnostics.

    Binding defaults are Pico2 W/physical DualSense/DS persona at the pinned
    source contract. They are synthetic IDs, never discovered device metadata.
    Failures/hooks/acks use method aliases observe/acquire/snapshot/apply/open/
    write/stop/discard/close/restore/release. acks['frames'] injects short writes.
    Remove a failures entry or restore an ack to True to permit cleanup retry.
    """
    def __init__(self, binding=None, *, diagnostic_limit=8, neutral=True):
        self._init_events(diagnostic_limit)
        if binding is None:
            binding = BridgeBinding('0123456789abcdef', 'simulated-controller',
                                    'bridge-render-endpoint', 'simulated-usb-container', 1)
        self.observation = BridgeObservation(binding, 3, 100, neutral,
                                             REQUIRED_SIMULATED_CAPABILITIES)
        self.recent_writes = deque(maxlen=diagnostic_limit)
        self.owner = None
        self.open = False
        self.stopped = True
        self.pending = False
        self.max_retained_blocks = 0
        self.write_count = 0
        self.total_frames = 0
        self.total_bytes = 0
        self._digest = hashlib.sha256()
        self.settings = b'original simulated complete state'
        self.owned_revision = None

    @property
    def payload_sha256(self):
        return self._digest.hexdigest()

    @property
    def retained_bytes(self):
        return sum(len(block.data) for _, block in self.recent_writes)

    def observe(self):
        self.event('observe')
        return self.observation

    def acquire(self, token, expected):
        if self.owner is not None or expected != self.observation:
            raise RuntimeError('Simulated atomic ownership acquisition rejected')
        self.owner = token
        self.event('acquire')

    def snapshot_settings(self, token):
        self.event('snapshot')
        if token is not self.owner:
            raise RuntimeError('Simulated settings ownership lost')
        payload = json.dumps({'settings': self.settings.hex(),
                              'neutral': self.observation.neutral}).encode('ascii')
        return TemporarySettingsSnapshot(self.observation.binding,
                                         self.observation.settings_revision, payload)

    def apply_temporary(self, token, saved):
        if (token is not self.owner or saved.binding != self.observation.binding
                or saved.settings_revision != self.observation.settings_revision):
            raise RuntimeError('Simulated conditional settings update rejected')
        self.settings = b'neutral simulated complete state'
        self.observation = replace(self.observation, neutral=True,
                                   settings_revision=self.observation.settings_revision + 1)
        self.owned_revision = self.observation.settings_revision
        self.event('apply')
        return self.observation

    def open_output(self, token, expected):
        if token is not self.owner or expected != self.observation:
            raise RuntimeError('Simulated output binding changed')
        self.open = self.pending = True  # Preserve debt after a partial open.
        self.stopped = False
        self.event('open')

    def write(self, token, block):
        if token is not self.owner or not self.open or self.stopped:
            raise RuntimeError('Simulated output is not owned and running')
        self.write_count += 1
        self.pending = True  # A simulated tail, never a stored PCM queue.
        self.event('write')
        accepted = self.acks.get('frames', block.frames)
        if type(accepted) is int and 0 <= accepted <= block.frames:
            payload = block.data[:accepted * 8]
            self._digest.update(payload)
            self.total_frames += accepted
            self.total_bytes += len(payload)
            self.recent_writes.append((token, block))
            self.max_retained_blocks = max(self.max_retained_blocks, len(self.recent_writes))
        return accepted

    def stop_output(self, token):
        result = self.event('stop')
        if result is True:
            self.stopped = True
        return result

    def discard_buffers(self, token):
        result = self.event('discard')
        if result is True:
            self.pending = False
        return result

    def close_output(self, token):
        result = self.event('close')
        if result is True:
            if self.pending or not self.stopped:
                raise RuntimeError('Simulated close before stop/drain acknowledgement')
            self.open = False
        return result

    def restore_settings(self, token, saved, expected):
        result = self.event('restore')
        if (token is not self.owner or saved.binding != self.observation.binding
                or self.observation.settings_revision != self.owned_revision):
            return False
        if result is True:
            original = json.loads(saved.payload)
            self.settings = bytes.fromhex(original['settings'])
            self.observation = replace(self.observation, neutral=original['neutral'],
                                       settings_revision=self.observation.settings_revision + 1)
        return result

    def release(self, token):
        result = self.event('release')
        if result is True:
            if self.owner is not None and token is not self.owner:
                return False
            if self.open or self.pending:
                return False
            self.owner = None
        return result


class SyntheticCapture(_Events):
    """CaptureSession-shaped source, generating one packet per read on demand.

    packet_factory(read_index) returns CapturePacket or None, or explicitly
    raises EOFError for source end. It must not collect a growing packet list.
    Its clock/timestamp policy is supplied by the test/benchmark, not hidden.
    """
    def __init__(self, config=None, *, packet_factory=None, source_rate=48000,
                 source_channels=2, diagnostic_limit=8):
        self._init_events(diagnostic_limit)
        self.config = config
        self.packet_factory = packet_factory
        expected = getattr(config, 'expected_device', None)
        if getattr(config, 'mode', None) == 'process':
            self.device = None
            self.source_rate = 48000
            self.source_channels = config.process_channels
        else:
            self.device = dict(expected) if expected is not None else capture_device(source_channels, source_rate)
            self.source_rate = int(self.device['defaultSampleRate'])
            self.source_channels = int(self.device['maxInputChannels'])
        self.closed = True
        self.status = 'not started'
        self.error = None
        self.read_count = 0

    def open(self):
        if not self.closed:
            raise RuntimeError('Synthetic capture is already open')
        self.closed = False
        self.status = 'capturing'
        self.event('open')
        return self

    def read(self):
        if self.closed:
            raise RuntimeError('Synthetic capture is closed')
        self.event('read')
        index = self.read_count
        self.read_count += 1
        return self.packet_factory(index) if self.packet_factory is not None else None

    def close(self):
        if self.event('close') is not True:
            raise RuntimeError('Synthetic capture close not confirmed')
        self.closed = True
        self.status = 'stopped'
