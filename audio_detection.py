"""Read-only hints for whole-device input and process capture requests.

No capture is opened here. A Windows mix format or session channel count
cannot establish the game's original speaker layout.
"""
from dataclasses import dataclass

from windows_audio import detection_snapshot


@dataclass(frozen=True)
class Detection:
    name: str
    channels: int | None
    reason: str
    mask: int | None = None


_UNKNOWN = Detection('', None, 'unknown')
_STEREO = Detection('', 2, 'fallback')


def _mix(row, reason, *, process):
    """Report the device as observed, or derive a supported helper request."""
    name = row.get('name') or ''
    count = row.get('mix_channels')
    mask = row.get('channel_mask')
    if type(count) is not int or count <= 0:
        return _UNKNOWN
    if process:
        if count == 1:
            count = 2
        elif count == 6:
            if mask not in (0x3f, 0x60f):
                return _UNKNOWN
        elif count == 8:
            if mask != 0x63f:
                return _UNKNOWN
        elif count != 2:
            return _UNKNOWN
    return Detection(name, count, reason, mask)


def detect_audio(scope, source, pid=None):
    """Run on a worker. Only 'device' may use the named loopback selection."""
    process = scope == 'process'
    if not process and scope != 'device':
        raise ValueError('Unknown capture scope')
    target = pid if process and type(pid) is int and 0 < pid <= 0xffffffff else None
    try:
        snapshot = detection_snapshot(target)
    except OSError:
        return _STEREO if process else _UNKNOWN
    rows = snapshot['endpoints']
    complete = snapshot['complete']
    if not process and source is not None:
        # Never match by substring, or substitute the default on failure.
        matches = [row for row in rows if row['name'] and row['name'] + ' [Loopback]' == source]
        if not complete or len(matches) != 1:
            return _UNKNOWN
        return _mix(matches[0], 'explicit', process=False)

    if target is not None and complete:
        active = [row for row in rows if row.get('target_sessions')]
        if len(active) == 1:
            row = active[0]
            sessions = row['target_sessions']
            if len(sessions) == 1 and sessions[0] in (1, 2, 6, 8):
                # GetChannelCount exposes no mask. The process helper requests
                # its own standard mask, independent of the speaker mix format.
                return Detection(row['name'], max(2, sessions[0]), 'session')
            device = _mix(row, 'game_device', process=True)
            if device.channels is not None:
                return device

    default_id = snapshot.get('default_id')
    matches = [row for row in rows if default_id and row['id'] == default_id]
    if len(matches) == 1:
        device = _mix(matches[0], 'default', process=process)
        if device.channels is not None:
            return device
    return _STEREO if process else _UNKNOWN
