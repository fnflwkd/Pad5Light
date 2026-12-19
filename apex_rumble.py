"""Experimental APEX 6 Pro game rumble input. Owned by the grip writer.

The receiver has one read queue. Route reports from all reads (including
identity/ACK waits) through observe, never open a competing Windows reader.
Protocol provenance and the measured limits are in apex_rumble_protocol.py
and SOURCES.md. This is a device-wide, not process, source.
"""
from apex_game_mix import ApexGameMixer
from apex_rumble_protocol import parse, request


_MAX_AGE = .250
_ACK_TIMEOUT = .250


class ApexRumble:
    def __init__(self, receiver, timer):
        self.receiver = receiver
        self.timer = timer
        self.mixer = ApexGameMixer()
        self.owed = False
        self.running = False
        self.starting = True
        self.state = "starting"
        self.reports = self.invalid = self.mixed = 0
        self.expirations = self.unplayed_pulses = 0
        self._unsent = [False, False]
        self._released = False
        self._sent_op = None
        self._ack = None
        self._last_poll = None
        self._sample = None

    def diagnostics(self):
        return dict(state=self.state, reports=self.reports, invalid=self.invalid,
                    mixed_reports=self.mixed, cleanup_owed=self.owed,
                    expirations=self.expirations, unplayed_grip_pulses=self.unplayed_pulses,
                    pending=[self.receiver.state.rumble_pending[i] for i in (1, 3, 2)])

    def invalidate(self, state):
        if state == "expired":
            self.expirations += 1
        self._unsent = [False, False]
        self._sample = None
        # Phase follows the output stream, never the lifetime of a request.
        self.state = state

    def mixed_on_wire(self):
        self.mixed += 1
        self._unsent = [False, False]

    def observe(self, report):
        try:
            frame = parse(report)
        except ValueError as exc:
            self.invalid += 1
            self.invalidate("invalid")
            # Data loss removes just the native contribution. A broken
            # control status must never confirm a mode change.
            if self.starting and not self.owed:
                raise OSError("APEX 게임 진동 보고가 시작 전에 감지되었습니다. 다른 햅틱 앱을 확인하세요.") from exc
            status = b"\x5a\xa5\xfc\x08"
            if report[:4] == status or report[1:5] == status:
                raise OSError("APEX 게임 진동 보고 상태 응답이 올바르지 않습니다.") from exc
            return
        if frame is None:
            return
        kind, a, b = frame
        if kind == "status":
            pending = self.receiver.state.rumble_pending
            # A valid reply can restart duplicate suppression even when its
            # origin is uncertain and we must stop.
            self.receiver.state.last[request(a)] = self.timer.perf_counter()
            # Outstanding replies survive handle replacement. They cannot
            # explain away a competing status outside our own transaction.
            # Keep that debt: the real late reply may still be in flight.
            if self._sent_op == a and pending[a]:
                pending[a] -= 1
                self._ack = a
            elif self.running or self.starting or ((self.owed or self._released) and b):
                raise OSError("APEX 게임 진동 보고 설정이 다른 곳에서 변경되었습니다.")
        elif self.running:
            self.reports += 1
            stamp = self.timer.perf_counter()
            # The previous lease can end between two successful polls.
            if self._sample is not None and any(self._sample[1]) and not 0 <= stamp - self._sample[0] <= _MAX_AGE:
                self.invalidate("expired")
            previous = self._sample[1] if self._sample is not None else (0, 0)
            for grip, level in enumerate((a, b)):
                if not level:
                    # Explicit zero always wins. Count a whole pulse lost
                    # between writes rather than playing it after release.
                    self.unplayed_pulses += int(self._unsent[grip])
                    self._unsent[grip] = False
                elif not previous[grip]:
                    self._unsent[grip] = True
            self._sample = (stamp, (a, b))
            self.state = "active" if a or b else "zero"
        elif self.starting and not self.owed:
            raise OSError("APEX 게임 진동 보고가 이미 켜져 있습니다. 다른 햅틱 앱을 확인하세요.")

    @staticmethod
    def _check(cancelled):
        if cancelled():
            raise RuntimeError("APEX game rumble cancelled or expired")

    def _drain(self, cancelled):
        for _ in range(64):
            self._check(cancelled)
            if not self.receiver._read(0):
                return
        self.invalidate("overrun")
        raise OSError("APEX 게임 진동 입력 대기열을 비울 수 없습니다.")

    def _command(self, op, cancelled, verify):
        packet = request(op)
        state = self.receiver.state
        now = self.timer.perf_counter
        # Status has an op but no request number. A timed-out write can
        # still have happened. Do not release based on its old ACK.
        confirmations = 1 + state.rumble_pending[op]
        for index in range(confirmations):
            if index:
                verify(force=True)
            for _ in range(64):
                self._drain(cancelled)
                self._check(cancelled)
                if verify(force=False):
                    # Verification can consume a delayed FC status. Recheck
                    # pacing and cancellation from that observation too.
                    continue
                due = state.last.get(packet, -1.) + .105
                if now() >= due:
                    break
                while now() < due:
                    self._check(cancelled)
                    self.timer.sleep(min(.010, max(0., due - now())))
            else:
                raise OSError("APEX 게임 진동 보고 응답이 계속 들어옵니다.")
            self._ack = None
            self.owed = True
            state.rumble_pending[op] += 1
            state.last[packet] = now()
            # On interruption retain the attempted operation until cleanup
            # drains any queued reply or sends its own release command.
            self._sent_op = op
            self.receiver.send(packet)
            deadline = now() + _ACK_TIMEOUT
            while now() < deadline:
                self._check(cancelled)
                self.receiver._read(15)
                if now() >= deadline:
                    break
                if self._ack == op:
                    break
            if self._ack != op or now() >= deadline:
                raise TimeoutError(f"APEX 게임 진동 보고 0xFC/{op} 응답 시간 초과")
            if op == 3 and index + 1 == confirmations:
                # Only data after the last required arm ACK belongs to the
                # new session. Preserve it even when an older ACK is missing.
                self.starting = False
                self.running = True
                self.state = "waiting"
                self._last_poll = now()
                self.poll(cancelled)
            elif op == 2 or state.rumble_pending[op]:
                # A delayed positive response must not hide a queued
                # conflicting state. Keep ownership on any ambiguity.
                self._drain(cancelled)
            if now() >= deadline or self._ack != op:
                raise OSError("APEX 게임 진동 보고 전환을 확인할 수 없습니다.")
            self._sent_op = None

    def start(self, cancelled, verify):
        self._command(1, cancelled, verify)
        self._command(3, cancelled, verify)

    def stop_input(self):
        self.starting = self.running = False
        self.invalidate("stopping" if self.owed else "off")

    def disable(self, verify):
        if self.owed:
            self._command(2, lambda: False, verify)
            self.owed = False
            self._released = True
            self.state = "off"

    def poll(self, cancelled):
        if not self.running:
            raise RuntimeError("APEX game rumble reader stopped")
        self._drain(cancelled)
        now = self.timer.perf_counter()
        elapsed = now - self._last_poll
        self._last_poll = now
        # HIDAPI supplies no source timestamp. After a stall even an answer
        # just read may be old. Require new input after an empty queue.
        if not 0 <= elapsed <= _MAX_AGE:
            self.invalidate("resync")
        if self._sample is None:
            return None
        stamp, levels = self._sample
        if any(levels) and not 0 <= now - stamp <= _MAX_AGE:
            self.invalidate("expired")
            return None
        return levels

    def fresh(self):
        return (self._sample is not None
                and 0 <= self.timer.perf_counter() - self._sample[0] <= _MAX_AGE)
