"""Replay fake capture lifecycles through existing native DSP and mock outputs.

No CaptureSession or XInput backend is constructed. CapturePacket is reused as
a data container only. None is temporary starvation; EOFError is an explicit
fake replay event, not a claim about the production capture's EOF convention.
Injected callbacks prove serialized state transitions, not real thread latency.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.replay_haptics import FakeClock, RecordingSink, encode, require
from haptic_session import (Admission, Binding, Capabilities, Effect, EffectKind,
                            InputState, MixPolicy, Motors, Origin, OutputState,
                            Phase, Request, Source, Support, Triggers)


SOURCE_PATHS = (
    'capture_haptics_engine.py', 'audio_haptics_adapter.py', 'haptic_session.py',
    'xinput_capture.py', 'xinput_pipeline.py', 'studio_pipeline.py', 'pcm_processing.py', 'core.py',
    'studio_runtime.py', 'studio_analysis.py', 'studio_gain.py', 'native/studio_runtime.cpp',
    'scripts/replay_haptics.py', 'scripts/verify_xinput_chain.py',
    'scripts/verify_capture_lifecycle.py',
)


def fingerprints():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCE_PATHS}


class OrderedSink(RecordingSink):
    """Extend the shared fake sink only with a cross-resource call timeline."""
    def __init__(self, clock, timeline):
        super().__init__(clock)
        self.timeline = timeline

    def _record(self, operation, binding, value=None):
        self.timeline.append(dict(at=self.clock(), operation=operation,
                                  outcome='simulated failure' if operation in self.fail else 'mock accepted'))
        return super()._record(operation, binding, value)


class FakeCapture:
    def __init__(self, label, events, clock, timeline):
        self.label, self.events = label, list(events)
        self.clock, self.timeline = clock, timeline
        self.closed = True
        self.close_failures = 0
        self.close_calls = 0
        self.read_calls = 0

    def record(self, operation, **values):
        self.timeline.append(dict(at=self.clock(), operation='capture.' + operation,
                                  capture=self.label, **values))

    def open(self):
        self.record('open')
        self.closed = False

    def read(self):
        require(not self.closed, 'read after fake capture closed')
        self.read_calls += 1
        self.record('read')
        event = self.events.pop(0) if self.events else None
        if callable(event):
            event = event()
        if isinstance(event, BaseException):
            self.record('read_error', error=f'{type(event).__name__}: {event}')
            raise event
        self.record('read_return', kind='no packet' if event is None else 'synthetic PCM')
        return event

    def close(self):
        self.closed = True  # Mirrors why a closed flag alone cannot prove cleanup.
        self.close_calls += 1
        failed = self.close_failures > 0
        self.record('close', attempt=self.close_calls,
                    outcome='simulated failure' if failed else 'mock accepted')
        if failed:
            self.close_failures -= 1
            raise OSError('injected capture cleanup failure: ' + self.label)


def scenario(policy):
    import numpy as np
    from audio_haptics_adapter import AudioHapticsAdapter
    from capture_haptics_engine import AudioState, CaptureHapticsEngine
    from core import Controls
    from xinput_capture import CapturePacket
    from xinput_pipeline import MotorSettings, StudioSettings

    clock = FakeClock()
    clock.now = 10.
    timeline, inputs, stages, adapters = [], [], [], []
    sink = OrderedSink(clock, timeline)

    class ObservedAdapter:
        # The real adapter owns all DSP and request logic; this records entry only.
        def __init__(self, session, **settings):
            self.inner = AudioHapticsAdapter(session, **settings)
            self.process_calls = 0
            adapters.append(self)

        def process(self, pcm, **metadata):
            self.process_calls += 1
            timeline.append(dict(at=clock(), operation='audio.process', frames=len(pcm), **metadata))
            return self.inner.process(pcm, **metadata)

        def close(self):
            return self.inner.close()

    engine = CaptureHapticsEngine(sink, policy=policy, clock=clock, adapter_factory=ObservedAdapter)
    binding = Binding('synthetic-game-lifetime', 'mock-logical', 'mock-physical', 1, 0)
    caps = Capabilities('mock sink only; no physical controller support claim',
                        *(Support.SUPPORTED for _ in range(4)))
    controls = Controls(bypass=True)
    studio = StudioSettings(mode=2, gate=0, intensity=180)
    motors = MotorSettings(stale_ms=100.)
    settings = dict(controls=controls, studio=studio, motors=motors)
    game_value = Motors(.15, .1)
    effects = Triggers(Effect(EffectKind.RESISTANCE, .5), Effect(EffectKind.RECOIL, .3))

    def packet(label):
        # Fixed PCM is deliberately synthetic, not recorded game audio.
        pcm = np.full((4800, 2), 28000, dtype='<i2').tobytes()
        result = CapturePacket(pcm, clock(), 48000, 2)
        inputs.append(dict(label=label, captured_at=clock(), frames=4800,
                           sample_rate=48000, channels=2, pcm_sha256=hashlib.sha256(pcm).hexdigest(),
                           generator='constant int16 stereo 28000'))
        return result

    def held_sources():
        game = engine.open_source(Source.GAME, Origin.MOCK)
        trigger = engine.open_source(Source.TRIGGER, Origin.MOCK)
        requests = (Request(game, 1, clock(), game_value), Request(trigger, 1, clock(), effects))
        for request in requests:
            require(engine.submit(request) is Admission.ACCEPTED, 'mock request admission')
        return requests

    def save_stage(label, frame=None):
        stages.append(dict(label=label, status=engine.snapshot(), frame=frame))

    def isolated(frame, state):
        require(frame.body == game_value and frame.triggers == effects,
                'audio lifecycle changed held game/trigger output')
        require(frame.game.state is InputState.ACTIVE and frame.trigger.state is InputState.ACTIVE,
                'held source state lost')
        require(engine.snapshot().audio is state, 'incorrect audio lifecycle status')

    def blocked_start(label):
        created = []

        def unexpected_factory():
            created.append(True)
            raise AssertionError('blocked start constructed capture')

        for operation, invoke in (
                ('start', lambda: engine.start(binding, caps)),
                ('start_audio', lambda: engine.start_audio(unexpected_factory, **settings))):
            try:
                invoke()
            except RuntimeError as exc:
                timeline.append(dict(at=clock(), operation='blocked.' + operation,
                                      stage=label, reason=str(exc)))
            else:
                raise AssertionError(label + ': restart was allowed')
        require(not created, 'blocked startup invoked capture factory')

    engine.start(binding, caps)
    old_requests = held_sources()
    capture = FakeCapture('normal-stall-error', [None, lambda: packet('initial'), None,
                                               lambda: packet('resumed'), OSError('injected read failure')],
                          clock, timeline)
    require(engine.start_audio(lambda: capture, **settings), 'audio start failed')
    frame = engine.step()
    isolated(frame, AudioState.WAITING)
    require(not capture.closed, 'None interpreted as end of input')
    save_stage('waiting without EOF', frame)
    frame = engine.step()
    require(frame.audio.state is InputState.ACTIVE and engine.snapshot().packets == 1,
            'synthetic PCM did not reach real DSP')
    audio = frame.audio.request.value
    require(audio.low > game_value.low, 'fixture did not produce observable audio strength')
    expected = (Motors(min(1., audio.low + game_value.low), min(1., audio.high + game_value.high))
                if policy is MixPolicy.SUM_CLAMP else Motors(max(audio.low, game_value.low),
                                                           max(audio.high, game_value.high)))
    require(frame.body == expected, 'mixed real audio result differs from selected policy')
    save_stage('active synthetic PCM', frame)
    clock.now = frame.audio.request.expires_at
    frame = engine.step()
    isolated(frame, AudioState.STALLED)
    require(frame.audio.state is InputState.EXPIRED and not capture.closed,
            'starvation did not expire only audio')
    save_stage('None causes audio-only expiry', frame)
    frame = engine.step()
    require(frame.audio.state is InputState.ACTIVE and engine.snapshot().packets == 2,
            'fresh packet did not resume same audio generation')
    before = len(timeline)
    frame = engine.step()
    isolated(frame, AudioState.ERROR)
    require([e['operation'] for e in timeline[before:]][-2:] == ['body', 'capture.close'],
            'audio contribution was not removed before capture cleanup')
    require(capture.closed and not engine.snapshot().capture_cleanup_pending, 'capture cleanup missing')
    save_stage('read error isolates audio before close', frame)

    eof_capture = FakeCapture('explicit-fake-EOF', [lambda: packet('before fake EOF'), EOFError('finite replay end')],
                              clock, timeline)
    require(engine.start_audio(lambda: eof_capture, **settings), 'restart audio after read error failed')
    engine.step()
    frame = engine.step()
    isolated(frame, AudioState.ENDED)
    require(eof_capture.closed, 'fake EOF did not close its source')
    save_stage('explicit fake EOF keeps held sources', frame)

    pending = FakeCapture('cleanup-owner', [lambda: packet('before cleanup failure')], clock, timeline)
    require(engine.start_audio(lambda: pending, **settings), 'cleanup case start failed')
    engine.step()
    pending.close_failures = 2
    sink.fail = {'body', 'release_triggers'}
    before = len(timeline)
    require(not engine.stop(), 'cleanup failure claimed success')
    require([e['operation'] for e in timeline[before:]] == ['body', 'release_triggers', 'capture.close'],
            'global stop did not attempt both outputs before capture close')
    status = engine.snapshot()
    require(status.phase is Phase.STOPPING and status.body is OutputState.UNKNOWN
            and status.triggers is OutputState.UNKNOWN and status.capture_cleanup_pending and pending.closed,
            'cleanup obligations were lost or a closed flag was trusted')
    blocked_start('all cleanup pending')
    calls = len(timeline)
    require(engine.step() is None and len(timeline) == calls, 'stopped step performed work')
    save_stage('all cleanup obligations retained')

    sink.fail = {'release_triggers'}
    require(not engine.retry_cleanup(), 'partial cleanup claimed success')
    status = engine.snapshot()
    require(status.body is OutputState.CLEARED and status.triggers is OutputState.UNKNOWN
            and status.capture_cleanup_pending and pending.close_calls == 2,
            'partial retry did not preserve independent obligations')
    blocked_start('trigger and original capture still pending')
    save_stage('partial retry')
    sink.fail.clear()
    before = len(timeline)
    require(engine.retry_cleanup(), 'explicit final cleanup retry failed')
    require([e['operation'] for e in timeline[before:]] == ['release_triggers', 'capture.close'],
            'retry duplicated cleared body output or lost original capture')
    require(pending.close_calls == 3 and engine.snapshot().phase is Phase.STOPPED,
            'original capture owner was not retried')
    save_stage('cleanup complete')

    engine.start(binding, caps)
    for request in old_requests:
        require(engine.submit(request) is Admission.WRONG_SESSION, 'old external request survived restart')
    held_sources()
    engine.step()  # Establish game/trigger-only output before the late read.

    def late_read():
        require(not engine.stop(), 'nested stop should defer capture close')
        blocked_start('read still in flight')
        return packet('late after global stop')

    late = FakeCapture('late-read-owner', [late_read], clock, timeline)
    require(engine.start_audio(lambda: late, **settings), 'late read setup failed')
    latest_adapter = adapters[-1]
    before = len(timeline)
    require(engine.step() is None, 'late read produced a new frame')
    require(latest_adapter.process_calls == 0, 'late capture packet entered DSP')
    operations = [e['operation'] for e in timeline[before:]]
    require(operations.index('body') < operations.index('release_triggers')
            < operations.index('capture.read_return') < operations.index('capture.close'),
            'late-read stop/close ordering is incorrect')
    require(engine.snapshot().phase is Phase.STOPPED and not engine.snapshot().capture_cleanup_pending,
            'late read left unfinished cleanup')
    save_stage('late packet blocked before DSP')
    return dict(policy=policy, status='passed', inputs=inputs, stages=stages,
                logical_output_calls=sink.calls, timeline=timeline,
                real_dsp_packets=sum(a.process_calls for a in adapters),
                real_dsp_frames=sum(e['frames'] for e in timeline if e['operation'] == 'audio.process'),
                late_packets_rejected_before_dsp=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = args.report or ROOT / 'reports/capture-haptics-lifecycle' / ('lifecycle-' + stamp + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='running', started_utc=datetime.now(timezone.utc).isoformat(),
                  scope='fake capture, synthetic PCM, existing native DSP and mock game/trigger/output only',
                  source_sha256={}, scenarios=[])

    def save():
        path.write_text(json.dumps(report, default=encode, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    save()
    started = time.perf_counter()
    try:
        if not __debug__ or sys.flags.optimize:
            raise RuntimeError('Run verification without -O/-OO')
        import numpy as np
        from scripts.verify_xinput_chain import check_build_manifest, file_hash
        from studio_runtime import runtime_library_path

        report['source_sha256'] = fingerprints()
        binary = runtime_library_path()
        report['runtime_build'] = check_build_manifest(binary, ROOT / 'native/studio_runtime.cpp')
        report['runtime_dll'] = str(binary)
        report['runtime_dll_sha256'] = file_hash(binary)
        report.update(platform=platform.platform(), python=sys.version, numpy=np.__version__)
        for policy in MixPolicy:
            report['current_policy'] = policy
            report['scenarios'].append(scenario(policy))
        report.pop('current_policy', None)
        report['sources_unchanged_during_run'] = report['source_sha256'] == fingerprints()
        report['dll_unchanged_during_run'] = report['runtime_dll_sha256'] == file_hash(binary)
        require(report['sources_unchanged_during_run'] and report['dll_unchanged_during_run'],
                'source or native DLL changed during verification')
        report['summary'] = dict(policies=len(report['scenarios']),
                               real_dsp_packets=sum(s['real_dsp_packets'] for s in report['scenarios']),
                               real_dsp_frames=sum(s['real_dsp_frames'] for s in report['scenarios']),
                               late_packets_rejected_before_dsp=sum(s['late_packets_rejected_before_dsp']
                                                                    for s in report['scenarios']))
        report['status'] = 'passed'
    except BaseException as exc:
        report['status'] = 'interrupted' if isinstance(exc, (KeyboardInterrupt, SystemExit)) else 'failed'
        report['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        report['elapsed_seconds'] = time.perf_counter() - started
        report['finished_utc'] = datetime.now(timezone.utc).isoformat()
        save()
    print(json.dumps(dict(status=report['status'], **report['summary'], report=str(path))))


if __name__ == '__main__':
    main()
