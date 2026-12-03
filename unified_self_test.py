"""Synthetic PCM and real Tk widgets, with fake output engines and temp settings."""
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

from unified_session import UnifiedSession, BackendState


def directed_route_walk(modes):
    """Euler walk through every directed pair, starting at the first route."""
    modes = tuple(modes)
    remaining = {mode: [other for other in reversed(modes) if other != mode]
                 for mode in modes}
    stack, walk = [modes[0]], []
    while stack:
        if remaining[stack[-1]]:
            stack.append(remaining[stack[-1]].pop())
        else:
            walk.append(stack.pop())
    return tuple(reversed(walk))


def self_test(report, *, gui=False):
    report = Path(report).resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    result = dict(passed=False, frozen=bool(getattr(sys, 'frozen', False)),
                  started_utc=datetime.now(timezone.utc).isoformat(), platform=platform.platform(),
                  gui_widgets_created=False, actual_capture=False, controller_output=False)
    root = app = session = None
    try:
        from xinput_app import self_test as dsp_test
        dsp_report = report.with_name(report.stem + '-dsp.json')
        dsp_test(dsp_report, False)
        result['dsp_report'] = str(dsp_report)
        result['dsp_passed'] = json.loads(dsp_report.read_text(encoding='utf-8'))['passed']
        # Execute the live input boundary in the frozen application too. The
        # independent rational oracle lives in offline tests; here verify the
        # packaged module carries fractional phase rather than rounding each
        # 44.1 kHz capture packet independently.
        from input_resampler import StreamingStereoResampler
        resampler = StreamingStereoResampler()
        counts = [len(resampler(bytes(480 * 4), 44100)) // 4 for _ in range(1000)]
        expected = ((480000 - 1) * 48000) // 44100 + 1
        if sum(counts) != expected or set(counts) != {522, 523}:
            raise AssertionError('Frozen input resampler lost fractional sample time')
        pcm48 = bytes([0, 128, 255, 127, 1, 0, 255, 255]) * 240
        if StreamingStereoResampler()(pcm48, 48000) != pcm48:
            raise AssertionError('Frozen 48 kHz capture identity failed')
        result['input_resampler'] = dict(passed=True, source_rate=44100,
                                         input_frames=480000, output_frames=sum(counts),
                                         identity_48000=True)
        from live_gain import GainMailbox
        from unified_session import SessionLease
        from core import Controls
        from studio_pipeline import StudioSettings
        from xinput_pipeline import HapticsPipeline
        from bridge_pipeline import BridgePipeline
        import numpy as np
        for factory in (HapticsPipeline, BridgePipeline):
            mailbox = GainMailbox(); mailbox.lease = SessionLease(1)
            pipeline = mailbox.wrap(factory)(Controls(bypass=True), StudioSettings())
            pcm = np.frombuffer(pcm48, dtype='<i2').reshape(-1, 2)
            pipeline.process(pcm)
            analysis = pipeline.inner.processing.analysis
            mailbox.offer(140, 1.6)
            pipeline.process(pcm)
            if pipeline.inner.processing.studio.intensity != 140 or pipeline.inner.processing.analysis is not analysis:
                raise AssertionError('Frozen live gain update/reset failure')
            mailbox.offer(0, 1.0); mailbox.lease.invalidate(); pipeline.process(pcm)
            if mailbox.offer(200, 2.) or pipeline.inner.processing.studio.intensity != 140:
                raise AssertionError('Retired session accepted live gains')
        result['live_gain_worker_updates_and_cancel'] = True
        from unified_hid_self_test import synthetic_hid_self_test
        result['hid_workers'] = synthetic_hid_self_test()
        if not result['hid_workers']['passed']:
            raise AssertionError('HID synthetic workers failed')
        from unified_bridge_self_test import synthetic_bridge_self_test
        result['bridge_worker'] = synthetic_bridge_self_test()
        if not result['bridge_worker']['passed']:
            raise AssertionError('Bridge synthetic worker failed')
        from bridge_live_self_test import synthetic_live_bridge_self_test
        result['bridge_live_transport'] = synthetic_live_bridge_self_test()
        if not result['bridge_live_transport']['passed']:
            raise AssertionError('Live Bridge OS boundary synthetic check failed')
        if gui:
            from unified_app import UnifiedApp, LABELS
            events = []
            owners = set()
            fault = dict(start=None, close=False)
            leases = []
            class FakeBackend:
                def __init__(self, mode, settings):
                    self.mode, self.ready, self.lease = mode, False, None
                def start(self, lease):
                    if owners:raise AssertionError('Concurrent output engines')
                    self.lease = lease
                    leases.append(lease)
                    if fault['start'] == self.mode:raise RuntimeError('Synthetic initialization failure')
                    self.ready = True
                    owners.add(self.mode)
                    events.append(['start', self.mode])
                def request_stop(self):
                    self.ready = False
                def close(self):
                    self.ready = False
                    if fault['close']:return False
                    owners.discard(self.mode)
                    events.append(['close', self.mode])
                    return True
                def snapshot(self):return BackendState(ready=self.ready)
            session = UnifiedSession({mode: (lambda settings, mode=mode: FakeBackend(mode, settings)) for mode in LABELS})
            with tempfile.TemporaryDirectory(prefix='unified-gui-') as temporary, patch.dict(os.environ, {'LOCALAPPDATA': temporary, 'APPDATA': temporary}):
                root = tk.Tk()
                callback_errors = []
                root.report_callback_exception = lambda kind, value, traceback: callback_errors.append(str(value))
                root.withdraw()
                app = UnifiedApp(root, settings_dir=Path(temporary)/'settings', coordinator=session,
                                 enumerate_devices=False, auto_tasks=False)
                result['gui_widgets_created'] = True
                root.update_idletasks()
                if events or session.snapshot().active is not None:raise AssertionError('Startup output')
                result['startup_no_output'] = True
                result['legacy_studio_panel_preserved'] = bool(app.studio_window.embedded)
                for mode, panel in app.output_panels.items():
                    original = panel.document()
                    panel.variables['intensity'].set(47)
                    panel.studio_reset.invoke()
                    if panel.document() != original:
                        raise AssertionError(f'Audio Haptics preset reset failed for {mode}')
                result['studio_preset_reset_routes'] = list(app.output_panels)
                # Real layout, no captured audio or physical output.
                root.geometry('640x400+20+20')
                root.deiconify()
                root.update()
                root.geometry('640x400+20+20')
                root.update()
                def visible(widget):
                    return (widget.winfo_viewable() and widget.winfo_rootx() >= root.winfo_rootx()
                            and widget.winfo_rooty() >= root.winfo_rooty()
                            and widget.winfo_rootx()+widget.winfo_width() <= root.winfo_rootx()+root.winfo_width()
                            and widget.winfo_rooty()+widget.winfo_height() <= root.winfo_rooty()+root.winfo_height())
                result['minimum_controls_visible'] = all(visible(w) for w in (app.start_button, app.stop_button, app.output_choice, app.actual_label, app.transport_status))
                result['minimum_size'] = [root.winfo_width(), root.winfo_height()]
                if not result['minimum_controls_visible']:raise AssertionError('Minimum transport layout clipped')
                app.resources.pending = True
                app._render_transport()
                if '종료 중' not in app.actual.get():raise AssertionError('Auxiliary stop shown as stopped')
                app.resources.pending = False
                app.status.set('정리 실패 세부 사항: ' + '검증용 긴 오류 문구 ' * 80)
                root.update_idletasks()
                if not visible(app.transport_status):raise AssertionError('Long error hides minimum-size controls')
                result['auxiliary_pending_and_long_error_visible'] = True
                # Fake factory only; production request builders are covered by
                # headless route tests, actual DSP by the separate synthetic test.
                app._launch_settings = lambda mode: {'test_mode': mode}
                def wait_phase(phase, active=None):
                    deadline = time.perf_counter()+3
                    while time.perf_counter() < deadline:
                        app.poll_output(schedule=False)
                        root.update()
                        state = session.snapshot()
                        if state.phase == phase and state.active == active:return
                        time.sleep(.005)
                    raise AssertionError(asdict(session.snapshot()))
                app.start()
                wait_phase('running', 'ds5light')
                # Exercise every ordered pair, including the HID routes.
                transitions = []
                for mode in directed_route_walk(LABELS)[1:]:
                    previous = session.snapshot().active
                    count = len(leases)
                    if app.start():raise AssertionError('Same-output request accepted')
                    if len(leases) != count:raise AssertionError('Same-output duplicated owner')
                    app.output_choice.set(LABELS[mode])
                    app.select_output()
                    if session.snapshot().active != previous:raise AssertionError('Selection changed active output')
                    root.update_idletasks()
                    if not all(visible(w) for w in (app.start_button, app.stop_button, app.output_choice, app.actual_label)):
                        raise AssertionError('Switch transport clipped at minimum size')
                    app.start()
                    wait_phase('running', mode)
                    transitions.append([previous, mode])
                    if mode == 'ds5bridgelight':
                        if '미구현' not in app.xinput_note['text']:
                            raise AssertionError('Bridge real support overstated')
                        app.open_connection()
                        if any(str(widget['state']) != 'disabled' for widget in app.conn_widgets.values()):
                            raise AssertionError('Running Bridge capture popup unlocked')
                        app.connection.destroy()
                app.stop()
                wait_phase('stopped')
                if owners:raise AssertionError('Fake output owner leaked')
                result['transitions'] = events
                result['bidirectional_switch'] = True
                result['directed_transitions'] = transitions
                covered = {tuple(pair) for pair in transitions}
                legacy = ('ds5light', 'ds5bridgelight', 'xinputlight')
                result['six_directed_transitions'] = all((a, b) in covered for a in legacy for b in legacy if a != b)
                result['all_directed_transitions'] = len(covered) == len(LABELS) * (len(LABELS) - 1)
                if not result['all_directed_transitions']:
                    raise AssertionError('Output transition matrix incomplete')
                result['stop_confirmed'] = True
                if any(lease.dispatch(lambda: events.append(['unexpected', 'late'])) for lease in leases):
                    raise AssertionError('Retired session accepted callback')
                result['late_lease_rejected'] = True
                app.output_choice.set(LABELS['xinputlight'])
                app.select_output()
                fault['start'] = 'xinputlight'
                app.start()
                wait_phase('error')
                if owners or session.snapshot().selected != 'xinputlight' or not session.snapshot().error:
                    raise AssertionError('Failed initialization fallback or incorrect display')
                result['initialization_failure_no_fallback'] = True
                fault['start'] = None
                app.start()
                wait_phase('running', 'xinputlight')
                app.open_connection()
                if any(str(widget['state']) != 'disabled' for widget in app.conn_widgets.values()):
                    raise AssertionError('Running XInput capture popup unlocked')
                app.connection.destroy()
                fault['close'] = True
                app.stop()
                wait_phase('cleanup_failed')
                if session.snapshot().owner_mode != 'xinputlight' or app.start():
                    raise AssertionError('Cleanup failure lost owner or accepted restart')
                # The close request must remain cancellable without restarting.
                app.close()
                wait_phase('cleanup_failed')
                root.update_idletasks()
                if app.start_button['text'] != '종료 취소' or not visible(app.start_button):
                    raise AssertionError('Failed-close escape inaccessible at minimum size')
                app.start_button.invoke()
                if app._close_requested or session.snapshot().active:
                    raise AssertionError('Close cancellation restarted output')
                result['close_cancel_control_visible'] = True
                fault['close'] = False
                app.stop()
                wait_phase('error')
                if owners or session.snapshot().owner_mode is not None:
                    raise AssertionError('Cleanup retry retained owner')
                result['cleanup_failure_retained_and_retried'] = True
                # Explicitly retain each output's values across selection/save.
                app.xinput_panel.variables['master'].set('0.42')
                app.bridge_panel.variables['intensity'].set('137')
                app.destination.set('Saved Studio destination')
                app.save_session()
                saved = json.loads((Path(temporary)/'settings/unified_settings.json').read_text(encoding='utf-8'))
                ds = json.loads((Path(temporary)/'settings/last_settings.json').read_text(encoding='utf-8'))
                if (saved['xinput']['motors']['master'] != .42
                        or saved['bridge']['studio']['intensity'] != 137
                        or ds['settings']['output'] != 'Saved Studio destination'):
                    raise AssertionError('Settings not preserved')
                result['separate_settings_preserved'] = True
                # Missing selection/manual conditions must fail closed even in
                # a package containing synthetic transport helpers.
                product = UnifiedSession(selected='ds5bridgelight')
                try:
                    product.start({})
                    deadline = time.perf_counter() + 3
                    while product.snapshot().phase not in ('error', 'cleanup_failed') and time.perf_counter() < deadline:
                        time.sleep(.005)
                    blocked = product.snapshot()
                    if blocked.active is not None or blocked.owner_mode is not None or '수동 raw' not in blocked.error:
                        raise AssertionError('Production Bridge did not fail closed: ' + str(blocked))
                    result['unconfigured_bridge_start_blocked'] = True
                finally:
                    product.close()
                if callback_errors:raise AssertionError('Tk callback failures: ' + '; '.join(callback_errors))
                # Optional visual evidence; capture only this synthetic window.
                try:
                    from PIL import ImageGrab
                    bounds = (root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx()+root.winfo_width(), root.winfo_rooty()+root.winfo_height())
                    ImageGrab.grab(bbox=bounds).save(report.with_suffix('.png'))
                    result['screenshot'] = str(report.with_suffix('.png'))
                except ImportError:
                    pass
                app.session_ready = False
                if app.session_timer:root.after_cancel(app.session_timer)
                root.destroy()
                root = None
        result['passed'] = True
    except BaseException as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        if session:session.close()
        if root is not None:
            try:root.destroy()
            except tk.TclError:pass
        result['completed_utc'] = datetime.now(timezone.utc).isoformat()
        report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
