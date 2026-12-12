"""Switch 1 Pro-compatible Bluetooth HID body rumble, using existing hidapi.

Only protocol facts are used from the sources in docs/switch-bluetooth-research.md.
The stereo frequency-band mapping and gain ceiling are experimental host policy.
HAC-013 descriptor evidence: HIDMaestro contributors (MIT), revision
e98891bcdd167a1799bf96e484b389552a801cc8; licenses/switch-haptics-references.txt.
"""
from dataclasses import dataclass
import hashlib
import threading
import time

import numpy as np
import rumble_diagnostics
from xinput_pipeline import (MOTOR_CURVE_DEFAULT, WAVEFORM_CURVE_DEFAULT,
                             MotorAdapter, MotorSettings, validate_curve)


NINTENDO_VID = 0x057E
PRO_PID = 0x2009
FRAME_SAMPLES = 1920
NEUTRAL = bytes.fromhex('00 01 40 40') * 2
_BT_REPORT_BYTES = 49
_MIN_WRITE_INTERVAL = .030
_DEFAULT_CURVE = object()  # The default depends on the selected motor mode.
# Frames do not overlap. Weight time samples equally so transients at either
# end contribute their full energy. Parseval weights count both frequency
# signs, except for the unpaired DC and Nyquist bins.
_POWER_WEIGHTS = np.full(FRAME_SAMPLES // 2 + 1, 2.)
_POWER_WEIGHTS[[0, -1]] = 1.
_POWER_WEIGHTS /= FRAME_SAMPLES ** 2
_CROSSOVER_BIN = int(np.searchsorted(np.fft.rfftfreq(FRAME_SAMPLES, 1 / 48000), 225.))

# Reconstruct amplitude levels from the geometric spacing of the published
# amplitude measurements. Round to their six recorded decimal places. Index 1
# is a separate smallest nonzero step. Floor quantization preserves the cap.
_LEVELS = (0., .007843,
           *(round(.112491 * 2 ** ((i - 15) / 4), 6) for i in range(2, 16)),
           *(round(.224982 * 2 ** ((i - 31) / 16), 6) for i in range(16, 32)),
           *(round(1.002867 * 2 ** ((i - 100) / 32), 6) for i in range(32, 101)))


def _validate_frame(waveform):
    if (not isinstance(waveform, np.ndarray) or waveform.dtype != np.float32
            or waveform.shape != (FRAME_SAMPLES, 2) or not np.isfinite(waveform).all()):
        raise ValueError('Switch output needs 1920 finite stereo float32 samples at 48 kHz')


def encode_waveform(waveform, curve=WAVEFORM_CURVE_DEFAULT):
    """Encode a 40-ms block of signed Studio waveform as two actuator requests."""
    _validate_frame(waveform)
    curve = validate_curve(curve)
    spectrum = np.fft.rfft(waveform.astype(np.float64), axis=0)
    power = np.abs(spectrum) ** 2 * _POWER_WEIGHTS[:, None]
    bands = np.sqrt([power[:_CROSSOVER_BIN].sum(axis=0), power[_CROSSOVER_BIN:].sum(axis=0)])
    # Limit the sum of simultaneous band amplitudes for each side, preserving
    # their balance. This is a conservative starting level for unmeasured pads.
    bands *= .5 / np.maximum(1., bands.sum(axis=0))
    if curve != 1.:
        # The louder grip sets one gain for both grips and both carriers.
        # Normalize its sum by the 0.5 ceiling before applying the exponent.
        envelope = 2. * float(bands.sum(axis=0).max())
        if 0. < envelope < 1.:
            bands *= envelope ** (curve - 1.)
    return _pack_amplitudes(bands)


def _pack_amplitudes(bands):
    low, high = np.searchsorted(_LEVELS, bands, side='right') - 1
    result = bytearray()
    for lo, hi in zip(low.tolist(), high.tolist()):
        # Fixed 320-Hz high / 160-Hz low carriers. Each band's amplitude
        # index occupies different bits of the same actuator's four bytes.
        result.extend((0, 1 | (hi << 1), 0x40 | ((lo & 1) << 7), 0x40 + (lo >> 1)))
    return bytes(result)


class RotaryEncoder:
    """One audio-derived intensity for both grips of a Pro-compatible ERM pad."""
    def __init__(self, curve=MOTOR_CURVE_DEFAULT):
        self.curve = validate_curve(curve)
        # First construction loads scipy.signal. Do it on the output worker
        # before capture opens and the first 150 ms audio deadline starts.
        self.motor = self._new_motor()

    def _new_motor(self):
        return MotorAdapter(MotorSettings(low_gain=1., high_gain=1., curve=self.curve))

    def set_curve(self, value):
        # Preserve smoothing on live changes and the selected curve on reset.
        curve = validate_curve(value)
        if self.motor is not None:
            self.motor.set_curve(curve)
        self.curve = curve

    def reset(self):
        self.motor = None

    def encode(self, waveform):
        _validate_frame(waveform)
        if not np.any(waveform):
            self.reset()
            return NEUTRAL
        if self.motor is None:
            self.motor = self._new_motor()
        # A Switch report lasts 40 ms. Sample the existing strength estimator
        # every 10 ms so an early transient can contribute to this report.
        parts = waveform.reshape(4, 480, 2)
        strength = max(self.motor.process(part)[0] for part in parts)
        # A faint background keeps this encoder alive between impacts. Bound
        # the carried motor envelope by the loudest current 10-ms stereo RMS
        # so each 40-ms report follows this block's audio, including short hits.
        local_rms = np.sqrt(np.mean(np.square(parts, dtype=np.float64), axis=(1, 2))).max()
        settings = self.motor.settings
        strength = min(strength, settings.master * min(1., local_rms) ** settings.curve)
        # A clone can use either carrier. Share the 0.5 per-grip budget evenly.
        return _pack_amplitudes(np.full((2, 2), .25 * strength))


@dataclass(frozen=True)
class SwitchTarget:
    path: bytes
    serial: str
    name: str
    vid: int = NINTENDO_VID
    pid: int = PRO_PID

    def __post_init__(self):
        if (not isinstance(self.path, bytes) or not self.path or len(self.path) > 8192
                or b'\x00' in self.path or not isinstance(self.serial, str)
                or len(self.serial) > 256 or not isinstance(self.name, str)
                or not self.name.strip() or len(self.name) > 256
                or any(type(n) is not int or not 0 < n <= 65535 for n in (self.vid, self.pid))):
            raise ValueError('Invalid Switch Bluetooth HID target')

    @property
    def label(self):
        suffix = hashlib.sha256(self.path).hexdigest()[:8]
        return f'{self.name} · {self.serial + " · " if self.serial else ""}{suffix}'

    def to_document(self):
        document = dict(path=self.path.hex(), serial=self.serial, name=self.name)
        if (self.vid, self.pid) != (NINTENDO_VID, PRO_PID):
            document.update(vid=self.vid, pid=self.pid)
        return document

    @classmethod
    def from_document(cls, document):
        if (not isinstance(document, dict) or set(document) not in (
                {'path', 'serial', 'name'}, {'path', 'serial', 'name', 'vid', 'pid'})
                or not isinstance(document['path'], str) or len(document['path']) > 16384):
            raise ValueError('Invalid saved Switch Bluetooth HID target')
        path = bytes.fromhex(document['path'])
        if path.hex() != document['path'].lower():
            raise ValueError('Invalid saved Switch Bluetooth HID path')
        return cls(path, document['serial'], document['name'],
                   document.get('vid', NINTENDO_VID), document.get('pid', PRO_PID))


def validate_target(document):
    return SwitchTarget.from_document(document).to_document()


def _bluetooth_gamepads(hid_module, vid=0, pid=0):
    for item in hid_module.enumerate(vid, pid):
        if (item.get('bus_type'), item.get('usage_page'), item.get('usage')) != (2, 1, 5):
            continue
        try:
            yield SwitchTarget(item.get('path'), item.get('serial_number') or '',
                               item.get('product_string') or 'Switch Pro Controller',
                               item.get('vendor_id'), item.get('product_id'))
        except ValueError:
            continue


def _pro_descriptor(descriptor):
    """Match HAC-013 Bluetooth report fields, including its unique vendor usages.

    Windows HIDAPI reconstructs the descriptor from HidP metadata. Equivalent
    short items may vary in order/width. Match fields instead of a byte hash.
    See the hardware SDP capture and HidP evidence linked in the research note.
    """
    data = bytes(descriptor)
    if not 1 <= len(data) <= 4096:
        return False
    # Input/Output main items indexed by (direction tag, report ID).
    expected = {(8, 0x3f): 88, (8, 0x21): 384, (8, 0x30): 384,
                **{(8, n): 2888 for n in (0x31, 0x32, 0x33)},
                **{(9, n): 384 for n in (0x01, 0x10, 0x11, 0x12)}}
    totals = dict.fromkeys(expected, 0)
    state = dict(page=0, size=0, count=0, report=0)
    global_stack = []
    usages = set()
    pad_fields = set()
    offset = depth = roots = 0
    while offset < len(data):
        prefix = data[offset]
        width = (0, 1, 2, 4)[prefix & 3]
        end = offset + 1 + width
        if prefix == 0xfe or end > len(data):
            return False
        value = int.from_bytes(data[offset + 1:end], 'little')
        kind, tag = (prefix >> 2) & 3, prefix >> 4
        offset = end
        if kind == 1:
            if tag in (0, 7, 8, 9):
                state[{0: 'page', 7: 'size', 8: 'report', 9: 'count'}[tag]] = value
            elif tag == 10:
                global_stack.append(state.copy())
            elif tag == 11:
                if not global_stack:
                    return False
                state = global_stack.pop()
        elif kind == 2 and tag in (0, 1, 2):
            # Keep single usages and range endpoints. Extended usage items
            # include the usage page in their high word.
            usages.add(value if width == 4 else (state['page'] << 16) | value)
        elif kind == 0:
            if tag == 10:
                if depth == 0:
                    if value != 1 or usages != {0x10005}:
                        return False
                    roots += 1
                depth += 1
            elif tag == 12:
                depth -= 1
                if depth < 0:
                    return False
            elif tag in (8, 9, 11):
                key = (tag, state['report'])
                if not depth or key not in expected:
                    return False
                totals[key] += state['size'] * state['count']
                if key == (8, 0x3f):
                    if not value & 1:
                        pad_fields.update(usages)
                elif value != 2 or state['size'] != 8 or usages != {(0xff01 << 16) | state['report']}:
                    return False
            usages.clear()
    pad_controls = {0x90001, 0x90010, 0x10039, 0x10030, 0x10031, 0x10033, 0x10034}
    return roots == 1 and depth == 0 and not global_stack and totals == expected and pad_controls <= pad_fields


_discovery_lock = threading.Lock()
_discovery_handle = None


def _close_discovery_handle():
    global _discovery_handle
    if _discovery_handle is not None:
        if _discovery_handle.close() is False:
            raise OSError('Switch discovery handle close unconfirmed')
        _discovery_handle = None


def release_switch_discovery():
    """Retry a failed descriptor-handle release even after its path disappeared."""
    with _discovery_lock:
        _close_discovery_handle()
    return True


def _discover_locked(hid_module):
    global _discovery_handle
    _close_discovery_handle()
    targets = []
    for target in _bluetooth_gamepads(hid_module):
        if (target.vid, target.pid) != (NINTENDO_VID, PRO_PID):
            _discovery_handle = hid_module.device()
            try:
                _discovery_handle.open_path(target.path)
                if not _pro_descriptor(_discovery_handle.get_report_descriptor()):
                    continue
            except (OSError, ValueError):
                continue
            finally:
                _close_discovery_handle()
        if target not in targets:
            targets.append(target)
    return tuple(targets)


def list_targets(hid_module=None):
    """Metadata-only discovery; no input, output, or feature reports are sent."""
    if hid_module is None:
        import hid as hid_module
    with _discovery_lock:
        return _discover_locked(hid_module)


class SwitchTransport:
    """One selected HID handle per session. A successful write confirms host I/O."""
    frame_samples = FRAME_SAMPLES

    # Python 3.12's Windows monotonic clock uses 15.625-ms GetTickCount64.
    # QPC is required so a coarse tick cannot shorten the 30-ms wire guard.
    def __init__(self, target, *, motor_mode='linear', curve=_DEFAULT_CURVE,
                 hid_module=None, clock=None, sleep=time.sleep):
        self.target = target if isinstance(target, SwitchTarget) else SwitchTarget.from_document(target)
        if motor_mode not in ('linear', 'rotary'):
            raise ValueError('Unknown Switch motor mode')
        if curve is _DEFAULT_CURVE:
            curve = MOTOR_CURVE_DEFAULT if motor_mode == 'rotary' else WAVEFORM_CURVE_DEFAULT
        self.rotary = RotaryEncoder(curve) if motor_mode == 'rotary' else None
        if self.rotary is None:
            self._linear_curve = validate_curve(curve)
        self.prefer_current_frame = self.rotary is not None
        self._hid = hid_module
        self._clock = time.perf_counter if clock is None else clock
        self._sleep = sleep
        self._lock = threading.RLock()
        self._device = None
        self._used = False
        self._ready = False
        self.battery_source = None
        self._neutral_owed = False
        self.neutral_write = 'not_requested'
        self._cancelled = None
        self._sequence = 0
        self._last_write = float('-inf')

    def _check_cancelled(self):
        if self._cancelled is not None and self._cancelled():
            raise InterruptedError('Switch Bluetooth output cancelled or audio expired')

    def _wait_for_write_slot(self):
        remaining = _MIN_WRITE_INTERVAL - (self._clock() - self._last_write)
        if remaining > 0:
            self._sleep(remaining)

    def _send(self, report_id, payload, *, cancellable):
        self._wait_for_write_slot()
        if cancellable:
            self._check_cancelled()
        report = (bytes((report_id, self._sequence)) + payload).ljust(_BT_REPORT_BYTES, b'\x00')
        self._sequence = (self._sequence + 1) % 16
        self._last_write = self._clock()
        written = self._device.write(report)
        if type(written) is not int or written < len(report):
            raise OSError('Incomplete Switch Bluetooth HID output report')
        if rumble_diagnostics.active is not None:
            route = 'switch_rotary' if self.rotary is not None else 'switch_haptics'
            rumble_diagnostics.record_sent(route, self.target.to_document(), report[:10])

    def _command(self, command, data=b'', *, after_tick=None):
        # A new handle can already have queued input, especially when a game
        # is reading the same controller. Reject queued acknowledgments from
        # before our request. A continuously flooded input must time out.
        self._wait_for_write_slot()
        for _ in range(128):
            self._check_cancelled()
            # The pinned Python binding treats timeout=0 as blocking hid_read.
            if not self._device.read(64, 1):
                break
        else:
            raise OSError('Switch Bluetooth input queue did not settle')
        self._send(0x01, NEUTRAL + bytes((command,)) + data, cancellable=True)
        deadline = self._clock() + .5
        ambiguous_reply = False
        while self._clock() < deadline:
            self._check_cancelled()
            reply = self._device.read(64, 20)
            # A read begun in time can return after the command expired.
            if self._clock() >= deadline:
                break
            if len(reply) < 15 or reply[0] != 0x21 or reply[14] != command:
                continue
            expected_ack = 0x82 if command == 0x02 else 0x80
            if reply[13] != expected_ack:
                raise OSError(f'Switch Bluetooth rejected command 0x{command:02x}')
            if after_tick is not None and not 0 < ((reply[1] - after_tick) & 0xff) < 128:
                ambiguous_reply = True
                continue
            return reply
        if ambiguous_reply:
            raise TimeoutError('이전 응답과 새 진동 활성화 응답을 구분할 수 없습니다. '
                               '패드의 Bluetooth 연결을 다시 맺고 장치를 다시 선택하세요.')
        raise TimeoutError(f'Switch Bluetooth command 0x{command:02x} timed out')

    def open(self, cancelled=None):
        with self._lock:
            if self._used:
                raise RuntimeError('Switch Bluetooth session already used')
            self._used = True
            self._cancelled = cancelled
            self._check_cancelled()
            release_switch_discovery()
            if self._hid is None:
                import hid
                self._hid = hid
            matches = {t for t in _bluetooth_gamepads(self._hid, self.target.vid, self.target.pid)
                       if t.path == self.target.path}
            if matches != {self.target}:
                raise OSError('Selected Switch Bluetooth gamepad unavailable or changed. Refresh and select it again.')
            self._device = self._hid.device()
            try:
                self._device.open_path(self.target.path)
                # The previous owner may have just sent neutral and released
                # this same pad. Space the first request across that handoff.
                self._last_write = self._clock()
                if ((self.target.vid, self.target.pid) != (NINTENDO_VID, PRO_PID)
                        and not _pro_descriptor(self._device.get_report_descriptor())):
                    raise OSError('Selected gamepad no longer has the Switch Pro Bluetooth HID descriptor')
                if self.target.serial and self._device.get_serial_number_string() != self.target.serial:
                    raise OSError('Selected Switch Bluetooth controller serial number changed')
                info = self._command(0x02)
                if len(info) < 27 or info[17] != 3:
                    raise OSError('Selected device did not identify as a Switch Pro Controller')
                # 0x21 echoes the subcommand but not the host packet number.
                # A single late 0x48 can even look newer across a timer wrap.
                # Ask twice with neutral rumble and require successive device
                # ticks, so replaying that same late ACK cannot arm a handle.
                first = self._command(0x48, b'\x01', after_tick=info[1])
                last = self._command(0x48, b'\x01', after_tick=first[1])
                self._check_cancelled()
                # One observation from the existing final activation ACK only.
                self.battery_source = last[2]
                self._ready = True
            except Exception as opening_error:
                try:
                    self.close()
                except Exception as cleanup_error:
                    # Keep the failed handshake as the session's first error.
                    # The owner still holds this handle for cleanup retries.
                    raise opening_error from cleanup_error
                raise

    def reset_encoder(self):
        if self.rotary is not None:
            self.rotary.reset()

    @property
    def curve(self):
        return self.rotary.curve if self.rotary is not None else self._linear_curve

    def set_curve(self, value):
        """Called by the transport writer between complete reports."""
        if self.rotary is not None:
            self.rotary.set_curve(value)
        else:
            self._linear_curve = validate_curve(value)

    def write_waveform(self, waveform):
        payload = (self.rotary.encode(waveform) if self.rotary is not None
                   else encode_waveform(waveform, self._linear_curve))
        with self._lock:
            if not self._ready:
                raise RuntimeError('Switch Bluetooth output is not active')
            # A failed write may have reached the pad. Keep that handle and
            # its neutral obligation until a subsequent zero write succeeds.
            if payload != NEUTRAL:
                self._neutral_owed = True
            try:
                self._send(0x10, payload, cancellable=True)
            except Exception:
                self._ready = False
                raise
            self._neutral_owed = payload != NEUTRAL

    def neutral(self):
        with self._lock:
            self._ready = False
            if self._neutral_owed:
                self.neutral_write = 'unconfirmed'
                self._send(0x10, NEUTRAL, cancellable=False)
                self._neutral_owed = False
                self.neutral_write = 'host_write_returned'

    def close(self):
        with self._lock:
            self._used = True
            self.neutral()
            if self._device is not None:
                if self._device.close() is False:
                    raise OSError('Switch Bluetooth handle close unconfirmed')
                self._device = None


def make_transport(target, motor_mode='linear', *, curve=_DEFAULT_CURVE):
    return SwitchTransport(target, motor_mode=motor_mode, curve=curve)
