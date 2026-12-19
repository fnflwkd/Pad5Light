"""Read-only Bridge discovery. One worker owns all partial resources until close."""
from collections import Counter, deque
from copy import deepcopy
from dataclasses import dataclass, field
import re
import threading
import time

import pyaudiowpatch as pa

from bridge_audio_transport import (_read_endpoints, _render_rows, validate_render_selection,
                                    endpoint_snapshot, require_bridge_format, verify_default_loopback)
from bridge_control import BridgeControlObserver, interface_paths, hid_container
from bridge_sessions import check_audio_sessions


# DS5 Bridge 2.0.1, src/usb_descriptors.c and src/host_bridge.h.
# A USB presentation is not proof of a physical controller or unit.
HOST_MODES = {'054c:0ce6': 'DS', '054c:0df2': 'DSE', '054c:09cc': 'DS4', '1209:db05': 'Xbox'}


def bridge_host_mode(path):
    # Only paths enumerated under the Bridge interface GUID are used.
    match = re.search(r'(?:^|[#\\])vid_([0-9a-f]{4})&pid_([0-9a-f]{4})(?:&rev_[0-9a-f]{4})?&mi_05[#\\]',
                      path, re.I)
    return HOST_MODES.get(':'.join(match.groups()).lower()) if match else None


@dataclass(frozen=True)
class BridgeAudioInspection:
    """Volatile Windows binding only. No reports, pad identity or DSP state."""
    endpoint_id: str
    container_id: str
    path: str = field(repr=False)

    @property
    def host_mode(self):
        return bridge_host_mode(self.path)

    def verify(self, paths, container):
        # Only Config Manager interface/property queries. Never open the path.
        matches = [p for p in paths() if (container(p) or '').lower() == self.container_id.lower()]
        if not self.host_mode or matches != [self.path]:
            raise OSError('Bridge USB 모드·연결이 변경되었거나 인터페이스가 없거나 중복됩니다. '
                          '정리 후 패드가 준비되면 다시 찾기를 누르세요.')


class BridgeAutoScan:
    """Idle Companion only. Observe the official USB paths, never open a device.

    The UI consumes samples and decides whether to run normal discovery. The
    daemon only owns a read-only path query and its private mailbox. An old
    query cannot publish into a new selection, session or explicit scan.
    """
    interval = .65
    retry_delays = (1., 2., 4., 6.)

    def __init__(self):
        self._thread = self._reader = self._cancel = None
        self._retry = 0
        self._due = None
        self._settling = False

    @staticmethod
    def _observe(reader, cancel, mailbox, interval):
        while not cancel.is_set():
            try:
                sample = tuple(sorted(reader()))
            except Exception:
                sample = None
            mailbox.append(sample)
            if cancel.wait(interval):
                return

    def pause(self):
        if self._cancel is not None:
            self._cancel.set()

    def cancel_pending(self):
        self.pause()
        self._due = None
        self._settling = False
        self._retry = 0

    def reset(self):
        self.cancel_pending()
        self._reader = None

    def scanned(self, job, *, manual, automatic):
        self.pause()
        self._reader = job._paths
        self._known = job.interfaces
        self._settling = False
        self._due = None
        if not automatic:
            self._retry = 0
        # The control interface often arrives before the Windows speaker.
        # Do not retry identity, session, self-capture or cleanup failures.
        if not manual and job.audio_pending and self._retry < len(self.retry_delays):
            self._due = time.monotonic() + self.retry_delays[self._retry]
            self._retry += 1

    def poll(self):
        if self._reader is None:
            return
        if self._thread is None or not self._thread.is_alive():
            self._cancel = threading.Event()
            self._mailbox = deque(maxlen=1)
            self._thread = threading.Thread(target=self._observe, name='bridge-presence', daemon=True,
                args=(self._reader, self._cancel, self._mailbox, self.interval))
            try:
                self._thread.start()
            except RuntimeError:
                self.reset()
                return 'unavailable'
            return
        if self._cancel.is_set() or not self._mailbox:
            return
        paths = self._mailbox.pop()
        if paths != self._known:
            self._known = paths
            self._retry = 0
            self._due = None
            self._settling = bool(paths)
            return 'unavailable' if paths is None else 'changed'
        if paths and (self._settling or self._due is not None and time.monotonic() >= self._due):
            # Two consistent observations. The scan still validates the
            # actual current paths and the binding after opening PortAudio.
            self._settling = False
            self._due = None
            return 'rescan'


class BridgeDiscovery:
    """One scan, with cancellable publication and explicit cleanup retries.

    No Tk objects cross the thread boundary. A saved/manual selection restricts
    the control probe even when there are several Bridge interfaces.
    """
    def __init__(self, *, companion=False, mode_targets=None, client_factory=pa.PyAudio, reader=endpoint_snapshot,
                 paths=interface_paths, container=hid_container,
                 observer_factory=BridgeControlObserver, session_check=check_audio_sessions):
        if type(companion) is not bool:
            raise ValueError('Bridge companion mode must be a boolean')
        self.companion = companion
        # Only automatic UI searches supply this map. A manual choice always
        # pins the exact row and must never redirect to another device.
        self._mode_targets = deepcopy(mode_targets)
        self.proposed = False
        self.interfaces = None
        self.audio_pending = False
        self._client_factory, self._reader = client_factory, reader
        self._paths, self._container = paths, container
        self._observer_factory, self._session_check = observer_factory, session_check
        self.client = self.observer = self.thread = None
        self.cancelled = threading.Event()
        self.rows = []
        self.target = self.inspection = None
        self.error = self.cleanup_error = ''

    def begin(self, selected, capture, *, cleanup_only=False):
        if self.thread is not None and self.thread.is_alive():
            raise RuntimeError('Bridge 조회 중입니다.')
        if not cleanup_only and (self.client is not None or self.observer is not None or self.thread is not None):
            raise RuntimeError('Bridge 조회 자원 정리가 필요합니다.')
        self.thread = threading.Thread(target=self.run, args=(deepcopy(selected), capture, cleanup_only),
                                       name='bridge-inspect', daemon=True)
        try:
            self.thread.start()
        except Exception:
            self.thread = None
            raise

    def _check(self):
        if self.cancelled.is_set():
            raise RuntimeError('Bridge 조회 취소')

    def run(self, selected, capture, cleanup_only=False):
        try:
            if not cleanup_only:
                self._scan(selected, capture)
        except Exception as exc:
            self.error = str(exc) or 'Bridge 조회 실패'
        finally:
            errors = []
            if self.observer is not None:
                try:
                    if self.observer.close() is not True:
                        raise OSError('Bridge 제어 연결 정리 미확인')
                    self.observer = None
                except Exception as exc:
                    errors.append(str(exc) or 'WinUSB')
            if self.client is not None:
                try:
                    self.client.terminate()
                    self.client = None
                except Exception as exc:
                    errors.append(str(exc) or 'PortAudio')
            self.cleanup_error = ' · '.join(errors)
            if errors or self.cancelled.is_set() or cleanup_only:
                self.target = self.inspection = None

    def _scan(self, selected, capture):
        self._check()
        if self.companion and selected and 'bridge_id' in selected:
            raise ValueError('병용 출력은 단독 모드의 패드 확인값을 사용할 수 없습니다. 다시 선택하세요.')
        paths = list(self._paths())
        self.interfaces = tuple(sorted(paths))
        ids = [(self._container(p) or '').lower() for p in paths]
        if not ids:
            if selected:
                raise ValueError('저장한 DS5 Bridge가 없습니다. 연결을 확인한 후 다시 찾으세요.')
            raise ValueError('DS5 Bridge가 없습니다. Kitsune 전용 펌웨어와 일반 USB 패드는 지원하지 않습니다.')
        modes = [bridge_host_mode(p) for p in paths] if self.companion else []
        if self.companion and not any(modes):
            if any('vid_1209&pid_db08' in p.lower() for p in paths):
                raise ValueError('Bridge 관리 전용 연결입니다. 패드가 연결되고 Companion에서 준비되면 다시 찾으세요.')
            raise ValueError('Bridge USB 모드를 확인할 수 없습니다. DS·DSE·DS4·Xbox 연결 후 다시 찾으세요.')
        counts = Counter(ids)
        self._check()
        self.audio_pending = self.companion and len(paths) == 1
        endpoints = _read_endpoints(self._reader)
        self.client = self._client_factory()
        devices = _render_rows(self.client, endpoints)
        for row in devices:
            try:
                candidate = validate_render_selection(row)
            except ValueError:
                continue
            key = candidate['container_id'].lower()
            if counts[key] == 1 and (not self.companion or modes[ids.index(key)]):
                self.rows.append(candidate)
        self._check()
        if self.companion and not self.rows:
            mode = modes[0] if len(modes) == 1 else 'USB'
            raise ValueError(f'Bridge {mode} 오디오 출력을 찾지 못했습니다. 패드 준비와 Windows의 해당 모드 '
                             '스피커 활성화·4채널 48 kHz·중복 이름을 확인한 뒤 다시 찾으세요.')
        self.audio_pending = False
        if self.companion and self._mode_targets is not None and len(paths) == len(self.rows) == 1:
            # A mode change detaches USB. Neither container nor endpoint is
            # necessarily stable. Never claim a new row is the original pad.
            pin = self._mode_targets.get(modes[0])
            if pin is not None:
                selected = pin
            elif selected and any(self.rows[0].get(k) != v for k, v in selected.items()):
                self.proposed = True
                selected = None
        if selected:
            matches = [r for r in self.rows if all(r.get(k) == v for k, v in selected.items()
                                                   if k != 'bridge_id')]
            if len(matches) != 1:
                if self.companion:
                    raise ValueError('저장한 Bridge와 일치하지 않습니다. 모드와 장치를 확인한 뒤 출력 목록에서 직접 선택하세요.')
                raise ValueError('저장한 장치가 없거나 연결·이름·형식이 달라졌습니다. 출력 장치를 다시 선택하세요.')
            target = matches[0]
        elif not self.rows:
            raise ValueError('DS5 Bridge와 일치하는 출력이 없습니다. 중복 이름과 4채널 48 kHz 형식을 확인하세요.')
        elif len(self.rows) != 1 or len(ids) != 1:
            raise ValueError('Bridge 후보가 여러 개이거나 신원이 불분명합니다. 출력 장치를 직접 선택하세요.')
        else:
            target = self.rows[0]
        if sum(r['endpoint_id'] == target['endpoint_id'] for r in self.rows) != 1:
            raise ValueError('출력 장치가 중복됩니다. 연결을 확인하고 다시 찾으세요.')
        if capture is not None:
            # Use the same loopback choice as LiveBridgeCaptureEngine. An
            # unresolved default must never hide a possible feedback path.
            try:
                index = self.client.get_default_wasapi_loopback()['index'] if not capture else None
            except (LookupError, ValueError, OSError) as exc:
                raise ValueError('기본 재생 장치의 입력을 확인할 수 없습니다. 입력을 직접 선택하세요.') from exc
            inputs = [d for d in devices if d.get('isLoopbackDevice') and d.get('maxInputChannels', 0) > 0
                      and (d['name'] == capture if capture else d['index'] == index)]
            if len(inputs) != 1 or not inputs[0].get('endpoint_id'):
                raise ValueError('오디오 입력이 없거나 이름이 겹칩니다. 입력을 선택하고 다시 찾으세요.')
            if inputs[0]['endpoint_id'] == target['endpoint_id']:
                raise ValueError('Bridge를 다시 캡처할 수 없습니다. 입력을 다른 재생 장치로 바꾸고 다시 찾으세요.')
            if not capture:
                verify_default_loopback(self.client, inputs[0])
        self.audio_pending = self.companion and len(paths) == 1
        require_bridge_format(self.client, target.get('index'))
        self.audio_pending = False
        self._check()
        if self.companion:
            # Re-read the association after enumeration. The same official
            # Bridge interface must still be present for this endpoint.
            inspection = BridgeAudioInspection(target['endpoint_id'], target['container_id'],
                                               paths[ids.index(target['container_id'].lower())])
            self._session_check(target['endpoint_id'], rendering=False)
            self._check()
            inspection.verify(self._paths, self._container)
            self._check()
            self.inspection = inspection
            self.target = target.copy()
            return
        self.observer = self._observer_factory(target['container_id'])
        current = self.observer.open()
        self._check()
        if selected and selected.get('bridge_id', current.pair_id) != current.pair_id:
            raise ValueError('저장한 동글 또는 DualSense가 바뀌었습니다. 확인 후 목록에서 다시 선택하세요.')
        self._session_check(target['endpoint_id'], rendering=False)
        self._check()
        self.inspection = self.observer.inspect_start()
        self.target = dict(target, bridge_id=current.pair_id)
