"""Read-only battery card. Wireless device reports come from validated owners.

No Tk callbacks, HID traffic or new polling loops on the output path. See
SOURCES.md for protocol sources and limitations.
"""
from dataclasses import dataclass
import queue
import threading
import time
import tkinter as tk

from localization import LANGUAGE
from ui_help import help_icon
from pad_theme import palette, themed


def _text(ko, en):
    return ko if LANGUAGE == 'ko' else en


@dataclass(frozen=True)
class Reading:
    label: str = '—'
    detail: str = _text('정보 없음', 'Unknown')
    level: int | None = None
    maximum: int = 4


def from_report(mode, value):
    """Interpret only the battery fields retained after device validation."""
    charging = _text('충전 중', 'Charging')
    using = _text('사용 중', 'On battery')
    if mode == 'ds5bridgelight' and isinstance(value, bytes) and len(value) == 2:
        percent, power = value
        if percent <= 100 and power <= 2:
            detail = (using, charging, _text('외부 전원', 'External power'))[power]
            return Reading(f'{percent}%', detail, percent, 100)
    if type(value) is int and 0 <= value <= 255:
        if mode in ('switch_haptics', 'switch_rotary'):
            cells = value >> 5
            if cells <= 4:
                detail = _text('시작 시 확인', 'At startup')
                if value & 16:
                    detail = _text('시작 시 충전 중', 'Charging at start')
                return Reading(f'{cells}/4', detail, cells)
        elif mode == 'apex6pro':
            level = value & 15
            if level <= 10:
                # Flydigi k6 chargingStatus is an enum, not a truth value.
                detail = {0: using, 1: charging, 2: _text('완충', 'Full')}.get(
                    value >> 4, _text('충전 상태 미확인', 'Power unknown'))
                return Reading(f'{level}/10', detail, level, 10)
    return Reading()


def studio_reading(monitor):
    if monitor.state != 'ready' or not monitor.value:
        detail = {'waiting': _text('조회 대기', 'Waiting'),
                  'multiple': _text('Studio 장치 선택', 'Select Studio'),
                  'disconnected': _text('연결 없음', 'Disconnected'),
                  'unavailable': _text('조회 실패', 'Read failed')}
        return Reading(detail=detail.get(monitor.state, Reading.detail))
    level = monitor.value['percent']
    state = monitor.value['state']
    detail = {0: _text('사용 중', 'In use'), 1: _text('충전 중', 'Charging'),
              2: _text('완충', 'Full'), 15: _text('충전 오류', 'Power error')}
    if state not in (0, 1, 2):
        return Reading(detail=detail.get(state, Reading.detail))
    stamp = time.strftime('%H:%M', time.localtime(monitor.sampled_at))
    return Reading(f'{level}%', f'{detail[state]} · {stamp}', level, 100)


def from_xinput(code, kind, level):
    # Microsoft's XINPUT_BATTERY_INFORMATION defines levels only for
    # BATTERY_TYPE_ALKALINE / NIMH. A dongle can report itself as wired.
    if code == 1167 or (code == 0 and kind == 0):
        return Reading(detail=_text('미연결', 'Offline'))
    if code != 0:
        return Reading(detail=_text('조회 실패', 'Read failed'))
    if kind == 1:
        return Reading(detail=_text('유선 보고', 'Wired'))
    if kind not in (2, 3) or level not in range(4):
        return Reading()
    labels = _text(('방전', '낮음', '보통', '가득'), ('Empty', 'Low', 'Medium', 'Full'))
    return Reading(labels[level], '', level, 3)


def _query_xinput(slot):
    import ctypes as ct
    if type(slot) is not int or slot not in range(4):
        raise ValueError('Invalid XInput slot')
    fn = ct.WinDLL('xinput1_4.dll', winmode=0x800).XInputGetBatteryInformation
    fn.argtypes = [ct.c_uint32, ct.c_ubyte, ct.POINTER(ct.c_ubyte)]
    fn.restype = ct.c_uint32
    data = (ct.c_ubyte * 2)()
    return from_xinput(fn(slot, 0, data), data[0], data[1])


def _read_once(read, slot, results):
    # Do not capture Tk, a session, an output handle or even the sampler.
    try:
        reading = read(slot)
    except Exception:
        reading = Reading(detail=_text('조회 실패', 'Read failed'))
    results.put(reading)


class XInputSampler:
    """One bounded-in-count reader. A timed-out system call cannot spawn retries."""
    interval = 300.
    timeout = 4.

    def __init__(self, read=_query_xinput, clock=time.monotonic):
        self.read, self.clock = read, clock
        self.worker = None
        self.target = self.result = None
        self.pending = False
        self.next_read = 0.
        self.value = None
        self.closed = False

    def invalidate(self):
        self.target = self.result = self.value = None
        self.pending = False
        self.next_read = 0.

    def close(self):
        self.closed = True
        self.invalidate()

    def poll(self, slot, generation, running, *, manual=False, enabled=True):
        if self.closed or type(slot) is not int or slot not in range(4):
            self.invalidate()
            return Reading()
        key = (slot, generation, running)
        if self.target != key:
            self.invalidate()
            self.target = key
        now = self.clock()
        if self.result is not None and now >= self.deadline:
            self.result = None
            self.value = Reading(detail=_text('응답 지연', 'Timeout'))
        if self.worker is not None and not self.worker.is_alive():
            self.worker = None
            if self.result is not None:
                sample = self.result.get_nowait()
                stamp = time.strftime('%H:%M')
                self.value = Reading(sample.label, sample.detail or stamp, sample.level, sample.maximum)
                self.result = None
        if manual and enabled and self.result is None:
            self.pending = True
        if enabled and (self.pending or (running and now >= self.next_read)) and self.worker is None:
            self.pending = False
            self.next_read = now + self.interval
            self.deadline = now + self.timeout
            self.result = queue.SimpleQueue()
            self.value = Reading(detail=_text('조회 중', 'Checking'))
            try:
                self.worker = threading.Thread(target=_read_once, args=(self.read, slot, self.result),
                                               name='XInput-battery', daemon=True)
                self.worker.start()
            except Exception:
                self.worker = self.result = None
                self.value = Reading(detail=_text('조회 실패', 'Read failed'))
        if self.value is not None:
            return self.value
        if self.worker is not None:
            return Reading(detail=_text('조회 대기', 'Waiting'))
        return Reading(detail=_text('직접 조회', 'Check'))


class BatteryDisplay:
    """The selected pad when idle, the actual output pad during a pending change."""

    def __init__(self, app, parent):
        self.app = app
        self.sampler = XInputSampler()
        self._previous = self._key = self._slot_trace = None
        self._next = 0.
        card = self.card = themed(tk.Frame(parent, highlightthickness=1, takefocus=True, padx=6, pady=8),
                                  bg='soft', highlightbackground='border', highlightcolor='accent')
        card.pack(fill='x')
        title = themed(tk.Frame(card), bg='soft')
        title.pack(fill='x')
        # Match the fixed-pixel dashboard labels even at 165 px compact width.
        header = themed(tk.Label(title, text=_text('패드 배터리', 'Battery'),
                                 font=('맑은 고딕', -14, 'bold'), padx=0), bg='soft', fg='fg')
        header.pack(side='left')
        help_icon(title, _text(
            '실행 중에는 실제 출력 중인 패드를 표시합니다. — 는 잔량을 알 수 없다는 뜻입니다.\n'
            'Studio와 XInput은 카드를 눌러 다시 조회합니다. XInput은 네 단계이며 유선으로 보고되는 동글은 잔량이 없습니다.\n'
            'Bridge 단독과 APEX 6 Pro는 장치 응답을, Switch는 시작할 때 받은 값만 표시합니다. 병용 시 Companion에서 확인하세요.',
            'The active pad takes priority. A dash means no reading.\n'
            'Click to refresh Studio or XInput. XInput has four levels. Wired reports have no level.\n'
            'Standalone Bridge and APEX 6 Pro use device checks. Switch shows its startup reading. In Companion mode check Companion.'))
        self.level = themed(tk.Label(title, font=('맑은 고딕', -16, 'bold'), padx=0), bg='soft')
        self.level.pack(side='right')
        row = themed(tk.Frame(card), bg='soft')
        row.pack(fill='x', pady=(6, 0))
        self.icon = themed(tk.Canvas(row, width=34, height=18, bd=0, highlightthickness=0), bg='soft')
        self.icon.pack(side='left', padx=(1, 3))
        self.detail = themed(tk.Label(row, font=('맑은 고딕', -12), padx=0), bg='soft', fg='muted')
        self.detail.pack(side='left')
        for widget in (card, title, header, self.level, row, self.icon, self.detail):
            widget.bind('<Button-1>', self._request)
        card.bind('<Return>', self._request)
        card.bind('<space>', self._request)
        self._bind_slot()

    def _bind_slot(self):
        if self._slot_trace is None and getattr(self.app, 'xinput_panel', None) is not None:
            slot = self.app.xinput_panel.variables['slot']
            self._slot_trace = slot, slot.trace_add('write', self._slot_changed)

    def close(self):
        self.sampler.close()
        if self._slot_trace is not None:
            slot, token = self._slot_trace
            slot.trace_remove('write', token)
            self._slot_trace = None

    def _slot_changed(self, *_):
        if self._key is not None and self._key[0] == 'xinputlight' and self._key[2] != 'running':
            # Invalidate even when two edits return to the same value in one UI turn.
            self.sampler.invalidate()
            self._next = 0.

    def _request(self, event):
        state = self.app.coordinator.snapshot()
        if not self.sampler.closed and not self.app._close_requested and self.app._auto_tasks:
            if (state.active or state.selected) == 'ds5light':
                self.app.battery.refresh()
            self.refresh(state, manual=True)
        return 'break'

    def refresh(self, state, *, manual=False):
        if self.sampler.closed:
            return
        if self.app._close_requested or self.app.closing:
            self.sampler.invalidate()
            return
        self._bind_slot()
        mode = state.active or state.selected
        key = (mode, state.generation, state.phase, state.selected, self._companion(mode))
        now = time.monotonic()
        if self._key == key and now < self._next and not manual:
            return
        self._next = now + .25
        if key != self._key:
            if self._key is None or self._key[:3] != key[:3]:
                self.sampler.invalidate()
            self._key = key
            cursor = 'hand2' if mode in ('xinputlight', 'ds5light') else ''
            self.card.configure(cursor=cursor)
        try:
            sample = self._sample(state, mode, manual)
        except Exception:
            # An optional status read must not abort playback or the stop path.
            sample = Reading()
        if state.active and state.active != state.selected:
            sample = Reading(sample.label, _text('실행 중 패드', 'Active pad'), sample.level, sample.maximum)
        if sample == self._previous:
            return
        self._previous = sample
        self.redraw()

    def redraw(self):
        sample = self._previous
        if sample is None:
            return
        p = palette(self.card)
        color = p.muted if sample.level is None else p.bad if sample.level * 4 <= sample.maximum else p.good
        self.level.configure(text=sample.label, fg=color)
        self.detail.configure(text=sample.detail)
        icon = self.icon
        icon.delete('all')
        icon.create_rectangle(1, 2, 30, 16, outline=color, width=1)
        icon.create_rectangle(31, 7, 33, 11, outline=color, fill=color)
        if sample.level is None:
            icon.create_text(16, 9, text='–', fill=color)
        elif sample.level:
            icon.create_rectangle(4, 5, 4 + max(1, round(23 * sample.level / sample.maximum)), 13,
                                  outline='', fill=color)

    def _companion(self, mode):
        return (mode == 'ds5bridgelight'
                and getattr(getattr(self.app, 'bridge_panel', None), 'companion', False) is True)

    def _sample(self, state, mode, manual):
        if state.phase not in ('running', 'stopped', 'error'):
            return Reading(detail=_text('전환 대기', 'Waiting'))
        if mode == 'ds5light':
            return studio_reading(self.app.battery)
        if self._companion(mode):
            return Reading(detail=_text('Companion에서 확인', 'See Companion'))
        source = self.app.coordinator.battery_source(mode, state.generation) if state.active else None
        if mode == 'xinputlight':
            variable = self.app.xinput_panel.variables['slot']
            slot = source if state.active else int(variable.get())
            if type(slot) is not int or slot not in range(4):
                self.sampler.invalidate()
                return Reading()
            sample = self.sampler.poll(slot, state.generation, bool(state.active), manual=manual,
                                       enabled=self.app._auto_tasks and self.app.root.state() != 'iconic')
            return Reading(sample.label, _text('슬롯 ', 'Slot ') + f'{slot} · {sample.detail}',
                           sample.level, sample.maximum)
        if not state.active:
            return Reading(detail=_text('시작 후 확인', 'After start'))
        return from_report(mode, source)
