"""Audio metadata for the stopped preview and the next explicit launch.

Workers receive ordinary values only. No Tk variables or audio streams cross
this boundary, and a preview never authorizes a capture or starts an output.
"""
from dataclasses import dataclass, replace
from threading import Thread
from typing import Callable

from audio_detection import Detection
from process_list import process_identity


def _lookup(detector, scope, source, pid):
    try:
        return detector(scope, source, pid)
    except (OSError, ValueError, RuntimeError):
        return Detection('', 2, 'fallback') if scope == 'process' else Detection('', None, 'unknown')


class AudioPreview:
    """At most one read-only scan. Coalesce changes and discard stale results."""
    def __init__(self, detector):
        self.detector = detector
        self.worker = None
        self.key = None
        self.result = None
        self._pending = None

    def invalidate(self):
        self.key = self.result = self._pending = None

    def poll(self, key):
        if self.key != key:
            self.invalidate()
            self.key = key
        if self.worker is not None:
            if self.worker.is_alive():
                return
            self.worker.join()
            self.worker = None
            if self._pending is not None:
                self.result = self._pending[0]
                self._pending = None
        if key is None or self.result is not None or self.detector is None:
            return
        scope, source, pid, identity = key
        # Each request owns a separate mailbox, even for A -> B -> A.
        box = self._pending = [Detection('', 2, 'fallback') if scope == 'process'
                               else Detection('', None, 'unknown')]
        detector = self.detector

        def read():
            box[0] = _lookup(detector, scope, source, pid)
            if pid and process_identity(pid) != identity:
                box[0] = Detection('', None, 'unknown')

        self.worker = Thread(target=read, name='audio-format-preview', daemon=True)
        try:
            self.worker.start()
        except RuntimeError:
            self.worker = self._pending = None
            self.result = box[0]


@dataclass(frozen=True)
class DefaultDeviceRequest:
    """Bind the current default by full name using the existing input guards.

    Studio's standalone auto path can switch to another device with signal.
    PyAudioWPatch matches default speakers by substring, e.g. TV / TV 2.
    Bridge already checks the exact default in both discovery and startup.
    """
    detector: Callable

    def prepare(self, settings):
        info = _lookup(self.detector, 'device', None, None)
        if not info.name or info.reason != 'default':
            raise ValueError('Windows 기본 재생 장치를 확인할 수 없습니다. 연결 설정에서 입력을 직접 선택하세요.')
        name = info.name + ' [Loopback]'
        if 'input_name' in settings:
            settings['input_name'] = name
        elif 'capture_name' in settings:
            settings['capture_name'] = name
        else:
            settings['capture'] = replace(settings['capture'], device_name=name)
        return info


@dataclass(frozen=True)
class GameChannelRequest:
    """Refresh the request after the old output has retired, before opening PCM."""
    detector: Callable
    pid: int
    identity: tuple

    def prepare(self, settings):
        info = _lookup(self.detector, 'process', None, self.pid)
        if process_identity(self.pid) != self.identity:
            raise ValueError('게임이 종료되었거나 바뀌었습니다. 목록을 새로고침하고 다시 선택하세요.')
        if info.channels not in (2, 6, 8):
            info = Detection('', 2, 'fallback')
        capture = settings.get('capture')
        if capture is None:
            target = settings['process_pid'], settings['expected_process']
        else:
            target = capture.process_pid, capture.expected_process
        if target != (self.pid, self.identity):
            raise ValueError('Game selection changed before channel detection')
        if capture is None:
            settings['process_channels'] = info.channels
        else:
            settings['capture'] = replace(capture, process_channels=info.channels)
        return info
