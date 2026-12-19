"""Controller-independent DS5Light capture and channel preprocessing.

The capture owner polls ``read`` and owns cancellation/output safety. No Studio
HID, RAM Audio Haptics setting, or four-channel playback device is required.
ChannelMixer is reused; a shared streaming linear resampler preserves phase
across capture reads instead of rounding each packet's duration independently.
"""
from dataclasses import dataclass
import sys
import time

import numpy as np
import pyaudiowpatch as pa

from input_resampler import StreamingStereoResampler
from channel_mix import ChannelMixer
from process_audio import ProcessBufferExpired, ProcessCaptureStream, ProcessStartupCleanupError
from process_list import process_identity
from windows_audio import attach_endpoint_ids
from xinput_diagnostics import finite_or_none


SAMPLE_RATE = 48000
CAPTURE_FRAMES = 480  # Preserve the existing DS5Light capture packet boundary.
PROCESS_MIN_BUILD = 20348


def process_capture_supported():
    """Permit the shared DS5 helper on Windows; READY determines capability.

    The documented API minimum is 20348, but a build-number guess must not
    reject a machine where the existing DS5 process helper actually succeeds.
    This is permission to try, not proof of process isolation support.
    """
    return sys.platform == 'win32'


def _loopback_rows(client):
    api = client.get_host_api_info_by_type(pa.paWASAPI)['index']
    rows = attach_endpoint_ids([
        dict(row) for row in client.get_device_info_generator()
        if row['hostApi'] == api
    ])
    try:
        default_loopback = client.get_default_wasapi_loopback()
    except (OSError, LookupError):
        # PyAudioWPatch raises LookupError if the default speaker has no
        # loopback analogue. Keep explicit inputs available, never pick one.
        default_index = None
    else:
        default_index = int(default_loopback['index'])
    return [dict(row, is_default=int(row['index']) == default_index) for row in rows
            if row.get('isLoopbackDevice') and row.get('maxInputChannels', 0) > 0]


def list_loopback_devices():
    """Enumerate WASAPI render-loopback inputs without capturing audio."""
    client = pa.PyAudio()
    try:
        return _loopback_rows(client)
    finally:
        try:
            client.terminate()
        except Exception:
            # Use the same retained inventory owners as Studio enumeration;
            # the unified desktop barrier retries them before any new output.
            from audio import _CLEANUP_LOCK, _PENDING
            with _CLEANUP_LOCK:
                _PENDING.add(client)
            raise


@dataclass(frozen=True)
class CaptureConfig:
    mode: str = 'device'
    device_index: int | None = None
    process_pid: int | None = None
    process_channels: int = 6
    rear: bool = False
    lfe: bool = False
    center: bool = False
    limiter: str = 'hard'
    expected_device: dict | None = None
    expected_process: tuple | None = None
    device_name: str | None = None

    def __post_init__(self):
        if self.mode not in ('device', 'process'):
            raise ValueError('Capture mode must be device or process')
        if self.device_index is not None and (type(self.device_index) is not int or self.device_index < 0):
            raise ValueError('Device index must be a nonnegative integer')
        if self.process_pid is not None and (type(self.process_pid) is not int or self.process_pid <= 0):
            raise ValueError('Process PID must be a positive integer')
        if self.mode == 'process' and self.process_pid is None:
            raise ValueError('Process capture requires an explicitly selected PID')
        if self.mode == 'device' and self.process_pid is not None:
            raise ValueError('Device capture cannot also specify a process PID')
        if self.mode == 'process' and self.device_index is not None:
            raise ValueError('Process capture cannot also specify a loopback device')
        if self.device_name is not None and (
                self.mode != 'device' or not isinstance(self.device_name, str) or not self.device_name.strip()):
            raise ValueError('A named loopback input requires a nonempty device name in device capture mode')
        if type(self.process_channels) is not int or self.process_channels not in (2, 6, 8):
            raise ValueError('Process capture channels must be 2, 6, or 8')
        if self.limiter not in ('hard', 'soft'):
            raise ValueError('Channel limiter must be hard or soft')
        if any(type(value) is not bool for value in (self.rear, self.lfe, self.center)):
            raise ValueError('Channel routing flags must be bool')
        if self.expected_device is not None:
            if not isinstance(self.expected_device, dict):
                raise ValueError('Expected device must be an enumeration row')
            object.__setattr__(self, 'expected_device', dict(self.expected_device))


@dataclass(frozen=True)
class CapturePacket:
    """PCM with a time.perf_counter() timestamp (QPC seconds on Windows)."""
    pcm: bytes
    captured_at: float
    source_rate: int
    source_channels: int
    sample_rate: int = SAMPLE_RATE
    channels: int = 2


def _device_key(row):
    return (row.get('endpoint_id'), row.get('name'), int(row.get('maxInputChannels', 0)),
            int(row.get('defaultSampleRate', 0)), row.get('channel_mask'))


class _LoopbackBlocks:
    """Optional nonblocking assembly for a device owner that can wait through gaps.

    WASAPI may expose just the next packet. Consume small heads, retaining
    fewer than 480 raw frames and their oldest queue-age estimate. Neither a
    short read nor a PortAudio error is evidence of a healthy empty stream.
    """
    def __init__(self, timeout):
        self.timeout = timeout
        self.last_packet = None
        self.gap = False
        self.progress = False
        self.partial = b''
        self.partial_at = None

    def read(self, session, available, now):
        if type(available) is not int or available < 0:
            raise OSError(f'Invalid WASAPI read availability: {available!r}')
        if not session._stream.is_active():
            raise OSError('WASAPI loopback stream stopped')
        self.progress = available > 0
        self.gap = self.last_packet is not None and now - self.last_packet >= self.timeout
        if self.gap:
            # Reset before even the first post-gap interpolation. Keep the
            # original stream, endpoint and settings for the entire session.
            self.last_packet = None
            session._mixer = ChannelMixer()
            session._resample.reset()
            session._resample_timestamp = None
        if self.gap or (self.partial_at is not None and now - self.partial_at >= self.timeout):
            self.partial, self.partial_at = b'', None
        if not available:
            return None
        stride = session.source_channels * 2
        # Consume whole short packets even when completing a previous one.
        # Otherwise a PortAudio tail plus the next packet can make the next
        # queue-age estimate go backwards (e.g. 441, 441, then 402 + 441).
        count = min(available, CAPTURE_FRAMES)
        stamp = now - available / session.source_rate
        data = session._stream.read(count, exception_on_overflow=False)
        if len(data) != count * stride:
            raise RuntimeError('Capture returned an incomplete PCM block')
        oldest = stamp if self.partial_at is None else min(self.partial_at, stamp)
        data = self.partial + data
        size = CAPTURE_FRAMES * stride
        if len(data) < size:
            self.partial, self.partial_at = data, oldest
            return None
        self.partial = data[size:]
        self.partial_at = stamp if self.partial else None
        return data[:size], oldest


class CaptureSession:
    """A single-owner, nonblocking capture session; no automatic source changes.

    ``captured_at`` uses perf_counter throughout capture, engine and output.
    It is a queue-age estimate for device capture and the oldest contributing
    process packet's WASAPI first-frame QPC. It is not measured
    acoustic latency. A caller must expire motor commands while reads return
    None, and stop output immediately if a read raises.
    """

    def __init__(self, config=CaptureConfig()):
        if not isinstance(config, CaptureConfig):
            raise TypeError('config must be CaptureConfig')
        self.config = config
        self.status = 'not started'
        self.error = None
        self.closed = True
        self.device = None
        self.source_rate = None
        self.source_channels = None
        self._client = None
        self._stream = None
        self._identity = None
        self._next_identity_check = 0.0
        self._mixer = ChannelMixer()
        self._resample = None
        self._resample_timestamp = None
        self._loopback_blocks = None
        self._cleanup_failure_unreported = ''

    def open(self):
        if not self.closed or self._stream is not None or self._client is not None:
            raise RuntimeError('Capture session already open or cleanup incomplete')
        self.error = None
        self.status = 'starting'
        self._mixer = ChannelMixer()
        self._loopback_blocks = None
        try:
            self._resample = StreamingStereoResampler()
            self._resample_timestamp = None
            if self.config.mode == 'process':
                self._open_process()
            else:
                self._open_device()
        except Exception as exc:
            self.error = str(exc)
            self.status = 'error'
            if isinstance(exc, ProcessStartupCleanupError):
                # The constructor's first close already failed. Keep that
                # specific owner in the session handoff barrier as well as
                # the process registry, just like a failed device open.
                self._stream = exc.stream
                self._cleanup_failure_unreported = str(exc)
                raise
            try:
                self.close()
            except Exception as cleanup_error:
                # The enclosing engine will also call close in its finally.
                # Report this first failed attempt before permitting a retry.
                self._cleanup_failure_unreported = str(cleanup_error)
                exc.add_note('Capture cleanup incomplete: ' + str(cleanup_error))
            raise
        self.closed = False
        self.status = 'capturing'
        return self

    def _open_process(self):
        if not process_capture_supported():
            raise RuntimeError('Game process capture requires Windows and a successful helper initialization')
        self._identity = process_identity(self.config.process_pid)
        if self._identity is None:
            raise RuntimeError('Selected process identity unavailable')
        if self.config.expected_process is not None and self._identity != self.config.expected_process:
            raise RuntimeError('Selected process changed before capture startup')
        self.source_rate = SAMPLE_RATE
        self.source_channels = self.config.process_channels
        # GetBuffer first-frame QPC (100 ns converted to seconds) and
        # perf_counter share the same epoch. Stopwatch is diagnostic only.
        # Keep that epoch unchanged. Python 3.12 monotonic uses the coarser
        # GetTickCount64 clock, so a measured offset is not an exact conversion.
        self._stream = ProcessCaptureStream(self.config.process_pid, self.source_channels)
        self._check_process(force=True)

    def _open_device(self):
        self._client = pa.PyAudio()
        rows = _loopback_rows(self._client)
        if self.config.device_index is not None:
            matches = [row for row in rows if int(row['index']) == self.config.device_index]
        elif self.config.device_name is not None:
            matches = [row for row in rows if row['name'] == self.config.device_name]
        else:
            matches = [row for row in rows if row['is_default']]
        if len(matches) != 1:
            raise RuntimeError('Selected WASAPI loopback device is absent or ambiguous; refresh selection')
        self.device = matches[0]
        if self.config.expected_device is not None and _device_key(self.device) != _device_key(self.config.expected_device):
            raise RuntimeError('Selected capture endpoint or format changed; refresh selection')
        self.source_channels = int(self.device['maxInputChannels'])
        self.source_rate = int(self.device['defaultSampleRate'])
        if self.source_channels < 1 or self.source_rate <= 0:
            raise RuntimeError('Invalid capture format')
        # Preserve RuntimeGuard's input-side 7.1 protection without Studio HID.
        if self.source_channels == 8 and (not self.device.get('endpoint_id')
                or self.device.get('mix_channels') != 8 or self.device.get('channel_mask') != 0x63f):
            raise RuntimeError('7.1 layout unconfirmed/unsupported; select a verified 0x63f endpoint')
        self._stream = self._client.open(
            format=pa.paInt16, channels=self.source_channels, rate=self.source_rate,
            frames_per_buffer=CAPTURE_FRAMES, input=True,
            input_device_index=int(self.device['index']))

    def _check_process(self, force=False):
        now = time.monotonic()
        if force or now >= self._next_identity_check:
            if process_identity(self.config.process_pid) != self._identity:
                raise RuntimeError('Selected process exited or identity changed')
            self._next_identity_check = now + .5

    def enable_loopback_wait(self, timeout):
        """Opt in once after open. Ordinary device and process readers are unchanged."""
        if self.closed or self.config.mode != 'device' or self._loopback_blocks is not None:
            raise RuntimeError('Expected a newly opened loopback stream')
        self._loopback_blocks = _LoopbackBlocks(timeout)
        return self._loopback_blocks

    def read(self):
        """Return 48 kHz stereo int16 PCM, or None without blocking for silence."""
        if self.closed or self._stream is None:
            raise RuntimeError('Capture session is not open')
        if self.error is not None:
            raise RuntimeError('Capture session failed; stop and start again: ' + self.error)
        try:
            trace = getattr(self, 'trace', None)
            process = self.config.mode == 'process'
            if process:
                if trace:
                    trace.stage('capture', 'identity_check')
                self._check_process()
            if trace:
                trace.stage('capture', 'available_enter')
                available_enter = time.perf_counter()
            available = self._stream.get_read_available()
            observed_at = time.perf_counter()
            if trace:
                available_return = observed_at
                trace.stage('capture', 'available_return', frames=available, enter_qpc=available_enter)
                if process:
                    self._trace_discard(trace)
            if self._loopback_blocks is not None:
                raw = self._loopback_blocks.read(self, available, observed_at)
                if raw is None:
                    return None
                packet = self._preprocess(*raw)
                self._loopback_blocks.last_packet = packet.captured_at
                return packet
            if available < CAPTURE_FRAMES:
                return None
            if process:
                # Fragments of the same helper packet retain the same capture
                # time; reading another fragment must not renew its expiry.
                captured_at = self._stream.pending_time
            else:
                captured_at = observed_at - available / self.source_rate
            if trace:
                observed_stamp = finite_or_none(captured_at)
                trace.stage('capture', 'read_enter', available=available, captured_qpc=observed_stamp)
                read_enter = time.perf_counter()
            try:
                data = self._stream.read(CAPTURE_FRAMES, exception_on_overflow=False)
            except ProcessBufferExpired:
                if not process:
                    raise
                if trace:
                    self._trace_discard(trace)
                    trace.stage('capture', 'waiting_after_discard')
                return None
            if trace:
                read_return = time.perf_counter()
            timing = getattr(self._stream, 'last_read_timing', None) if process else None
            if isinstance(timing, dict):
                captured_at = timing['original_pcm_qpc']
            if trace:
                if process:
                    self._trace_discard(trace)
                self.read_timing = dict(available_frames=available, available_enter_qpc=available_enter,
                    available_return_qpc=available_return, available_ms=(available_return-available_enter)*1000,
                    read_enter_qpc=read_enter, read_return_qpc=read_return, read_ms=(read_return-read_enter)*1000,
                    original_pcm_qpc=observed_stamp)
                if isinstance(timing, dict):
                    self.read_timing.update(timing)
                trace.stage('capture', 'preprocess', **self.read_timing)
            if len(data) != CAPTURE_FRAMES * self.source_channels * 2:
                raise RuntimeError('Capture returned an incomplete PCM block')
            return self._preprocess(data, captured_at)
        except Exception as exc:
            self.error = str(exc)
            self.status = 'error'
            raise

    def _preprocess(self, data, captured_at):
        cfg = self.config
        data = self._mixer.process(data, self.source_channels, self.source_rate,
                                   cfg.rear, cfg.lfe, cfg.limiter, center=cfg.center)
        if self.source_channels != 2:
            source = np.frombuffer(data, '<i2').reshape(-1, self.source_channels)
            stereo = source[:, :2] if self.source_channels > 1 else np.repeat(source, 2, axis=1)
            data = stereo.tobytes()
        data = self._resample(data, self.source_rate, SAMPLE_RATE)
        original_captured_at = captured_at
        if self._resample.used_previous_frame and self._resample_timestamp is not None:
            # The first interpolation may still depend on the previous
            # packet. Preserve its original QPC; never renew its expiry.
            captured_at = min(captured_at, self._resample_timestamp)
        self._resample_timestamp = original_captured_at
        return CapturePacket(data, captured_at, self.source_rate, self.source_channels)

    def _trace_discard(self, trace):
        discards = getattr(self._stream, 'discards', None)
        if isinstance(discards, list):
            for item in discards:
                trace.record('process_discard', **item)

    def close(self):
        """Close owned input resources; retain failed owners for an explicit retry."""
        self.closed = True
        if self._cleanup_failure_unreported:
            failure, self._cleanup_failure_unreported = self._cleanup_failure_unreported, ''
            raise RuntimeError('Capture startup cleanup incomplete: ' + failure)
        try:
            if self._stream is not None:
                self._stream.close()
                self._stream = None
            if self._client is not None:
                self._client.terminate()
                self._client = None
        except Exception as exc:
            self.error = 'Capture cleanup incomplete: ' + str(exc)
            self.status = 'error'
            raise
        self.status = 'error' if self.error else 'stopped'

    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc, traceback):
        try:
            self.close()
        except Exception as cleanup_error:
            if exc is None:
                raise
            exc.add_note('Capture cleanup incomplete: ' + str(cleanup_error))
        return False
