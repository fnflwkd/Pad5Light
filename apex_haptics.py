# Protocol and resampling references: Copyright (c) 2026 Mikalai Kaliaha.
# MIT License, see licenses/openflydigi-MIT.txt.
# Pad5Light adaptations (2026-12-03): Windows HIDAPI binding, grip-only
# ownership with acknowledged disable, and vectorized stereo decimation.
# Pad5Light 2026-12-12: shared stereo peak curve before grip boost.
"""APEX 6 Pro dedicated-receiver grip output. One handle per session.

GPA6 wire-format reference: Mikalai Kaliaha, openflydigi, commit
5e2ace80c1131255dac237854b6f60eee7196000. See docs/apex6-pro-research.md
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
PACKET_SECONDS = 0.008
FRAMES_PER_PACKET = 384
DEFAULT_GRIP_BOOST = 150


def validate_grip_boost(value):
    if type(value) is not int or not 100 <= value <= 200:
        raise ValueError('APEX 그립 보정은 100~200%의 정수로 입력하세요.')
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
        self.gain = validate_grip_boost(boost_percent) / 100
        # Above the original 150% default, add up to 2x more small-signal
        # gain. The soft knee in encode() still maps full scale to full scale.
        extra_gain = 1 + max(0, boost_percent - 150) / 50
        self.gain *= extra_gain
        self.reset()

    def set_curve(self, value):
        """Change the next report's response without clearing the FIR history."""
        self.curve = validate_curve(value)

    def reset(self):
        self._history = np.zeros((len(_FIR) - 1, 2), np.float32)
        self._pending = np.empty((0, 2), np.float32)

    def encode(self, waveform):
        if (not isinstance(waveform, np.ndarray) or waveform.dtype != np.float32
                or waveform.ndim != 2 or waveform.shape[1] != 2
                or not np.isfinite(waveform).all()):
            raise ValueError("Expected finite 48 kHz float32 stereo waveform")
        block = np.concatenate((self._pending, waveform))
        used = len(block) // FRAMES_PER_PACKET * FRAMES_PER_PACKET
        self._pending = block[used:].copy()
        if not used:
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
        if self.gain != 1:
            # Unity at full scale, requested small-signal gain near silence.
            samples = self.gain * samples / (1 + (self.gain - 1) * np.abs(samples))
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
    return {"path": path, "uuid": uuid.lower(), "name": NAME}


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
                raise OSError(f"APEX receiver refused 0x{command:02x} ({data[5]})")
            return data[5:end]
    raise OSError("Invalid APEX receiver response checksum or padding")


class _PathState:
    def __init__(self):
        self.owner = threading.Lock()
        self.last = {}
        self.unanswered = Counter()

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

    def open(self):
        if not self.state.owner.acquire(blocking=False):
            raise OSError("APEX receiver is busy")
        self.claimed = True
        self.device = self.hid.device()
        self.device.open_path(self.path)
        self.stage = "descriptor"
        _verify_descriptor(self.device.get_report_descriptor())

    def send(self, packet):
        if self.device.write(b"\x00" + packet) != 33:
            raise OSError("Incomplete APEX receiver HID write")

    def _read(self, timeout, request=None):
        report = bytes(self.device.read(33, timeout))
        packet = report[1:] if len(report) == 33 and report[0] == 0 else report
        if len(packet) == 32 and packet[:2] == _MAGIC:
            cmd = packet[2]
            if cmd in _CONTROL_LENGTH and self.state.unanswered[cmd]:
                try:
                    _reply(packet, cmd, _CONTROL_LENGTH[cmd])
                except OSError:
                    pass  # An invalid response cannot account for a pending one.
                else:
                    self.state.unanswered[cmd] -= 1
                    # Even a reply discarded in the drain can restart the
                    # receiver's duplicate suppression interval. An ambiguous
                    # 0x53 may belong to either mode request.
                    now = time.perf_counter()
                    if cmd in _IDENTITY_LENGTH:
                        self.state.last[_frame(cmd)] = now
                    elif request is not None and request[2] == cmd and not self.state.unanswered[cmd]:
                        self.state.last[request] = now
                    else:
                        self.state.last[_frame(cmd, _ENABLE)] = self.state.last[_frame(cmd, _DISABLE)] = now
        return report

    def ask(self, command, length, payload=b"", *, cancelled=lambda: False, before_send=None):
        kind = {1: "info", 4: "uuid", 0x53: "enable" if payload == _ENABLE else "disable"}[command]
        self.reply_timeout = False
        started = time.perf_counter()
        trace = self.pending_command = dict(command=kind, opcode=command, start_qpc=started,
                                            send_qpc=None, drain_ms=0., drained_reports=0,
                                            write_ms=None, write_result="not_sent", reply_wait_ms=None)
        result = "reply"
        status = None
        try:
            reply = self._ask(command, length, payload, cancelled, before_send)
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

    def _ask(self, command, length, payload, cancelled, before_send):
        packet = _frame(command, payload)
        trace = self.pending_command
        # The receiver suppresses identical control requests for roughly 100 ms
        # after the reply. Stream reports do not use this throttle.
        # Use QPC, since Python 3.12 monotonic ticks every 15.625 ms on Windows.
        for _ in range(64):
            _check_cancel(cancelled)
            drain = time.perf_counter()
            try:
                pending = self._read(1)
            finally:
                trace["drain_ms"] += (time.perf_counter() - drain) * 1000
            if pending:
                trace["drained_reports"] += 1
                continue
            # Drain a burst before pacing from its last valid reply. Recheck
            # the queue after the wait, still within the 64-read bound.
            due = self.state.last.get(packet, -math.inf) + .105
            delay = due - time.perf_counter()
            if delay <= 0:
                break
            while delay > 0:
                _check_cancel(cancelled)
                time.sleep(min(.010, delay))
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
        deadline = written + .55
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
                        return result
            # Only a missing reply after a completed write is retryable.
            # A native read or write can itself raise TimeoutError.
            self.reply_timeout = True
            raise TimeoutError(f"APEX receiver timed out on 0x{command:02x}")
        finally:
            trace["reply_wait_ms"] = round((time.perf_counter() - written) * 1000, 3)

    def _identity_once(self, cancelled):
        self.stage = "info"
        info = self.ask(1, 25, cancelled=cancelled)
        self.capabilities = dict(model=info[0], connection=info[1], linear_grip=bool(info[24] & 0x80))
        if info[:2] != b"\x96\x01" or not (info[24] & 0x80):
            self.stage = "model"
            raise ValueError("Requires a standard APEX 6 Pro with linear grips on its dedicated receiver")
        self.stage = "uuid"
        uid = self.ask(4, 16, cancelled=cancelled)
        self._info_charge = info[6]
        return validate_target({"path": self.path.decode("utf-8"), "uuid": uid.hex()})

    def identity(self, cancelled=lambda: False, *, expected=None):
        # Replies have no request ID. At least one answer for each field must
        # be newer than this check. A delayed reply can cross probes and handle
        # reopenings; only an actual extra, valid reply pays down the count.
        self.identity_rounds_required = 1 + self.state.identity_debt
        self.identity_rounds_completed = 0
        for _ in range(self.identity_rounds_required):
            target = self._identity_once(cancelled)
            if expected is not None and target != expected:
                raise OSError("APEX receiver controller identity changed")
            expected = target
            self.identity_rounds_completed += 1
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
    def __init__(self, selection, *, hid_module=None):
        self.target = validate_target(selection)
        self._hid_module = hid_module
        self._receiver = None
        self.battery_source = None
        self._started = self._armed = self._dirty = self._enable_acked = False
        self._cancelled = lambda: False
        self._next_identity = 0.
        self._identity_phase = "not_started"
        self._identity_result = "not_checked"
        self._identity_retries = 0
        self._identity_checks = 0
        self._identity_elapsed_ms = None
        self._mode_confirmations = self._mode_confirmations_required = 0
        self._neutral_write = "not_requested"
        self._disable_ack = "not_requested"

    def diagnostics(self):
        receiver = self._receiver
        snapshot = dict(identity_phase=self._identity_phase, identity_result=self._identity_result,
                        identity_checks=self._identity_checks, identity_elapsed_ms=self._identity_elapsed_ms,
                        playback_retries=self._identity_retries, cleanup_owed=self._dirty,
                        enable_acknowledged=self._enable_acked,
                        mode_confirmations=self._mode_confirmations,
                        mode_confirmations_required=self._mode_confirmations_required,
                        neutral_write=self._neutral_write, disable_ack=self._disable_ack)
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
            self._receiver.identity(cancelled, expected=self.target)
        except Exception as exc:
            self._identity_result = type(exc).__name__
            raise
        finally:
            self._identity_elapsed_ms = round((time.perf_counter() - start) * 1000, 3)
        self._identity_result = "matched"
        # Only expose the final INFO field after all matching UUID checks.
        if phase != "cleanup":
            self.battery_source = getattr(self._receiver, '_info_charge', None)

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
            self._dirty = True
            if not enable:
                self._disable_ack = "unconfirmed"

        for index in range(self._mode_confirmations_required):
            if index:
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
        self._verify(cancelled, phase="open")
        self._set_streaming(True, cancelled)
        _check_cancel(cancelled)
        self._next_identity = time.perf_counter() + .25
        self._armed = True

    def prepare_next_write(self, period, *, during_identity):
        # Use the idle part of the last verified report's playback interval.
        # The worker owns the handle throughout, and sends no waveform until
        # the replacement check completes and fresh audio is available.
        if time.perf_counter() + period < self._next_identity:
            return False
        self._refresh_identity(during_identity)
        return True

    def _refresh_identity(self, during_identity):
        if not self._armed:
            raise RuntimeError("APEX grip transport is stopped")
        try:
            check = during_identity or self._cancelled
            _check_cancel(check)
            recovered = False
            try:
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
                self._verify(check, phase="playback_retry")
                recovered = True
            _check_cancel(check)
            self._next_identity = time.perf_counter() + .25
            return recovered
        except BaseException:
            self._armed = False
            raise

    def write(self, payload, *, during_identity=None):
        if not self._armed:
            raise RuntimeError("APEX grip transport is stopped")
        if (not isinstance(payload, bytes) or len(payload) != 32
                or payload[:5] != _NEUTRAL[:5] or payload[29:31] != b"\x00\x00"
                or payload[5:29:3] != b"\x80" * 8 or payload[31] != sum(payload[2:31]) & 255):
            raise ValueError("Expected one grip-only APEX waveform packet")
        try:
            _check_cancel(self._cancelled)
            if time.perf_counter() >= self._next_identity:
                recovered = self._refresh_identity(during_identity)
                if recovered or during_identity is not None:
                    # The audio worker may have discarded this frame and FIR
                    # history while the receiver was answering. Start fresh.
                    return False
            _check_cancel(self._cancelled)
            self._receiver.send(payload)
            rumble_diagnostics.record_sent('apex6pro', self.target, payload)
        except BaseException:
            self._armed = False
            raise

    def stop(self):
        self._armed = False
        if self._dirty:
            self._neutral_write = self._disable_ack = "not_sent"
            self._mode_confirmations = self._mode_confirmations_required = 0
            self._verify(phase="cleanup")  # Never silence a replacement pad on the same dongle.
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
            self._set_streaming(False)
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
