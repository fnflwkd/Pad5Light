"""Verify existing native audio DSP -> audio request -> mock output wiring.

Synthetic 48 kHz int16 stereo PCM and mock game/trigger sources only. Direct
and adapted paths intentionally reuse HapticsPipeline: this proves wiring, not
independent DSP correctness. scripts/verify_xinput_chain.py supplies that separate
comparison. No capture, real game output, controller, or protocol bytes are used.
"""
import argparse
from dataclasses import asdict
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
                            HapticSession, InputState, MixPolicy, Motors, Origin,
                            OutputState, Request, Source, Support, Triggers)


PACKET_FRAMES = (1, 239, 240, 241, 480, 777, 960)
SOURCE_PATHS = (
    'audio_haptics_adapter.py', 'haptic_session.py', 'xinput_pipeline.py',
    'core.py', 'pcm_processing.py', 'studio_pipeline.py', 'studio_runtime.py', 'studio_analysis.py',
    'studio_gain.py', 'native/studio_runtime.cpp', 'audio.py',
    'scripts/replay_haptics.py', 'scripts/verify_xinput_chain.py',
    'scripts/verify_audio_haptics_link.py',
)


def fingerprints():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in SOURCE_PATHS}


def mixed_expected(policy, audio, game):
    # Independent elementary mixer expectation; no session mixer result reused.
    if policy is MixPolicy.SUM_CLAMP:
        return Motors(min(1., audio.low + game.low), min(1., audio.high + game.high))
    return Motors(max(audio.low, game.low), max(audio.high, game.high))


def verify_case(index, controls, studio, motors, policy):
    import numpy as np
    from audio_haptics_adapter import AudioHapticsAdapter
    from xinput_pipeline import HapticsPipeline

    clock = FakeClock()
    clock.now = 10.
    sink = RecordingSink(clock)
    session = HapticSession(sink, clock=clock, policy=policy)
    binding = Binding('synthetic-game-lifetime-1', 'mock-logical-1', 'mock-physical-1', 1, 0)
    capabilities = Capabilities('mock sink contract only; no Flydigi support claim',
                                *(Support.SUPPORTED for _ in range(4)))
    session.start(binding, capabilities)
    adapter = AudioHapticsAdapter(session, controls=controls, studio=studio, motors=motors)
    direct = HapticsPipeline(controls, studio, motors)
    seed = 27001 + index
    rng = np.random.default_rng(seed)
    packets, frames_seen = [], 0
    transition_frames = []
    for packet, frames in enumerate(PACKET_FRAMES):
        pcm = rng.integers(-32768, 32768, (frames, 2), dtype=np.int16)
        if packet == 0:
            pcm[:] = (-32768, 32767)
        elif packet == 3:
            pcm[frames // 2:] = 0
        elif packet == 6:
            pcm[:] = 0
        original = pcm.copy()
        # Two subdivisions retain the same original helper capture timestamp.
        clock.now += frames / 48000.
        captured_at = 10. if packet < 2 else clock.now
        expected_values, expected_peak = direct.process(pcm)
        submission = adapter.process(pcm, sequence=packet + 1, captured_at=captured_at)
        require(submission.admission is Admission.ACCEPTED and submission.processed,
                'valid PCM did not reach audio source')
        require(submission.request.value == Motors(*expected_values), 'adapter changed motor values')
        require(submission.peak == expected_peak, 'adapter changed PCM peak')
        require(submission.request.at == captured_at, 'adapter retimestamped capture')
        require(submission.request.expires_at == captured_at + motors.stale_ms / 1000.,
                'adapter changed original capture deadline')
        require(submission.request.handle.origin is Origin.AUDIO_PIPELINE, 'incorrect audio provenance')
        require(np.array_equal(original, pcm), 'direct or adapter modified caller PCM')
        frame = session.tick()
        require(frame.body == Motors(*expected_values), 'audio-only output differs from direct pipeline')
        require(frame.game.state is InputState.NO_INPUT and frame.trigger.state is InputState.NO_INPUT,
                'unexpected mock source')
        packets.append(dict(sequence=packet + 1, frames=frames,
                            pcm_sha256=hashlib.sha256(original.tobytes()).hexdigest(),
                            captured_at=captured_at, expected_motors=expected_values,
                            expected_peak=expected_peak, submission=submission, output=frame))
        frames_seen += frames

    game_value = Motors(.65, .35)
    effect = Triggers(Effect(EffectKind.RESISTANCE, .5), Effect(EffectKind.RECOIL, .3))
    game = session.open_source(Source.GAME, Origin.MOCK)
    trigger = session.open_source(Source.TRIGGER, Origin.MOCK)
    game_request = Request(game, 1, clock(), game_value)
    trigger_request = Request(trigger, 1, clock(), effect)
    require(session.submit(game_request) is Admission.ACCEPTED, 'mock game admission')
    require(session.submit(trigger_request) is Admission.ACCEPTED, 'mock trigger admission')
    frame = session.tick()
    require(frame.body == mixed_expected(policy, submission.request.value, game_value),
            'audio/game mixing differs from policy')
    require(frame.triggers == effect, 'trigger lost during body mix')
    transition_frames.append(dict(stage='held game and trigger plus real audio result', output=frame))

    clock.now = submission.request.expires_at
    frame = session.tick()
    require(frame.audio.state is InputState.EXPIRED and frame.body == game_value,
            'audio expiry changed persistent game state')
    require(frame.game.state is InputState.ACTIVE and frame.triggers == effect,
            'audio expiry changed held game or trigger')
    transition_frames.append(dict(stage='audio expiry only', output=frame))

    # A new valid-time packet with invalid format must end only its audio handle.
    try:
        adapter.process(np.zeros((4, 2), dtype=np.float32), sequence=8, captured_at=clock())
    except ValueError as exc:
        expected_error = f'{type(exc).__name__}: {exc}'
    else:
        raise AssertionError('malformed PCM was accepted')
    frame = session.tick()
    require(frame.audio.state is InputState.ENDED and frame.body == game_value,
            'PCM failure did not isolate the audio source')
    require(frame.triggers == effect and frame.game.state is InputState.ACTIVE,
            'PCM failure stopped healthy mock sources')
    transition_frames.append(dict(stage='malformed PCM ends only audio', error=expected_error, output=frame))

    old_handle = adapter.handle
    replacement = AudioHapticsAdapter(session, controls=controls, studio=studio, motors=motors)
    fresh_direct = HapticsPipeline(controls, studio, motors)
    restart_pcm = rng.integers(-32768, 32768, (480, 2), dtype=np.int16)
    original = restart_pcm.copy()
    expected_values, expected_peak = fresh_direct.process(restart_pcm)
    restarted = replacement.process(restart_pcm, sequence=1, captured_at=clock())
    require(replacement.handle != old_handle, 'audio restart reused a source generation')
    require(restarted.admission is Admission.ACCEPTED and restarted.request.value == Motors(*expected_values),
            'replacement pipeline did not start with fresh state')
    require(restarted.peak == expected_peak and np.array_equal(original, restart_pcm),
            'restart changed PCM or peak')
    frame = session.tick()
    require(frame.body == mixed_expected(policy, restarted.request.value, game_value)
            and frame.triggers == effect, 'restart changed healthy source state')
    transition_frames.append(dict(stage='fresh audio generation', pcm_sha256=hashlib.sha256(original.tobytes()).hexdigest(),
                                  submission=restarted, expected_motors=expected_values,
                                  expected_peak=expected_peak, output=frame))
    before_stop = len(sink.calls)
    require(session.stop(), 'mock output cleanup failed')
    require([call['operation'] for call in sink.calls[before_stop:]] == ['body', 'release_triggers'],
            'global stop did not separately zero body and release triggers')
    require(sink.calls[before_stop]['value'] == Motors(), 'body cleanup was not zero')
    require(session.body_state is OutputState.CLEARED and session.trigger_state is OutputState.CLEARED,
            'mock cleanup not confirmed')
    require(replacement.process(restart_pcm, sequence=2, captured_at=clock()).admission is Admission.INACTIVE,
            'late PCM reactivated stopped session')
    require(len(sink.calls) == before_stop + 2, 'late PCM produced another sink call')
    return dict(index=index, policy=policy, status='passed', seed=seed,
                input_description='NumPy default_rng int16 stereo; packet 1 extrema, packet 4 half-silent, packet 7 silent; fresh restart packet',
                controls=asdict(controls), studio=asdict(studio), motors=asdict(motors),
                packets=packets, processed_packets=len(packets) + 1, processed_frames=frames_seen + len(restart_pcm),
                exact_motor_and_peak_match=True, max_motor_abs_error=0.,
                mock_requests=[game_request, trigger_request], transitions=transition_frames,
                calls=sink.calls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = args.report or ROOT / 'reports/audio-haptics-link' / ('link-' + stamp + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='running', started_utc=datetime.now(timezone.utc).isoformat(),
                  scope='offline synthetic PCM, existing native DSP, mock game/trigger and sink; wiring equivalence only',
                  source_sha256={}, cases=[])

    def save():
        path.write_text(json.dumps(report, default=encode, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    save()  # A prior successful --report is invalidated before validation begins.
    started = time.perf_counter()
    try:
        if not __debug__ or sys.flags.optimize:
            raise RuntimeError('Run verification without -O/-OO')
        import numpy as np
        from scripts.verify_xinput_chain import check_build_manifest, file_hash, fixtures
        from studio_runtime import runtime_library_path

        report['source_sha256'] = fingerprints()
        binary = runtime_library_path()
        report['runtime_build'] = check_build_manifest(binary, ROOT / 'native/studio_runtime.cpp')
        report['runtime_dll'] = str(binary)
        report['runtime_dll_sha256'] = file_hash(binary)
        report.update(platform=platform.platform(), python=sys.version, numpy=np.__version__)
        for index, controls, studio, motors in fixtures():
            for policy in MixPolicy:
                report['current_case'] = dict(index=index, policy=policy)
                report['cases'].append(verify_case(index, controls, studio, motors, policy))
        report.pop('current_case', None)
        report['sources_unchanged_during_run'] = report['source_sha256'] == fingerprints()
        report['dll_unchanged_during_run'] = report['runtime_dll_sha256'] == file_hash(binary)
        require(report['sources_unchanged_during_run'] and report['dll_unchanged_during_run'],
                'source or DLL changed during verification')
        report['summary'] = dict(cases=len(report['cases']),
                               processed_packets=sum(c['processed_packets'] for c in report['cases']),
                               processed_frames=sum(c['processed_frames'] for c in report['cases']),
                               max_motor_abs_error=max(c['max_motor_abs_error'] for c in report['cases']))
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
