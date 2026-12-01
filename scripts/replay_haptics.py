"""Replay synthetic motor/trigger intents through a fake sink; no device I/O.

This is not game capture, PCM/DSP verification, or a Flydigi command generator.
Reports contain the input timeline, output calls, independent expected values,
and the exact source fingerprints used. All event times use an injected clock.
"""
import argparse
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from haptic_session import (Admission, Binding, Capabilities, Effect, EffectKind,
                            HapticSession, InputState, MixPolicy, Motors, Origin,
                            OutputState, Phase, Request, Source, Support, Triggers)


class FakeClock:
    def __init__(self):
        self.now = 0.

    def __call__(self):
        return self.now


class RecordingSink:
    """Records logical calls only, including failed calls before their error."""
    def __init__(self, clock):
        self.clock = clock
        self.calls = []
        self.fail = set()

    def _record(self, operation, binding, value=None):
        failed = operation in self.fail
        self.calls.append(dict(at=self.clock(), operation=operation, binding=binding,
                               value=value, outcome='simulated failure' if failed else 'mock accepted'))
        if failed:
            raise OSError('injected ' + operation + ' failure')

    def body(self, binding, value):
        self._record('body', binding, value)

    def triggers(self, binding, value):
        self._record('triggers', binding, value)

    def release_triggers(self, binding):
        self._record('release_triggers', binding)


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def scenario(policy):
    clock = FakeClock()
    sink = RecordingSink(clock)
    session = HapticSession(sink, clock=clock, policy=policy)
    binding = Binding('mock-game-lifetime-1', 'mock-logical-1', 'mock-physical-A', 1, 0)
    capabilities = Capabilities('synthetic sink only', *(Support.SUPPORTED for _ in range(4)))
    session.start(binding, capabilities)
    handles = {s: session.open_source(s, Origin.MOCK) for s in Source}
    frames, events = [], []

    def submit(source, sequence, value, *, at=None, expires_at=None):
        request = Request(handles[source], sequence, clock() if at is None else at, value, expires_at)
        result = session.submit(request)
        events.append(dict(request=request, result=result))
        return result

    def tick(label, expected):
        frame = session.tick()
        require(frame.body == expected, label + ': incorrect body')
        frames.append(dict(label=label, expected=expected, frame=frame))
        return frame

    tick('no input', Motors())
    clock.now = .01
    require(submit(Source.GAME, 1, Motors(.6, .2)) is Admission.ACCEPTED, 'game admission')
    require(submit(Source.AUDIO, 1, Motors(.7, .8), expires_at=.06) is Admission.ACCEPTED, 'audio admission')
    effect = Triggers(Effect(EffectKind.RESISTANCE, .4))
    require(submit(Source.TRIGGER, 1, effect) is Admission.ACCEPTED, 'trigger admission')
    expected = Motors(1., 1.) if policy is MixPolicy.SUM_CLAMP else Motors(.7, .8)
    tick('both sources', expected)
    clock.now = .06
    frame = tick('audio expired; held game survives', Motors(.6, .2))
    require(frame.audio.state is InputState.EXPIRED, 'audio expiry boundary')
    clock.now = 10.
    frame = tick('no game or trigger retransmission required', Motors(.6, .2))
    require(frame.triggers == effect, 'persistent trigger was lost')
    require(submit(Source.GAME, 2, Motors()) is Admission.ACCEPTED, 'explicit game zero')
    frame = tick('active explicit zero', Motors())
    require(frame.game.state is InputState.ACTIVE, 'zero confused with missing input')
    require(submit(Source.AUDIO, 2, Motors(1, 1), at=.02, expires_at=.07)
            is Admission.EXPIRED, 'late audio extended its expiry')
    session.end_source(handles[Source.TRIGGER])
    tick('source end releases triggers separately', Motors())
    require(sink.calls[-1]['operation'] == 'release_triggers', 'missing trigger release')
    require(session.stop(), 'stop failed')
    require(submit(Source.GAME, 3, Motors(1, 1)) is Admission.INACTIVE, 'late request after stop')

    session.start(binding, capabilities)
    require(submit(Source.GAME, 4, Motors(1, 1)) is Admission.WRONG_SESSION, 'old session resumed')
    handles = {s: session.open_source(s, Origin.MOCK) for s in Source}
    submit(Source.GAME, 1, Motors(.5, .25))
    submit(Source.TRIGGER, 1, effect)
    tick('new session', Motors(.5, .25))
    sink.fail = {'body', 'release_triggers'}
    require(not session.stop() and session.phase is Phase.STOPPING, 'failed cleanup discarded owner')
    require(session.body_state is OutputState.UNKNOWN and session.trigger_state is OutputState.UNKNOWN,
            'cleanup failure claimed success')
    try:
        session.start(binding, capabilities)
    except RuntimeError:
        pass
    else:
        raise AssertionError('restart allowed during cleanup')
    sink.fail = {'release_triggers'}
    require(not session.retry_cleanup(), 'partial cleanup lost trigger obligation')
    require(session.body_state is OutputState.CLEARED and session.trigger_state is OutputState.UNKNOWN,
            'body/trigger cleanup not independent')
    sink.fail.clear()
    require(session.retry_cleanup(), 'cleanup retry failed')

    session.start(binding, capabilities)
    handles = {s: session.open_source(s, Origin.MOCK) for s in Source}
    submit(Source.GAME, 1, Motors(.8, .8))
    tick('before disconnect', Motors(.8, .8))
    before = len(sink.calls)
    require(session.disconnect(binding), 'disconnect not applied')
    require(session.body_state is OutputState.ABSENT, 'absence confused with zero delivery')
    session.retry_cleanup()
    require(len(sink.calls) == before, 'cleanup sent to absent slot')
    replacement = Binding('mock-game-lifetime-1', 'mock-logical-1', 'mock-physical-B', 1, 0)
    session.start(replacement, capabilities)
    require(submit(Source.GAME, 2, Motors(1, 1)) is Admission.WRONG_SESSION, 'old slot request replayed')
    tick('slot reused by different physical mock', Motors())
    session.stop()
    return dict(policy=policy, status='passed', events=events, frames=frames,
                calls=sink.calls, simulated_errors=session.errors)


def encode(value):
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(type(value).__name__)


def fingerprints():
    names = ('haptic_session.py', 'scripts/replay_haptics.py', 'test_haptic_session.py')
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def main():
    if not __debug__ or sys.flags.optimize:
        raise RuntimeError('Run verification without -O/-OO')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = args.report or ROOT / 'reports/haptics-coordination' / ('replay-' + stamp + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='running', started_utc=datetime.now(timezone.utc).isoformat(),
                  scope='offline mock inputs and sink only; no PCM, game capture or hardware I/O',
                  source_sha256=fingerprints(), scenarios=[])

    def save():
        path.write_text(json.dumps(report, default=encode, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    save()
    try:
        for policy in MixPolicy:
            report['scenarios'].append(scenario(policy))
        report['sources_unchanged_during_run'] = report['source_sha256'] == fingerprints()
        require(report['sources_unchanged_during_run'], 'source changed during replay')
        report['status'] = 'passed'
    except BaseException as exc:
        report['status'] = 'interrupted' if isinstance(exc, (KeyboardInterrupt, SystemExit)) else 'failed'
        report['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        report['finished_utc'] = datetime.now(timezone.utc).isoformat()
        save()
    print(json.dumps(dict(status=report['status'], policies=len(report['scenarios']), report=str(path))))


if __name__ == '__main__':
    main()
