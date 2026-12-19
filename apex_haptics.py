# Protocol and resampling references: Copyright (c) 2026 Mikalai Kaliaha.
# MIT License, see licenses/openflydigi-MIT.txt.
# Pad5Light adaptations (2026-12-03): Windows HIDAPI binding, grip-only
# ownership with acknowledged disable, and vectorized stereo decimation.
# Pad5Light 2026-12-12: shared stereo peak curve before grip boost.
# Pad5Light 2026-12-20: edition identity, grip headroom, idle gating and identity retry.
# Pad5Light 2026-12-20: sub-step idle detection and paced identity confirmations.
# Pad5Light 2026-12-20: configurable native rumble reports on the selected Pro.
# Pad5Light 2026-12-20: permit reporting on verified Pro editions as well.
# Pad5Light 2026-12-20: shared k6 battery field and bounded playback recheck.
# Pad5Light 2026-12-20: check queued control conflicts through final release.
# Pad5Light 2026-12-20: center the first audio step at the wire neutral.
"""APEX 6 Pro dedicated-receiver grip output. One handle per session.

GPA6 wire-format reference: Mikalai Kaliaha, openflydigi, commit
5e2ace80c1131255dac237854b6f60eee7196000. See SOURCES.md
for individual file licenses, hardware evidence and restoration limits.
"""
import math
import re
import threading
import time
from collections import Counter, deque

import numpy as np
import rumble_diagnostics
from xinput_pipeline import WAVEFORM_CURVE_DEFAULT, validate_curve


VID = 0x37D7
PID = 0x2502
USAGE_PAGE = 0xFFA0
NAME = "Flydigi APEX 6 Pro"
_STANDARD = 0x96
_MODEL_NAMES = {
    _STANDARD: NAME,
    0x98: NAME + " PBZ",
    0x99: NAME + " ZZZ",
    0x9D: NAME + " EVA Rei",
}
PACKET_SECONDS = 0.008
FRAMES_PER_PACKET = 384
DEFAULT_GRIP_BOOST = 150
MAX_GRIP_BOOST = 300


def validate_grip_boost(value):
    if type(value) is not int or not 100 <= value <= MAX_GRIP_BOOST:
        raise ValueError(f'APEX 그립 보정은 100~{MAX_GRIP_BOOST}%의 정수로 입력하세요.')
    return value

_MAGIC = b"\x5a\xa5"
_GRIPS = 0x98  # Interpolated playback, both grips enabled, trigger lane disabled.
_ENABLE = b"\x01\x12\x02\x40\x00"
_DISABLE = b"\x01\x12\x00"
_IDENTITY_LENGTH = {1: 25, 4: 16}
_CONTROL_LENGTH = {**_IDENTITY_LENGTH, 0x53: 1}
# Two possible late replies already require three matching exchanges. Beyond
# that, propagate a new timeout instead of piling on a retransmission. Verified
# shutdown and a later open remain available on a responsive receiver.
_PLAYBACK_RETRY_LIMIT = 2
_IDENTITY_INTERVAL = .250
# Only a playback query that still has a full retry available may stop
# waiting early. Keep longer waits for setup, cleanup and the retry itself.
_PROBE_TIMEOUT = .150
_REPLY_TIMEOUT = .550
# Leave room for two confirmations in the existing identity interval. Start
# after the 105 ms duplicate guard, never by shortening that guard.
_CONFIRM_AFTER = .108


def _frame(command, payload=b""):
    packet = bytearray(32)
    packet[:4] = _MAGIC + bytes((command, len(payload) + 2))
    packet[4:4 + len(payload)] = payload
    packet[31] = sum(packet[2:31]) & 255
    return bytes(packet)


def _pack_grips(samples):
    # Native quantizer rounds (clamped float32 + 1) * 127.5 half-up.
    # Saturate FIR overshoot before narrowing. Subnormal FIR tails that
    # underflow during this cast already round to the neutral byte.
    with np.errstate(under='ignore'):
        clamped = np.clip(samples, -1, 1).astype(np.float32)
    scaled = (clamped + np.float32(1)) * np.float32(127.5)
    lanes = np.full((8, 3), 128, np.uint8)
    lanes[:, 1:] = np.floor(scaled.astype(np.float64) + .5).astype(np.uint8)
    return _frame(0x57, bytes((_GRIPS,)) + lanes.tobytes())


_NEUTRAL = _pack_grips(np.zeros((8, 2), np.float32))


def _center_audio(payload, samples):
    """Correct only the first audio step around the transmitted rest code.

    The native 127.5 midpoint puts zero on a decision boundary. A negative
    FIR tail can thus send 127, while a positive half-step can still send
    128. Always use the final signed samples, including any active motors.
    A byte-only caller cannot distinguish these cases.
    """
    if samples is None:
        return payload
    step = 1. / 127.5
    near = np.abs(samples) < step
    if not near.any():
        return payload
    frame = bytearray(payload)
    lanes = np.frombuffer(frame, np.uint8, count=24, offset=5).reshape(8, 3)[:, 1:]
    values = samples[near]
    lanes[near] = np.where(np.abs(values) < .5 * step, 128, np.where(values < 0., 127, 129))
    frame[31] = sum(frame[2:31]) & 255
    return bytes(frame)


# The 1 kHz idle frame keeps interpolation, selects Mute and enables no
# motor lanes. Only synthesize it here, never accept it as caller input.
# See the ApexSenseBridge hardware notes in SOURCES.md.
_IDLE = _frame(0x57, b"\x83" + b"\x80" * 24)
_IDLE_AFTER_REPORTS = 8
_tap_positions = np.arange(769) - 384
_kernel = np.blackman(769) * np.sinc(_tap_positions * (700 / 48000))
_FIR = _kernel / _kernel.sum()


class ApexGripEncoder:
    """Streaming 48 kHz stereo float32 -> eight 1 kHz samples per 32-byte frame.

    350 Hz Blackman-windowed low-pass, unity DC gain, 8 ms group delay. The
    worker paces complete packets. It discards the partial tail at stop/reset.
    """
    def __init__(self, boost_percent=100, *, curve=WAVEFORM_CURVE_DEFAULT):
        self.curve = validate_curve(curve)
        # Preserve the 100..200% transfer exactly. Above 200%, use spare
        # range on each grip instead of steepening the soft knee.
        base = min(validate_grip_boost(boost_percent), 200)
        self.gain = (base / 100) * (1 + max(0, base - 150) / 50)
        self.extra = max(0, boost_percent - 200) / 100
        self.reset()

    def set_curve(self, value):
        """Change the next report's response without clearing the FIR history."""
        self.curve = validate_curve(value)

    def reset(self):
        self._history = np.zeros((len(_FIR) - 1, 2), np.float32)
        self._pending = np.empty((0, 2), np.float32)
        self.last_report_substep = False
        self.last_samples = None

    def encode(self, waveform):
        if (not isinstance(waveform, np.ndarray) or waveform.dtype != np.float32
                or waveform.ndim != 2 or waveform.shape[1] != 2
                or not np.isfinite(waveform).all()):
            raise ValueError("Expected finite 48 kHz float32 stereo waveform")
        block = np.concatenate((self._pending, waveform))
        used = len(block) // FRAMES_PER_PACKET * FRAMES_PER_PACKET
        self._pending = block[used:].copy()
        if not used:
            self.last_report_substep = False
            self.last_samples = None
            return []
        joined = np.concatenate((self._history, block[:used]))
        windows = np.lib.stride_tricks.sliding_window_view(joined, len(_FIR), axis=0)
        samples = np.einsum("nct,t->nc", windows[47::48], _FIR).reshape(-1, 8, 2)
        self._history = joined[1 - len(_FIR):].copy()
        if self.curve != 1.:
            # Use the same gain for all signed samples in each 8 ms report,
            # independent of how many reports this call happens to contain.
            for group in samples:
                peak = float(np.abs(group).max())
                if 0. < peak < 1.:
                    group *= peak ** (self.curve - 1.)
        original = samples
        if self.gain != 1:
            # Unity at full scale, requested small-signal gain near silence.
            samples = self.gain * samples / (1 + (self.gain - 1) * np.abs(samples))
        if self.extra:
            # Add a scaled copy of the pre-knee waveform on each grip, not
            # another copy of the compressed waveform. At the peak x,
            # p = 4*x/(1+3*x), so (4-3*p)*x == p. This preserves the old
            # peak boost and bounds the addition by the remaining headroom.
            peak = np.minimum(1., np.max(np.abs(samples), axis=1, keepdims=True))
            step = 1 / 127.5
            drive = np.maximum(0., peak - step)
            extra = self.extra * drive * (1 - peak) * (2 - peak)
            # The soft knee already boosts small samples more than peaks.
            # Weight only the added signal by the local post-knee magnitude.
            # Preserve the top code on both sides of zero: the midpoint is
            # 127.5 but transmitted excursions are measured relative to 128.
            weight = np.minimum(1., (np.abs(samples) + step) / np.maximum(peak, step))
            samples += original * ((4 - 3 * peak) * extra) * weight
        # Zero is on the 127/128 decision boundary. Even infinitesimal
        # negative tails can yield 127. Preserve the native bytes, but let
        # the single-report writer distinguish these from real one-step hits.
        self.last_report_substep = bool(np.max(np.abs(samples[-1])) < .5 / 127.5)
        # The mixed transport consumes this report before narrowing to bytes.
        self.last_samples = samples[-1] if len(samples) == 1 else None
        return [_pack_grips(group) for group in samples]


def validate_target(selection):
    if not isinstance(selection, dict):
        raise ValueError("Select a Flydigi APEX 6 Pro receiver")
    path = selection.get("path")
    uuid = selection.get("uuid")
    if (not isinstance(path, str) or not path.strip() or "\0" in path or len(path) > 32767
            or not isinstance(uuid, str) or not re.fullmatch("[0-9a-fA-F]{32}", uuid)
            or uuid.lower() in ("0" * 32, "f" * 32)):
        raise ValueError("Invalid APEX 6 Pro receiver path or controller UUID")
    # Older presets have no model field and are valid for the standard Pro
    # only. Preserve their exact shape for preset comparison and fingerprints.
    model = selection.get("model", _STANDARD)
    if type(model) is not int or model not in _MODEL_NAMES:
        raise ValueError("Unsupported APEX 6 Pro model")
    name = _MODEL_NAMES[model]
    label = selection.get("name", name)
    if label != name and ("model" in selection or label in _MODEL_NAMES.values()):
        raise ValueError("APEX 6 Pro model and name disagree")
    target = {"path": path, "uuid": uuid.lower(), "name": name}
    if model != _STANDARD:
        target["model"] = model
    return target


def _hid(hid_module):
    if hid_module is None:
        import hid
        return hid
    return hid_module


def _candidates(hid, diagnostics=None):
    paths = []
    rows = hid.enumerate(VID, PID)
    if diagnostics is not None:
        diagnostics["enumerated"] = len(rows)
        # Store only numeric public capabilities, never paths, serials or UUIDs.
        diagnostics["interfaces"] = [
            {key: row.get(key) if type(row.get(key)) is int else None
             for key in ("bus_type", "usage_page", "usage")} for row in rows[:32]]
        if not rows:
            # Inventory other Flydigi product IDs for diagnosis. Never open them.
            diagnostics["other_flydigi_pids"] = sorted({row["product_id"] for row in hid.enumerate(VID, 0)
                if row.get("vendor_id") == VID and type(row.get("product_id")) is int})
    for row in rows:
        if (row.get("vendor_id"), row.get("product_id")) != (VID, PID):
            continue
        # Missing metadata is resolved on the opened handle by its descriptor
        # and live receiver-mode INFO. An explicit conflicting value is final.
        if (row.get("bus_type") not in (None, 0, 1)
                or row.get("usage_page") not in (None, 0, USAGE_PAGE)
                or row.get("usage") not in (None, 0, 1)):
            continue
        path = row.get("path")
        if isinstance(path, bytes) and path and b"\0" not in path:
            paths.append(path)
    return paths


def _verify_descriptor(descriptor):
    """Accept the measured unnumbered 32-byte IN/OUT vendor collection.

    Compare usage and report bit counts, allowing Windows HIDAPI to reconstruct
    an equivalent descriptor with different short items or field groupings.
    """
    data = bytes(descriptor)
    state = {"page": 0, "size": 0, "count": 0}
    usage = None
    stack, collections = [], []
    bits = {8: 0, 9: 0}
    offset = 0
    while offset < len(data):
        key = data[offset]
        width = (0, 1, 2, 4)[key & 3]
        end = offset + 1 + width
        if key == 0xFE or end > len(data):
            raise ValueError("Unsupported APEX HID descriptor item")
        value = int.from_bytes(data[offset + 1:end], "little")
        kind, tag = (key >> 2) & 3, key >> 4
        if kind == 1:
            if tag in (0, 7, 9):
                state[{0: "page", 7: "size", 9: "count"}[tag]] = value
            elif tag == 8:
                raise ValueError("Numbered APEX receiver reports are unsupported")
            elif tag == 10:
                stack.append(state.copy())
            elif tag == 11:
                if not stack:
                    raise ValueError("Invalid APEX HID global items")
                state = stack.pop()
        elif kind == 2 and tag == 0:
            usage = value if width == 4 else (state["page"] << 16) | value
        elif kind == 0:
            if tag == 10:
                collections.append(collections[-1] if collections else
                                   value == 1 and usage == ((USAGE_PAGE << 16) | 1))
            elif tag == 12:
                if not collections:
                    raise ValueError("Invalid APEX HID collection")
                collections.pop()
            elif tag in bits:
                if not collections or not collections[-1]:
                    raise ValueError("Unexpected APEX HID collection")
                bits[tag] += state["size"] * state["count"]
            usage = None
        offset = end
    if collections or stack or bits != {8: 256, 9: 256}:
        raise ValueError("APEX receiver requires 32-byte unnumbered input/output")


class _ReceiverRefusal(OSError):
    """A valid negative reply accounts for one request but cannot authorize it."""


def _reply(report, command, length):
    data = bytes(report)
    if len(data) == 33 and data[0] == 0:
        data = data[1:]
    if data[:3] != _MAGIC + bytes((command,)):
        return None
    if len(data) != 32 or data[3:5] not in (b"\x01\x00", b"\x00\x00"):
        raise OSError("Malformed APEX receiver response")
    failed = data[3] == 0
    end = 5 + (1 if failed else length)
    for pos in (31, end):
        if (not any(data[end:pos]) and not any(data[pos + 1:])
                and data[pos] == sum(data[2:pos]) & 255):
            if failed:
                raise _ReceiverRefusal(f"APEX receiver refused 0x{command:02x} ({data[5]})")
            return data[5:end]
    raise OSError("Invalid APEX receiver response checksum or padding")


class _PathState:
    def __init__(self):
        self.owner = threading.Lock()
        self.last = {}
        self.unanswered = Counter()
        self.rumble_pending = Counter()

    @property
    def identity_debt(self):
        # Mode ACKs are independent of INFO/UUID and the playback retry limit.
        return max(self.unanswered[cmd] for cmd in _IDENTITY_LENGTH)


_states = {}
_states_lock = threading.Lock()


def _check_cancel(cancelled):
    if cancelled():
        raise RuntimeError("APEX grip output cancelled or expired")


class _Receiver:
    """Exact-path HID handle. Lock and duplicate-read pacing survive reopening."""
    def __init__(self, hid, path):
        self.hid, self.path = hid, path
        self.device = None
        self._drain_timeout_ms = 1
        self.slow_drain = False
        with _states_lock:
            if path not in _states:
                _states[path] = _PathState()
            self.state = _states[path]
        self.claimed = False
        self.stage = "open"
        self.commands = deque(maxlen=12)
        self.command_count = 0
        self.pending_command = None
        self.reply_timeout = False
        self.identity_rounds_required = self.identity_rounds_completed = 0
        self.capabilities = {}
        self._observed_identity = None
        self._identity_conflict = False
        self.playing = False
        self.rumble = None

    def open(self):
        if not self.state.owner.acquire(blocking=False):
            raise OSError("APEX receiver is busy")
        self.claimed = True
        self.device = self.hid.device()
        self.device.open_path(self.path)
        self.stage = "descriptor"
        _verify_descriptor(self.device.get_report_descriptor())
        # cython-hidapi 0.15 dispatches read(..., 0) to hid_read, which
        # blocks indefinitely by default. Poll only on a confirmed nonblocking
        # handle. Positive reply timeouts still use hid_read_timeout.
        nonblocking = getattr(self.device, "set_nonblocking", None)
        result = nonblocking(1) if callable(nonblocking) else None
        self._drain_timeout_ms = 0 if type(result) is int and result == 0 else 1

    def send(self, packet):
        if self.device.write(b"\x00" + packet) != 33:
            raise OSError("Incomplete APEX receiver HID write")

    def _account_reply(self, cmd, request):
        self.state.unanswered[cmd] -= 1
        # Even a drained reply can restart duplicate suppression. An
        # ambiguous 0x53 may belong to either mode request.
        now = time.perf_counter()
        if cmd in _IDENTITY_LENGTH:
            self.state.last[_frame(cmd)] = now
        elif request is not None and request[2] == cmd and not self.state.unanswered[cmd]:
            self.state.last[request] = now
        else:
            self.state.last[_frame(cmd, _ENABLE)] = self.state.last[_frame(cmd, _DISABLE)] = now

    @staticmethod
    def _required_features(model):
        return 0x80 if model == _STANDARD else 0x90

    def _read(self, timeout, request=None):
        report = bytes(self.device.read(33, timeout))
        if self.rumble is not None and report:
            self.rumble.observe(report)
        # This collection has no numbered reports. Do not ignore a
        # recognizable but misframed refusal behind an apparent success.
        if (len(report) >= 4 and report[1:3] == _MAGIC and report[3] in _CONTROL_LENGTH
                and (len(report) != 33 or report[0] != 0)):
            raise OSError("Malformed APEX receiver control report ID or size")
        packet = report[1:] if len(report) == 33 and report[0] == 0 else report
        if len(packet) < 3 or packet[:2] != _MAGIC:
            return report
        cmd = packet[2]
        if cmd not in _CONTROL_LENGTH:
            return report
        if not self.state.unanswered[cmd]:
            # A second writer or an unaccounted duplicate invalidates the
            # one-reply-per-request assumption. Initial drains are separate.
            if self.playing or self.command_count or request is not None:
                phase = "playback" if self.playing else "control transition"
                raise OSError(f"Unexpected APEX receiver control reply 0x{cmd:02x} during {phase}")
            return report
        try:
            result = _reply(packet, cmd, _CONTROL_LENGTH[cmd])
        except _ReceiverRefusal:
            self._account_reply(cmd, request)
            raise
        self._account_reply(cmd, request)
        requested = request is not None and request[2] == cmd
        if cmd == 0x53:
            if not requested and result != b"\x00":
                raise OSError("APEX receiver returned a conflicting mode refusal")
        elif self._observed_identity is not None:
            # Ignore pre-check traffic. Once a matching response has been
            # used, any extra answer for that field must agree, even during
            # another command's drain or wait. Battery and firmware can vary.
            value = ((result[0], result[1], result[24] & self._required_features(result[0]))
                     if cmd == 1 else result)
            if requested:
                self._observed_identity.setdefault(cmd, value)
            if self._observed_identity.get(cmd, value) != value:
                self._identity_conflict = True
                if self.identity_rounds_completed >= self.identity_rounds_required:
                    raise OSError("APEX receiver controller identity changed")
        return report

    def _check_queued_replies(self, cancelled, deadline):
        # A delayed positive reply can precede the actual answer, even in
        # the last confirmation round. Playback can also drain between probes.
        started = time.perf_counter()
        trace = self.pending_command if self.pending_command is not None else {}
        trace["extra_reports"] = 0
        try:
            for _ in range(64):
                _check_cancel(cancelled)
                poll = time.perf_counter()
                report = self._read(self._drain_timeout_ms)
                now = time.perf_counter()
                if now >= deadline:
                    raise TimeoutError("APEX receiver reply check exceeded its deadline")
                if not report:
                    if self._drain_timeout_ms and now - poll >= PACKET_SECONDS:
                        self.slow_drain = True
                    return
                trace["extra_reports"] += 1
            raise OSError("APEX receiver control replies are busy")
        finally:
            trace["extra_wait_ms"] = round((time.perf_counter() - started) * 1000, 3)

    def ask(self, command, length, payload=b"", *, cancelled=lambda: False, before_send=None,
            playback_probe=False):
        kind = {1: "info", 4: "uuid", 0x53: "enable" if payload == _ENABLE else "disable"}[command]
        self.reply_timeout = False
        started = time.perf_counter()
        trace = self.pending_command = dict(command=kind, opcode=command, start_qpc=started,
                                            send_qpc=None, drain_ms=0., drained_reports=0,
                                            drain_timeout_ms=self._drain_timeout_ms,
                                            write_ms=None, write_result="not_sent", reply_wait_ms=None)
        result = "reply"
        status = None
        try:
            reply = self._ask(command, length, payload, cancelled, before_send, playback_probe)
            if command == 0x53:
                status = reply[0]
            return reply
        except Exception as exc:
            result = type(exc).__name__
            raise
        finally:
            ended = time.perf_counter()
            sent = trace["send_qpc"]
            trace.update(operation_ms=round((ended - started) * 1000, 3),
                         drain_ms=round(trace["drain_ms"], 3),
                         send_to_return_ms=None if sent is None else round((ended - sent) * 1000, 3),
                         result=result, status=status, reply_timeout=self.reply_timeout,
                         info_debt=self.state.unanswered[1],
                         uuid_debt=self.state.unanswered[4], mode_debt=self.state.unanswered[0x53])
            self.commands.append(trace)
            self.command_count += 1
            self.pending_command = None

    def _ask(self, command, length, payload, cancelled, before_send, playback_probe):
        packet = _frame(command, payload)
        trace = self.pending_command
        # The receiver suppresses identical control requests for roughly 100 ms
        # after the reply. Stream reports do not use this throttle.
        # Use QPC, since Python 3.12 monotonic ticks every 15.625 ms on Windows.
        for _ in range(64):
            _check_cancel(cancelled)
            drain = time.perf_counter()
            try:
                pending = self._read(self._drain_timeout_ms)
            finally:
                elapsed = time.perf_counter() - drain
                trace["drain_ms"] += elapsed * 1000
            if pending:
                trace["drained_reports"] += 1
                continue
            # A timed read can cost a whole Windows timer tick. If even a
            # single empty wait spans a report, keep the conservative pacing
            # based on write completion until a timely drain is observed.
            self.slow_drain = self._drain_timeout_ms > 0 and elapsed >= PACKET_SECONDS
            # Drain a burst before pacing from its last valid reply. Recheck
            # the queue after the wait, still within the 64-read bound.
            due = self.state.last.get(packet, -math.inf) + .105
            delay = due - time.perf_counter()
            if delay <= 0:
                break
            while delay > 0:
                _check_cancel(cancelled)
                time.sleep(min(.010, delay))
                # A queued 0xFC has no source timestamp. Read it during
                # playback instead of adding the whole guard to its lifetime.
                # The outer drain handles the last sleep and rechecks pacing
                # from any late control reply observed on this same handle.
                if (delay > .010 and self.playing and self.rumble is not None
                        and self._drain_timeout_ms == 0):
                    self._check_queued_replies(cancelled, math.inf)
                delay = due - time.perf_counter()
        else:
            raise OSError("APEX receiver control replies are busy")
        _check_cancel(cancelled)
        if before_send:
            before_send()
        sent = self.state.last[packet] = trace["send_qpc"] = time.perf_counter()
        # A short or failed write cannot prove the receiver saw nothing.
        self.state.unanswered[command] += 1
        trace["write_result"] = "unconfirmed"
        try:
            self.send(packet)
            trace["write_result"] = "host_write_returned"
        finally:
            written = time.perf_counter()
            trace["write_ms"] = round((written - sent) * 1000, 3)
        # A blocking fallback drain may consume a whole Windows timer tick
        # per read. Only shorten the first wait on a verified polling handle.
        fast = (playback_probe and self._drain_timeout_ms == 0
                and self.state.unanswered[command] <= _PLAYBACK_RETRY_LIMIT)
        timeout = _PROBE_TIMEOUT if fast else _REPLY_TIMEOUT
        trace["reply_limit_ms"] = round(timeout * 1000)
        deadline = written + timeout
        try:
            while time.perf_counter() < deadline:
                _check_cancel(cancelled)
                report = self._read(15, packet)
                # Consume even a late reply for debt/pacing, but never authorize
                # the operation if the blocking read returned past its limit.
                if time.perf_counter() >= deadline:
                    break
                if report:
                    result = _reply(report, command, length)
                    if result is not None:
                        if command == 4 and self.identity_rounds_completed + 1 == self.identity_rounds_required:
                            if self.state.identity_debt or self._drain_timeout_ms == 0 or not self.playing:
                                self._check_queued_replies(cancelled, deadline)
                            if self._identity_conflict:
                                raise OSError("APEX receiver controller identity changed")
                        elif command == 0x53 and result == b"\x00":
                            # The apparent success may precede the actual
                            # refusal, even on the final disable before close.
                            self._check_queued_replies(cancelled, deadline)
                        return result
            # A later missing response cannot turn an observed controller
            # change into a retryable timeout.
            if self._identity_conflict:
                raise OSError("APEX receiver controller identity changed")
            # Only a missing reply after a completed write is retryable.
            # A native read or write can itself raise TimeoutError.
            self.reply_timeout = True
            raise TimeoutError(f"APEX receiver timed out on 0x{command:02x}")
        finally:
            trace["reply_wait_ms"] = round((time.perf_counter() - written) * 1000, 3)

    def _settled_during_guard(self, cancelled, retry_start):
        # After one playback timeout the retry can answer first. Use the
        # existing duplicate-request wait to collect the other actual reply.
        # A stalled poll must fall back to the full second pair.
        due = min(self.state.last[_frame(1)] + .105, retry_start + _IDENTITY_INTERVAL)
        while time.perf_counter() < due:
            self._check_queued_replies(cancelled, math.inf)
            if self._identity_conflict:
                raise OSError("APEX receiver controller identity changed")
            remaining = due - time.perf_counter()
            if remaining <= 0:
                break
            if not self.state.identity_debt:
                return True
            time.sleep(min(.010, remaining))
        return False

    def _identity_once(self, cancelled, playback_probe):
        self.stage = "info"
        info = self.ask(1, 25, cancelled=cancelled, playback_probe=playback_probe)
        self.capabilities = dict(model=info[0], connection=info[1], linear_grip=bool(info[24] & 0x80),
                                 haptic_trigger=bool(info[24] & 0x10))
        # Require both advertised capabilities for special editions. Only
        # the grip lanes are ever driven, on every model.
        model = info[0]
        required = self._required_features(model)
        if model not in _MODEL_NAMES or info[1] != 1 or (info[24] & required) != required:
            self.stage = "model"
            raise ValueError("Requires a supported APEX 6 Pro with linear grips on its dedicated receiver")
        self.stage = "uuid"
        uid = self.ask(4, 16, cancelled=cancelled, playback_probe=playback_probe)
        # Common k6 INFO field, published by the transport only after the
        # complete model and UUID match. No separate battery query.
        self._info_charge = info[6]
        return validate_target({"path": self.path.decode("utf-8"), "uuid": uid.hex(), "model": model})

    def identity(self, cancelled=lambda: False, *, expected=None, playback_sample=False, playback_probe=False,
                 same_session=False, playback_retry=False):
        # Replies have no request ID. At least one answer for each field must
        # be newer than this check. A delayed reply can cross probes and handle
        # reopenings; only an actual extra, valid reply pays down the count.
        # An early playback sample never authorizes a mode change or restart.
        # The transport combines consecutive samples under the old deadline.
        self.identity_rounds_required = 1 if playback_sample else 1 + self.state.identity_debt
        self.identity_rounds_completed = 0
        self._observed_identity = {} if self.state.identity_debt or same_session else None
        self._identity_conflict = False
        if self._observed_identity is not None and same_session:
            # A late answer between probes on this already armed handle can
            # reveal a transient controller swap, even if it swaps back.
            model = expected.get("model", _STANDARD)
            self._observed_identity.update({1: (model, 1, self._required_features(model)),
                                            4: bytes.fromhex(expected["uuid"])})
        pending_info = self.state.unanswered[1]
        first_charge = None
        retry_start = time.perf_counter() if playback_retry else None
        for index in range(self.identity_rounds_required):
            target = self._identity_once(cancelled, playback_probe and index == 0)
            if not index or not pending_info:
                first_charge = self._info_charge
            elif pending_info and self._info_charge != first_charge:
                # One of these may have predated the check. Withhold the
                # reading even if a third round agrees with the first.
                first_charge = None
            if expected is not None and target != expected:
                raise OSError("APEX receiver controller identity changed")
            expected = target
            self.identity_rounds_completed += 1
            if (playback_retry and same_session and self.playing and self._drain_timeout_ms == 0
                    and index == 0 and self.identity_rounds_required == 2
                    and self._settled_during_guard(cancelled, retry_start)):
                # Every INFO and UUID, including the request predating this
                # retry, now has a matching reply. Their order is unknown.
                self.identity_rounds_required = self.identity_rounds_completed
                if pending_info:
                    first_charge = None
                break
        self._info_charge = first_charge
        return expected

    def close(self):
        if self.device is not None:
            if self.device.close() is False:
                raise OSError("APEX receiver handle close is unconfirmed")
            self.device = None
        if self.claimed:
            self.state.owner.release()
            self.claimed = False


_probe_lock = threading.Lock()
_pending_probes = {}


def _release_probes_locked():
    for path, receiver in list(_pending_probes.items()):
        receiver.close()
        del _pending_probes[path]


def release_apex_discovery():
    """Retry closing any unconfirmed read-only probe, including unplugged paths."""
    with _probe_lock:
        _release_probes_locked()
    return True


def list_apex_receivers(*, hid_module=None, diagnostics=None):
    """Read identity and capabilities. Discovery never configures any motor."""
    hid = _hid(hid_module)
    targets = []
    with _probe_lock:
        _release_probes_locked()
        paths = _candidates(hid, diagnostics)
        rejected = Counter()
        if diagnostics is not None:
            diagnostics.update(candidates=len(set(paths)), rejected=rejected, verified=0, probes=[])
        for path in dict.fromkeys(paths):
            if paths.count(path) != 1:
                rejected["ambiguous"] += 1
                continue
            receiver = _Receiver(hid, path)
            try:
                receiver.open()
                try:
                    selection = receiver.identity()
                except TimeoutError:
                    if not receiver.reply_timeout:
                        raise
                    # An idle receiver or a concurrent, identical read-only query
                    # can leave the first request unanswered. Recheck both pieces
                    # of identity on this handle before offering it for selection.
                    if diagnostics is not None:
                        diagnostics['identity_retries'] = diagnostics.get('identity_retries', 0) + 1
                    selection = receiver.identity()
                targets.append(selection)
                receiver.stage = "verified"
            except (OSError, ValueError):
                rejected[receiver.stage] += 1
                continue
            finally:
                try:
                    receiver.close()
                except Exception:
                    _pending_probes[path] = receiver
                    if diagnostics is not None:
                        diagnostics["cleanup_failed"] = True
                    raise
                finally:
                    if diagnostics is not None and len(diagnostics["probes"]) < 32:
                        descriptor = {"open": "not_checked", "descriptor": "rejected"}.get(
                            receiver.stage, "verified")
                        diagnostics["probes"].append(dict(result=receiver.stage, descriptor=descriptor,
                                                          **receiver.capabilities))
        if diagnostics is not None:
            diagnostics["verified"] = len(targets)
    return targets


class ApexGripTransport:
    """Single-worker owner. Stop debt starts before the first mode write.

    stop() verifies the selected receiver and controller again. A failed ACK
    or failed close leaves the same handle available for a cleanup retry.
    """
    def __init__(self, selection, *, hid_module=None, clock=None, game_rumble_mix=False):
        self.target = validate_target(selection)
        if type(game_rumble_mix) is not bool:
            raise ValueError("게임 기본 진동 혼합 설정은 켜기 또는 끄기여야 합니다.")
        self.game_rumble_mix = game_rumble_mix
        self.rumble = None
        self._hid_module = hid_module
        self._clock = time.perf_counter if clock is None else clock
        self.write_started = None
        self._receiver = None
        self.battery_source = None
        self._started = self._armed = self._dirty = self._enable_acked = False
        self._cancelled = lambda: False
        self._next_identity = 0.
        self._verified_at = None
        self._next_sample = math.inf
        self._previous_sample = None
        self._sample_charge = None
        self._silent_reports = 0
        self._neutral_reports = 0
        self._identity_phase = "not_started"
        self._identity_result = "not_checked"
        self._identity_retries = 0
        self._identity_checks = 0
        self._identity_elapsed_ms = None
        self._mode_confirmations = self._mode_confirmations_required = 0
        self._neutral_write = "not_requested"
        self._disable_ack = "not_requested"

    def next_write_due(self, nominal, returned, spacing):
        if self._receiver.slow_drain:
            return max(nominal, returned + spacing)
        # Bound the software send interval (7.2 ms) and time after return
        # (6 ms) even when the write consumed more than its entire slot.
        return max(nominal, self.write_started + spacing, returned + .75 * PACKET_SECONDS)

    def diagnostics(self):
        receiver = self._receiver
        snapshot = dict(identity_phase=self._identity_phase, identity_result=self._identity_result,
                        identity_checks=self._identity_checks, identity_elapsed_ms=self._identity_elapsed_ms,
                        playback_retries=self._identity_retries, cleanup_owed=self._dirty,
                        enable_acknowledged=self._enable_acked,
                        mode_confirmations=self._mode_confirmations,
                        mode_confirmations_required=self._mode_confirmations_required,
                        neutral_write=self._neutral_write, disable_ack=self._disable_ack)
        if self.rumble is not None:
            snapshot['game_rumble'] = self.rumble.diagnostics()
        if receiver is not None:
            commands = list(receiver.commands)
            pending = receiver.pending_command
            snapshot.update(commands=commands, commands_omitted=max(0, receiver.command_count - len(commands)),
                            current_command=None if pending is None else pending.copy(),
                            identity_rounds_required=receiver.identity_rounds_required,
                            identity_rounds_completed=receiver.identity_rounds_completed,
                            info_debt=receiver.state.unanswered[1], uuid_debt=receiver.state.unanswered[4],
                            mode_debt=receiver.state.unanswered[0x53])
        return snapshot

    def _verify(self, cancelled=lambda: False, *, phase):
        self._identity_phase = phase
        self._identity_result = "checking"
        self._identity_checks += 1
        self._identity_elapsed_ms = None
        start = time.perf_counter()
        try:
            self._receiver.identity(cancelled, expected=self.target, same_session=self._armed,
                                    playback_probe=phase in ("playback", "playback_sample"),
                                    playback_retry=phase == "playback_retry",
                                    playback_sample=phase == "playback_sample")
        except Exception as exc:
            self._identity_result = type(exc).__name__
            raise
        finally:
            self._identity_elapsed_ms = round((time.perf_counter() - start) * 1000, 3)
        if phase == "playback_sample":
            self._identity_result = "sampled"
            return
        self._identity_result = "matched"
        self._verified_at = self._clock()
        # Only expose the final INFO field after all matching UUID checks.
        if phase not in ("cleanup", "cleanup_retry"):
            self.battery_source = getattr(self._receiver, '_info_charge', None)

    def _verify_boundary(self, cancelled=lambda: False, *, phase):
        # Only the first identity check at open/stop can absorb an isolated
        # missing reply. Never retry a mode command, native I/O failure or a
        # check entered with unresolved replies from an earlier operation.
        clean = not any(self._receiver.state.unanswered.values())
        try:
            self._verify(cancelled, phase=phase)
        except TimeoutError:
            if not clean or not self._receiver.reply_timeout:
                raise
            _check_cancel(cancelled)
            # identity() now requires an extra matching INFO/UUID pair for
            # any reply still in flight, on this exact handle.
            self._verify(cancelled, phase=phase + "_retry")

    def _verify_control(self, cancelled=lambda: False, *, force=False):
        if force or self._clock() >= self._verified_at + _IDENTITY_INTERVAL:
            self._verify(cancelled, phase="cleanup" if self.rumble and not self.rumble.starting else "open")
            return True
        return False

    def _set_streaming(self, enable, cancelled=lambda: False):
        # Success ACKs for enable and disable have no request identifier. A
        # previous timeout can cross both cleanup retries and handle reopening.
        # Require more matching ACKs than could predate this operation, and
        # verify the selected controller again before each additional write.
        self._mode_confirmations = 0
        self._mode_confirmations_required = 1 + self._receiver.state.unanswered[0x53]
        if not enable and not self._enable_acked:
            self._mode_confirmations_required = max(2, self._mode_confirmations_required)

        def before_send():
            if self._clock() >= self._verified_at + _IDENTITY_INTERVAL:
                raise OSError("APEX identity expired before mode write")
            self._dirty = True
            if not enable:
                self._disable_ack = "unconfirmed"

        for index in range(self._mode_confirmations_required):
            if self.rumble is not None:
                self._verify_control(cancelled, force=bool(index))
            elif index:
                self._verify(cancelled, phase="open" if enable else "cleanup")
            status = self._receiver.ask(0x53, 1, _ENABLE if enable else _DISABLE,
                                        cancelled=cancelled, before_send=before_send)
            if status != b"\x00":
                if enable:
                    raise OSError("APEX receiver refused grip streaming")
                self._disable_ack = "refused"
                raise OSError("APEX grip disable was refused")
            self._mode_confirmations += 1
        if enable:
            self._enable_acked = True
        else:
            self._disable_ack = "acknowledged"

    def open(self, cancelled=lambda: False):
        if self._started:
            raise RuntimeError("APEX grip transport has already been started")
        self._started = True
        self._cancelled = cancelled
        _check_cancel(cancelled)
        hid = _hid(self._hid_module)
        path = self.target["path"].encode("utf-8")
        if _candidates(hid).count(path) != 1:
            raise OSError("Selected APEX receiver is absent or ambiguous")
        self._receiver = _Receiver(hid, path)
        self._receiver.open()
        if self.game_rumble_mix:
            from apex_rumble import ApexRumble
            if self._receiver._drain_timeout_ms != 0:
                raise OSError("APEX 게임 진동 혼합에 필요한 비차단 HID 읽기를 사용할 수 없습니다.")
            self.rumble = self._receiver.rumble = ApexRumble(self._receiver, time)
        self._verify_boundary(cancelled, phase="open")
        self._set_streaming(True, cancelled)
        if self.rumble is not None:
            self.rumble.start(cancelled, lambda force: self._verify_control(cancelled, force=force))
        # A slow 0x53 ACK can outlive the controller check in either mode.
        if self._clock() >= self._verified_at + _IDENTITY_INTERVAL:
            self._verify(cancelled, phase="open")
        _check_cancel(cancelled)
        self._schedule_identity()
        self._next_identity = self._verified_at + _IDENTITY_INTERVAL
        self._armed = self._receiver.playing = True

    def _schedule_identity(self):
        now = self._clock()
        self._next_identity = now + _IDENTITY_INTERVAL
        self._previous_sample = None
        self._sample_charge = None
        self._next_sample = now + _CONFIRM_AFTER if self._receiver.state.identity_debt == 1 else math.inf

    def prepare_next_write(self, period, *, during_identity):
        # Use the idle part of the last verified report's playback interval.
        # The worker owns the handle throughout, and sends no waveform until
        # the replacement check completes and fresh audio is available.
        now = self._clock()
        if now + period >= self._next_identity:
            self._refresh_identity(during_identity)
        elif now >= self._next_sample and self._receiver.state.identity_debt == 1:
            self._refresh_identity(during_identity, sample=True)
        else:
            return False
        return True

    def _refresh_identity(self, during_identity, *, sample=False):
        if not self._armed:
            raise RuntimeError("APEX grip transport is stopped")
        try:
            check = during_identity or self._cancelled
            _check_cancel(check)
            recovered = False
            try:
                if sample:
                    started = self._clock()
                    self._verify(check, phase="playback_sample")
                    _check_cancel(check)
                    now = self._clock()
                    if now < self._next_identity:
                        # At most one old reply per opcode. Of two matching
                        # pairs at least one reply per field must postdate the
                        # FIRST request. Never renew from the newer pair alone.
                        if self._previous_sample is not None:
                            self._next_identity = self._previous_sample + _IDENTITY_INTERVAL
                            self._identity_result = "matched"
                            # A delayed INFO must not publish an old battery
                            # level. Wait for agreement across both samples.
                            self.battery_source = (self._sample_charge
                                                   if self._sample_charge == self._receiver._info_charge
                                                   else None)
                        self._previous_sample = started
                        self._sample_charge = self._receiver._info_charge
                        self._next_sample = now + _CONFIRM_AFTER
                        return False
                    # The prior authorization expired during I/O. No sample
                    # can restart playback. Fall through to a full check.
                self._verify(check, phase="playback")
            except TimeoutError:
                if not self._receiver.reply_timeout:
                    raise
                # A receiver may miss one INFO or UUID during playback. Keep
                # this handle, pause waveform writes, and repeat the full check.
                # The audio worker continues checking input expiry at each read.
                _check_cancel(check)
                if self._receiver.state.identity_debt > _PLAYBACK_RETRY_LIMIT:
                    raise
                self._identity_retries += 1
                if self.rumble is not None:
                    self.rumble.invalidate("resync")
                pending = self._receiver.state.identity_debt
                retry_start = self._clock()
                self._verify(check, phase="playback_retry")
                if pending and self._receiver.identity_rounds_completed == 1:
                    # Both replies arrived. The later one might still be
                    # the original, so count from the start of the retry.
                    self._verified_at = retry_start
                recovered = True
            _check_cancel(check)
            self._schedule_identity()
            if recovered:
                self._next_identity = self._verified_at + _IDENTITY_INTERVAL
            return recovered
        except BaseException:
            self._armed = False
            raise

    def write(self, payload, *, during_identity=None, substep=False, samples=None):
        if not self._armed:
            raise RuntimeError("APEX grip transport is stopped")
        if (not isinstance(payload, bytes) or len(payload) != 32
                or payload[:5] != _NEUTRAL[:5] or payload[29:31] != b"\x00\x00"
                or payload[5:29:3] != b"\x80" * 8 or payload[31] != sum(payload[2:31]) & 255):
            raise ValueError("Expected one grip-only APEX waveform packet")
        try:
            _check_cancel(self._cancelled)
            if self._clock() >= self._next_identity:
                recovered = self._refresh_identity(during_identity)
                if recovered or during_identity is not None:
                    # The audio worker may have discarded this frame and FIR
                    # history while the receiver was answering. Start fresh.
                    return False
            mixed = None
            if (self.rumble is None and self._receiver._drain_timeout_ms == 0
                    and self._receiver.state.identity_debt):
                # Consume delayed answers while the old approval is still
                # valid. This pays only observed debt and never renews it.
                # Mix already drains this same queue in poll().
                self._receiver._check_queued_replies(self._cancelled, math.inf)
            if self.rumble is not None:
                levels = self.rumble.poll(self._cancelled)
                if levels is not None and any(levels):
                    if samples is None:
                        if payload != _NEUTRAL:
                            raise ValueError("Mixing requires signed grip samples")
                        samples = np.zeros((8, 2))
                    combined = self.rumble.mixer.mix(samples, levels)
                    mixed = _center_audio(_pack_grips(combined), combined)
                else:
                    self.rumble.mixer.advance()
            # Compute the audio-only fallback without changing the encoder
            # or the counters. A game request can expire during synthesis.
            # Wake interpolation on the first native precursor after true
            # silence, even if the corrected samples themselves are at rest.
            was_neutral = payload == _NEUTRAL
            payload = _center_audio(payload, samples)
            quiet = payload == _NEUTRAL or (samples is None and substep and
                                             all(v in (127, 128) for v in payload[5:29]))
            neutral = min(self._neutral_reports + 1, _IDLE_AFTER_REPORTS) if was_neutral and quiet else 0
            onset = not neutral and self._neutral_reports == _IDLE_AFTER_REPORTS
            previous = 0 if onset else self._silent_reports
            silent = min(previous + 1, _IDLE_AFTER_REPORTS) if quiet else 0
            if silent == _IDLE_AFTER_REPORTS:
                payload = _IDLE
            _check_cancel(self._cancelled)
            if mixed is not None:
                if self.rumble.fresh():
                    payload = mixed
                    silent = neutral = 0
                else:
                    self.rumble.invalidate("expired")
                    mixed = None
                    _check_cancel(self._cancelled)
            started = self._clock()
            if started >= self._next_identity:
                # A scheduling pause can cross the deadline even after the
                # earlier check. Never send the prepared bytes on return.
                self._refresh_identity(during_identity)
                return False
            self.write_started = started
            self._receiver.send(payload)
            if mixed is not None:
                self.rumble.mixed_on_wire()
            self._silent_reports = silent
            self._neutral_reports = neutral
            rumble_diagnostics.record_sent('apex6pro', self.target, payload)
        except BaseException:
            self._armed = False
            raise

    def stop(self):
        self._armed = False
        if self._receiver is not None:
            self._receiver.playing = False
        if self.rumble is not None:
            self.rumble.stop_input()
        if self._dirty:
            self._neutral_write = self._disable_ack = "not_sent"
            self._mode_confirmations = self._mode_confirmations_required = 0
            self._verify_boundary(phase="cleanup")  # Never silence a replacement pad on the same dongle.
            # Even if the neutral write fails, attempt an acknowledged disable.
            neutral_error = None
            try:
                self._neutral_write = "unconfirmed"
                self._receiver.send(_NEUTRAL)
                self._neutral_write = "host_write_returned"
                rumble_diagnostics.record_sent('apex6pro', self.target, _NEUTRAL)
            except Exception as exc:
                neutral_error = exc
                self._verify(phase="cleanup")  # Recheck after uncertain HID I/O.
            reporting_error = None
            if self.rumble is not None and self.rumble.owed:
                try:
                    self.rumble.disable(self._verify_control)
                except Exception as exc:
                    # Still try to silence the same grips. Never release the
                    # owner until both independent shutdowns are confirmed.
                    reporting_error = exc
                    self._verify(phase="cleanup")
            self._set_streaming(False)
            if reporting_error is not None:
                raise reporting_error
            if neutral_error is not None:
                raise neutral_error
            self._dirty = False
        return True

    def close(self):
        self.stop()
        if self._receiver is not None:
            self._receiver.close()
            self._receiver = None
        return True
