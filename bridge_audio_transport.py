"""Studio-style Windows audio transport for already generated Bridge PCM.

This module owns only host PortAudio/WASAPI resources. It sends four-channel
48 kHz PCM16 and never changes firmware settings, claims a device-side lease,
or reports firmware-buffer/actuator acknowledgement. Bridge protocol/physical
identity preflight belongs to the caller; four-channel audio alone is not proof
that an endpoint is a Bridge. Constructors perform no device enumeration or I/O.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
import threading

import pyaudiowpatch as pa
from bridge_sessions import check_audio_sessions

from windows_audio import attach_endpoint_ids, snapshot as endpoint_snapshot


RATE = 48000
CHANNELS = 4
FRAME_BYTES = CHANNELS * 2
FRAMES_PER_BUFFER = 480  # The existing DS5Light PortAudio block size.
CHANNEL_MASK = 0x33  # FL, FR, BL, BR; rear channels carry haptic waveform.
_IDENTITY_FIELDS = ('endpoint_id', 'container_id', 'name', 'mix_channels',
                    'mix_rate', 'channel_mask')


class BridgeRenderChanged(OSError):
    """The explicitly selected render endpoint is absent or changed."""


class BridgeRenderCancelled(RuntimeError):
    pass


def require_bridge_format(client, index):
    supported = False
    if type(index) is int and index >= 0:
        try:
            supported = client.is_format_supported(RATE, output_device=index,
                                                   output_channels=CHANNELS, output_format=pa.paInt16)
        except (ValueError, OSError):
            pass  # PortAudio may raise instead of returning False.
    if supported is not True:
        raise BridgeRenderChanged('Bridge 4채널 48 kHz PCM16 출력 형식을 확인하세요.')


def verify_default_loopback(client, row):
    # PyAudioWPatch finds a default analogue using substring matching.
    try:
        name = client.get_default_wasapi_device(d_out=True)['name']
    except (LookupError, OSError, ValueError) as exc:
        raise ValueError('Windows 기본 재생 장치가 없습니다. 입력을 직접 선택하세요.') from exc
    if not name or name != row['name'].removesuffix(' [Loopback]'):
        raise ValueError('Windows 기본 재생 장치 이름이 모호합니다. 입력을 직접 선택하세요.')


def validate_render_selection(value):
    """Validate an explicit audio selection, not a Bridge firmware capability."""
    if not isinstance(value, dict):
        raise ValueError('Bridge 출력 장치를 명시적으로 선택하세요.')
    result = deepcopy(value)
    for key in ('endpoint_id', 'container_id', 'name'):
        if type(result.get(key)) is not str or not result[key].strip():
            raise ValueError('Bridge render selection requires ' + key)
    if result['container_id'].strip('{}-0') == '':
        raise ValueError('Bridge render container identity is unknown')
    for key, expected in (('mix_channels', CHANNELS), ('mix_rate', RATE),
                          ('channel_mask', CHANNEL_MASK), ('maxOutputChannels', CHANNELS)):
        if type(result.get(key)) is not int or result[key] != expected:
            raise ValueError(f'Bridge render requires {key}={expected}')
    if result.get('isLoopbackDevice'):
        raise ValueError('A loopback input is not a Bridge render output')
    return result


def _read_endpoints(reader):
    value = reader(False)
    if not isinstance(value, dict) or value.get('complete') is not True:
        raise BridgeRenderChanged('Core Audio 출력 목록 확인이 불완전합니다. 다시 조회하세요.')
    endpoints = value.get('endpoints')
    if not isinstance(endpoints, list):
        raise BridgeRenderChanged('Core Audio endpoint 목록이 없습니다.')
    return endpoints


def _render_rows(client, endpoints):
    api = client.get_host_api_info_by_type(pa.paWASAPI)['index']
    rows = [dict(row) for row in client.get_device_info_generator() if row.get('hostApi') == api]
    # Existing mapper deliberately refuses duplicate endpoint names or duplicate
    # PortAudio peers. This is conservative name correlation, not a direct
    # PaWasapi_GetIMMDevice interface that this Python binding does not expose.
    for row in rows:
        for key in ('endpoint_id', 'container_id', 'mix_channels', 'mix_rate', 'channel_mask'):
            row.pop(key, None)
    return attach_endpoint_ids(rows, endpoints=endpoints)


def _close_enumerator(client):
    try:
        client.terminate()
    except Exception:
        # Reuse DS5Light's retained PortAudio cleanup registry. GUI enumeration
        # failure must not strand an unowned host or bypass its shutdown barrier.
        from audio import _CLEANUP_LOCK, _PENDING
        with _CLEANUP_LOCK:
            _PENDING.add(client)
        raise


def list_bridge_render_devices(*, client_factory=None, endpoint_reader=None):
    """List strict audio candidates; never open a stream or choose a default.

    Call from a worker. The caller must still associate the selected container
    with an actual Bridge control/identity observation before enabling output.
    """
    from audio import recover_pending
    recover_pending()
    reader = endpoint_reader or endpoint_snapshot
    endpoints = _read_endpoints(reader)
    client = (client_factory or pa.PyAudio)()
    try:
        result = []
        for row in _render_rows(client, endpoints):
            try:
                result.append(validate_render_selection(row))
            except ValueError:
                continue
        return result
    finally:
        _close_enumerator(client)


@dataclass(frozen=True)
class BridgeRenderStatus:
    phase: str = 'stopped'
    error: str = ''
    cleanup_error: str = ''
    cleanup_pending: bool = False
    host_closed: bool = True
    stop_warning: str = ''
    frames_written: int = 0
    firmware_queue_flushed: None = None
    physical_zero_confirmed: None = None


class BridgeAudioTransport:
    """One-shot, serial host renderer, with retained close/terminate failures.

    open/write/close belong to the PCM worker. The owned binding monitor may
    query check_binding without touching stream handles. request_stop only
    latches memory state and is safe while an operation is blocked. An accepted
    blocking write may return after cancellation; no subsequent write can start.
    close then confirms host resource release, not a firmware/physical zero.
    """
    def __init__(self, expected_device, *, source_endpoint_id=None,
                 cancellation=None, client_factory=None, endpoint_reader=None,
                 endpoint_snapshot=None, session_check=None):
        self.expected_device = validate_render_selection(expected_device)
        if source_endpoint_id is not None and (type(source_endpoint_id) is not str or not source_endpoint_id):
            raise ValueError('Source endpoint identity must be nonempty text')
        if source_endpoint_id == self.expected_device['endpoint_id']:
            raise ValueError('Bridge 출력 endpoint의 자기 캡처를 허용하지 않습니다.')
        if cancellation is not None and not callable(getattr(cancellation, 'is_set', None)):
            raise TypeError('cancellation must expose is_set()')
        if endpoint_reader is not None and endpoint_snapshot is not None:
            raise ValueError('Specify one endpoint snapshot provider')
        self._endpoint_reader = endpoint_reader or endpoint_snapshot or globals()['endpoint_snapshot']
        self._client_factory = client_factory or pa.PyAudio
        self._session_check = session_check or check_audio_sessions
        self._external_cancel = cancellation
        self._cancelled = threading.Event()
        self._operation = threading.RLock()
        self._state_lock = threading.Lock()
        self._client = self._stream = None
        self._loopback_source = None
        self._opened = False
        self._state = BridgeRenderStatus()

    def _set(self, **values):
        with self._state_lock:
            self._state = replace(self._state, **values)

    def snapshot(self):
        with self._state_lock:
            return self._state

    def _check_cancelled(self):
        if self._cancelled.is_set() or (self._external_cancel is not None and self._external_cancel.is_set()):
            raise BridgeRenderCancelled('Bridge audio output cancelled')

    def request_stop(self):
        self._cancelled.set()
        self._set(phase='stopping' if self.snapshot().cleanup_pending else 'stopped')

    def watch_loopback(self, source):
        """Bind the opened input before the session starts its monitor."""
        if self._opened or self._client is not None:
            raise RuntimeError('Cannot replace the input of a live Bridge session')
        if not source.get('endpoint_id') or source['endpoint_id'] == self.expected_device['endpoint_id']:
            raise ValueError('Bridge를 다시 캡처할 수 없습니다. 다른 재생 장치를 입력으로 선택하세요.')
        self._loopback_source = dict(id=source['endpoint_id'])
        for key in ('container_id', 'mix_channels', 'mix_rate', 'channel_mask'):
            if source.get(key) is not None:
                self._loopback_source[key] = source[key]

    def check_binding(self):
        """Read-only check of the exact active Core Audio endpoint and format."""
        # This query owns no stream/client handles. The binding monitor may run
        # it concurrently; holding the stream lock here would stall PCM writes.
        self._check_cancelled()
        expected = self.expected_device
        endpoints = _read_endpoints(self._endpoint_reader)
        source = self._loopback_source
        if source is not None:
            inputs = [row for row in endpoints if row.get('id') == source['id']]
            if len(inputs) != 1 or any(inputs[0].get(k) != v for k, v in source.items()):
                raise BridgeRenderChanged('루프백 입력 장치가 없거나 연결·형식이 변경됐습니다.')
        matches = [row for row in endpoints if row.get('id') == expected['endpoint_id']]
        if len(matches) != 1:
            raise BridgeRenderChanged('선택한 Bridge 출력 endpoint가 없거나 중복됩니다. 다시 선택하세요.')
        actual = dict(matches[0], endpoint_id=matches[0]['id'])
        if any(actual.get(key) != expected[key] for key in _IDENTITY_FIELDS):
            raise BridgeRenderChanged('선택한 Bridge 출력 장치·연결·형식이 변경됐습니다. 다시 확인하세요.')
        if self._stream is not None:
            self._session_check(expected['endpoint_id'], rendering=True)
        self._check_cancelled()
        return deepcopy(expected)

    def open(self):
        with self._operation:
            self._check_cancelled()
            if self._opened or self._client is not None or self._stream is not None:
                raise RuntimeError('Bridge render is already open or cleanup is pending')
            self._set(phase='starting', error='', cleanup_error='', stop_warning='')
            try:
                from audio import recover_pending
                recover_pending()
                self.check_binding()
                self._check_cancelled()
                self._client = self._client_factory()
                self._set(cleanup_pending=True, host_closed=False)
                endpoints = _read_endpoints(self._endpoint_reader)
                rows = _render_rows(self._client, endpoints)
                matches = [row for row in rows if row.get('endpoint_id') == self.expected_device['endpoint_id']
                           and not row.get('isLoopbackDevice') and row.get('maxOutputChannels') == CHANNELS]
                if len(matches) != 1:
                    raise BridgeRenderChanged('선택한 Bridge WASAPI 출력이 없거나 이름 대응이 모호합니다.')
                actual = validate_render_selection(matches[0])
                if any(actual[key] != self.expected_device[key] for key in _IDENTITY_FIELDS):
                    raise BridgeRenderChanged('Bridge 출력 선택 이후 장치 또는 형식이 변경됐습니다.')
                index = actual.get('index')
                if type(index) is not int or index < 0:
                    raise BridgeRenderChanged('Bridge WASAPI 출력 index가 유효하지 않습니다.')
                self._check_cancelled()
                require_bridge_format(self._client, index)
                self._check_cancelled()
                self._session_check(self.expected_device['endpoint_id'], rendering=False)
                self._check_cancelled()
                self._stream = self._client.open(format=pa.paInt16, channels=CHANNELS, rate=RATE,
                                                 frames_per_buffer=FRAMES_PER_BUFFER,
                                                 output=True, output_device_index=index)
                self._check_cancelled()
                self.check_binding()
                self._opened = True
                self._set(phase='running')
                return self
            except BaseException as exc:
                self._set(error=f'{type(exc).__name__}: {exc}')
                self.request_stop()
                # The owning adapter performs one cleanup attempt. Retain all
                # partial resources so a stop/close failure cannot be hidden
                # by a second automatic retry in the same failed start.
                raise

    def write(self, pcm, *, before_write=None):
        if type(pcm) is not bytes or not pcm or len(pcm) % FRAME_BYTES:
            raise ValueError('Bridge output must be nonempty aligned four-channel PCM16 bytes')
        with self._operation:
            self._check_cancelled()
            if not self._opened or self._stream is None:
                raise RuntimeError('Bridge render is not open')
            if before_write is not None:
                before_write()
            self._check_cancelled()
            try:
                self._stream.write(pcm, exception_on_underflow=False)
            except BaseException as exc:
                self._set(error=f'{type(exc).__name__}: {exc}')
                self.request_stop()
                raise
            frames = len(pcm) // FRAME_BYTES
            self._set(frames_written=self.snapshot().frames_written + frames)
            return frames

    def _close_locked(self):
        errors = []
        if self._stream is not None:
            try:
                self._stream.stop_stream()
            except Exception as exc:
                # Continue releasing host resources, but report this attempt
                # as failed. Only a later explicit close may acknowledge that
                # all resources were released and retire the cleanup debt.
                self._set(stop_warning=f'{type(exc).__name__}: {exc}')
                errors.append('Stream stop: ' + str(exc))
            try:
                self._stream.close()
            except Exception as exc:
                errors.append('Stream close: ' + str(exc))
            else:
                self._stream = None
                self._opened = False
        if self._stream is None and self._client is not None:
            try:
                self._client.terminate()
            except Exception as exc:
                errors.append('PortAudio terminate: ' + str(exc))
            else:
                self._client = None
        host_pending = self._stream is not None or self._client is not None
        pending = host_pending or bool(errors)
        self._set(phase='cleanup_failed' if pending else 'stopped', cleanup_error='\n'.join(errors),
                  cleanup_pending=pending, host_closed=not host_pending)
        return not pending

    def close(self):
        self.request_stop()
        with self._operation:
            return self._close_locked()
