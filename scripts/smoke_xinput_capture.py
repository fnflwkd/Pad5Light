"""Bounded real Windows capture check. Never opens a vibration output or saves PCM."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from xinput_capture import list_loopback_devices, CaptureConfig, CaptureSession, process_capture_supported
from xinput_output import XInputBackend

REPORT_PATH = ROOT / 'reports/xinput-build/capture-smoke.json'


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _write_report(path, report):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def run_capture_smoke(path=REPORT_PATH, *, duration=2., clock=time.perf_counter, pause=time.sleep):
    """Record fresh evidence even when enumeration, startup, reading or close fails.

    The capture interval is two seconds by default; device open/close time is
    separate. An endpoint that returns no packets is inconclusive, not a pass.
    The clock must share CapturePacket's perf_counter/QPC epoch.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='running', passed=False, started_utc=_utc(), completed_utc=None,
                  slots=[], process_supported=None, loopback_count=0,
                  xinput_setstate_called=False, pcm_recorded=False,
                  opened=False, closed=False, packets=0, frames=0, max_packet_age_ms=0.,
                  capture_error=None, capture_error_stage=None, cleanup_error=None)
    # Invalidate earlier successful evidence before calling any device API.
    _write_report(path, report)
    session = None
    phase = 'enumeration'
    interrupted = False
    try:
        rows = list_loopback_devices()
        report['loopback_count'] = len(rows)
        report['process_supported'] = process_capture_supported()
        phase = 'xinput_discovery'
        report['slots'] = XInputBackend().connected_slots()
        if not rows:
            raise RuntimeError('No loopback endpoint available')
        phase = 'open'
        selected = next((row for row in rows if row.get('is_default')), rows[0])
        session = CaptureSession(CaptureConfig(device_index=int(selected['index']), expected_device=selected))
        session.open()
        report['opened'] = True
        phase = 'read'
        end = clock() + duration
        while clock() < end:
            packet = session.read()
            if packet is None:
                pause(.002)
                continue
            age = clock() - packet.captured_at
            if (packet.sample_rate != 48000 or packet.channels != 2 or not packet.pcm
                    or len(packet.pcm) % 4 or not math.isfinite(age) or age < 0):
                raise ValueError('Invalid capture packet format or timestamp')
            report['packets'] += 1
            report['frames'] += len(packet.pcm) // 4
            report['max_packet_age_ms'] = max(report['max_packet_age_ms'], age * 1000)
    except (Exception, KeyboardInterrupt) as exc:
        interrupted = isinstance(exc, KeyboardInterrupt)
        report['capture_error'] = f'{type(exc).__name__}: {exc}'
        report['capture_error_stage'] = phase
    finally:
        if session is not None:
            try:
                session.close()
                if not session.closed:
                    raise RuntimeError('Capture close returned without confirming closure')
                report['closed'] = True
            except (Exception, KeyboardInterrupt) as exc:
                interrupted |= isinstance(exc, KeyboardInterrupt)
                report['cleanup_error'] = f'{type(exc).__name__}: {exc}'
        if interrupted:
            report['status'] = 'interrupted'
        elif report['capture_error'] or report['cleanup_error']:
            report['status'] = 'failed'
        elif not report['packets']:
            report['status'] = 'inconclusive'
            report['reason'] = 'Capture opened and closed, but no PCM packets were observed'
        else:
            report['status'] = 'passed'
            report['passed'] = True
        report['completed_utc'] = _utc()
        _write_report(path, report)
    return report


def main():
    report = run_capture_smoke()
    print(json.dumps(report))
    return {'passed': 0, 'inconclusive': 2, 'interrupted': 130}.get(report['status'], 1)


if __name__ == '__main__':
    sys.exit(main())
