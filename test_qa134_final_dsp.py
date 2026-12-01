"""Independent original-bridge oracle for the measured QA134 extraction change."""
import ast
import hashlib
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

import numpy as np

import audio
from channel_mix import ChannelMixer
from core import Controls
from test_compat import route
from test_optimization import load

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / 'tests/fixtures/ds5audio_before_qa134.py'
ORIGINAL_SHA256 = 'b5a76b746e952ecb736dd424f3306e93c962d5a67174b4b4cb2a17422ea2e390'


def extraction(path):
    """Compile the actual bridge block, not a rewritten expected algorithm."""
    with patch('audio.ORIGINAL', path):
        ns = audio.original_namespace()
    tree = ast.parse(path.read_text(encoding='utf-8'))
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run')
    node = next(n for n in ast.walk(run) if isinstance(n, ast.If)
                and ast.unparse(n.test) == 'in_channels != 2')
    function = ast.FunctionDef(name='extract', args=ast.arguments(posonlyargs=[],
        args=[ast.arg(arg='data'), ast.arg(arg='in_channels')], kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=[node, ast.Return(value=ast.Name(id='data', ctx=ast.Load()))], decorator_list=[])
    exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])), str(path), 'exec'), ns)
    return ns['extract'], ns


def outcome(fn, data, channels):
    try:
        result = fn(data, channels)
        return ('return', type(result), bytes(result))
    except Exception as exc:
        return ('error', type(exc), str(exc))


class ExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference, cls.reference_ns = extraction(REFERENCE)
        cls.current, cls.current_ns = extraction(audio.ORIGINAL)

    def test_preserved_source_hash(self):
        self.assertEqual(hashlib.sha256(REFERENCE.read_bytes()).hexdigest(), ORIGINAL_SHA256)

    def test_only_extraction_block_and_notice_changed(self):
        class StripExtraction(ast.NodeTransformer):
            count = 0
            def visit_If(self, node):
                if ast.unparse(node.test) == 'in_channels != 2':
                    self.count += 1
                    return ast.Pass()
                return self.generic_visit(node)
        normalized = []
        for path in (REFERENCE, audio.ORIGINAL):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            self.assertIsInstance(tree.body[0], ast.Expr)
            tree.body.pop(0)  # original module docstring plus explicit local notice
            transformer = StripExtraction()
            normalized.append(ast.dump(transformer.visit(tree), include_attributes=False))
            self.assertEqual(transformer.count, 1)
        self.assertEqual(*normalized)

    def test_complete_buffers_all_values_and_owned_bytes(self):
        values = np.arange(-32768, 32768, dtype=np.int32).astype('<i2')
        for channels in (1, 2, 3, 4, 6, 8, 17):
            raw = np.tile(values[:, None], (1, channels)).tobytes()
            for constructor in (bytes, bytearray, memoryview):
                data = constructor(raw)
                with self.subTest(channels=channels, kind=constructor.__name__):
                    self.assertEqual(outcome(type(self).reference, data, channels),
                                     outcome(type(self).current, data, channels))
                    if channels != 2:
                        result = type(self).current(data, channels)
                        self.assertIs(type(result), bytes)
                        if isinstance(data, bytearray):
                            data[:] = bytes(len(data))
                            self.assertNotEqual(result, bytes(len(result)))

    def test_random_sizes_empty_and_stereo_identity(self):
        rng = np.random.default_rng(1341202)
        for channels in (1, 2, 3, 4, 6, 8):
            for frames in (0, 1, 2, 17, 239, 240, 241, 479, 480, 481, 960, 1024):
                raw = rng.integers(-32768, 32768, (frames, channels), dtype=np.int16).tobytes()
                self.assertEqual(outcome(type(self).reference, raw, channels),
                                 outcome(type(self).current, raw, channels), (channels, frames))
        for data in (b'', b'odd', bytearray(b'odd'), memoryview(b'odd')):
            self.assertIs(type(self).current(data, 2), data)

    def test_numpy_and_original_fallback_are_both_exercised(self):
        raw = np.arange(480*6, dtype='<i2').tobytes()
        with patch.object(np, 'frombuffer', wraps=np.frombuffer) as fast:
            self.assertEqual(type(self).current(raw, 6), type(self).reference(raw, 6))
            fast.assert_called_once()
        with patch.dict(self.current_ns, {'_have_numpy': lambda: False}):
            with patch.object(np, 'frombuffer', side_effect=AssertionError('unexpected fast path')):
                self.assertEqual(type(self).current(raw, 6), type(self).reference(raw, 6))

    def test_partial_frame_errors_and_nonbyte_buffers_preserved(self):
        for channels in (1, 3, 6, 8):
            for length in range(1, 128):
                if length % (channels*2) == 0:
                    continue
                for constructor in (bytes, bytearray, memoryview):
                    data = constructor(bytes(length))
                    expected = outcome(type(self).reference, data, channels)
                    self.assertEqual(expected, outcome(type(self).current, data, channels), (channels, length))
                    self.assertEqual(expected[0:2], ('error', struct.error))
        raw = bytearray(range(96))
        unusual = [memoryview(raw)[::2], memoryview(raw).cast('h'),
                   memoryview(raw).cast('B', shape=(8, 12)), np.arange(24, dtype=np.int16)]
        for data in unusual:
            for channels in (1, 3, 6, 8):
                with self.subTest(channels=channels, buffer=repr(data)):
                    self.assertEqual(outcome(type(self).reference, data, channels),
                                     outcome(type(self).current, data, channels))

    def test_unusual_channel_values_keep_original_errors(self):
        for channels in (0, -1, -2, True, False, 1.0, np.int64(1), np.int64(6), sys.maxsize, sys.maxsize+1):
            for data in (b'', bytes(48), bytes(49)):
                self.assertEqual(outcome(type(self).reference, data, channels),
                                 outcome(type(self).current, data, channels), repr(channels))

    def test_actual_run_with_original_oracle_and_control_changes(self):
        reference_mixer = load('qa134_mixer_oracle', 'channel_mix_preoptimization.py')
        reference_core = load('qa134_core_oracle', 'core_before_exact.py')
        reference_audio = load('qa134_output_oracle', 'audio_before_exact.py')
        reference_audio.Processor = reference_core.Processor
        rng = np.random.default_rng(1341203)
        total_frames = 0
        for channels in (1, 2, 6, 8):
            for rate in (44100, 48000, 96000):
                for use_numpy in (True, False):
                    old_mix, new_mix = reference_mixer.ChannelMixer(), ChannelMixer()
                    previous, current = reference_audio.OutputProcessor(), audio.OutputProcessor()
                    mixed_old, mixed_new = [], []
                    controls = []
                    for i in range(8):
                        raw = rng.integers(-32768, 32768, (480, channels), dtype=np.int16).tobytes()
                        c = Controls(bypass=i % 4 == 0, mode='pure' if i % 5 == 0 else 'normal',
                                     strength=i/7, rear=bool(i % 2), lfe=bool(i % 3),
                                     center=bool(i % 4), limiter='soft' if i % 2 else 'hard')
                        controls.append(c)
                        args = (channels, rate, c.rear, c.lfe, c.limiter, c.center)
                        a, b = old_mix.process(raw, *args), new_mix.process(raw, *args)
                        self.assertEqual(a, b)
                        mixed_old.append(np.frombuffer(a, '<i2').reshape(-1, channels))
                        mixed_new.append(np.frombuffer(b, '<i2').reshape(-1, channels))
                    with patch('audio.ORIGINAL', REFERENCE):
                        original = audio.original_namespace()
                    selected = audio.original_namespace()
                    audio.install_duplicate(selected)
                    if not use_numpy:
                        original['_have_numpy'] = selected['_have_numpy'] = lambda: False
                    old_controls, new_controls = iter(controls), iter(controls)
                    expected, old_open = route(original, np.concatenate(mixed_old), rate,
                                               lambda data: previous.process(data, next(old_controls)))
                    actual, new_open = route(selected, np.concatenate(mixed_new), rate,
                                            lambda data: current.process(data, next(new_controls)))
                    self.assertEqual(expected, actual, (channels, rate, use_numpy))
                    self.assertEqual(old_open, new_open)
                    total_frames += 480 * len(controls)
        self.assertEqual(total_frames, 92160)
        print('QA134 original vendor + pre-optimization mixer/filter oracle: 92160 input frames exact')


if __name__ == '__main__':
    unittest.main(verbosity=2)

