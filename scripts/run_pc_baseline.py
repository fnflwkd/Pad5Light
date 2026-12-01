"""Run the reviewed upstream PC regression subset without opening hardware.

Added for xinputlight development; DSP and upstream test bodies are unchanged.
Run with .venv/Scripts/python.exe scripts/run_pc_baseline.py.
"""
import contextlib
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
TESTS = [
    "test_compat",
    "test_channel_mix",
    "test_center",
    "test_optimization",
    "test_exact_optimization",
    "test_process_policy",
    "test_engine_lifecycle",
    "test_engine_pcm_matrix",
    "test_pcm_processing",
    "test_review_fixes.FilterPreparationTests",
    "test_review_final.ReactivationTests",
    # Supplementary core behavior; offline.process_array is not Engine routing.
    "test_core.CoreTests.test_silence_and_tiny",
    "test_core.CoreTests.test_antiphase",
    "test_core.CoreTests.test_module_switches",
    "test_core.CoreTests.test_invalid_audio",
]


def git(*args):
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True, encoding="utf-8"
    ).strip()


def main():
    if not __debug__:
        raise RuntimeError("Offline validation requires assertions; do not use -O/-OO")
    os.chdir(ROOT)  # Upstream fixtures and report paths are relative to the root.
    sys.path.insert(0, str(ROOT))
    report_dir = ROOT / "reports" / "pc-baseline"
    report_dir.mkdir(parents=True, exist_ok=True)
    metadata = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "commit": git("rev-parse", "HEAD"),
        "branch": git("branch", "--show-current"),
        "working_tree": git("status", "--short"),
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "packages": {name: importlib.metadata.version(name) for name in
                     ("numpy", "scipy", "PyAudioWPatch", "hidapi")},
        "selection": TESTS,
        "scope": "Offline PC tests, mocked devices; no hardware or Studio DSP validation",
    }
    log = io.StringIO()
    started = time.perf_counter()
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        suite = unittest.defaultTestLoader.loadTestsFromNames(TESTS)
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    metadata.update(tests_run=result.testsRun, failures=len(result.failures),
                    errors=len(result.errors), skipped=len(result.skipped),
                    successful=result.wasSuccessful(),
                    elapsed_seconds=round(time.perf_counter() - started, 3))
    # Fingerprint loaded local source/tests/fixtures plus the AST-loaded bridge.
    files = {ROOT / "vendor/ds5audio_original.py", ROOT / "requirements.txt",
             Path(__file__).resolve()}
    for module in list(sys.modules.values()):
        filename = getattr(module, "__file__", None)
        if filename:
            path = Path(filename).resolve()
            if path.is_relative_to(ROOT) and ".venv" not in path.parts and path.suffix == ".py":
                files.add(path)
    files.update((ROOT / "tests/fixtures").glob("*.py"))
    metadata["sha256"] = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(files)
    }
    (report_dir / "latest.log").write_text(log.getvalue(), encoding="utf-8")
    (report_dir / "latest.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(log.getvalue(), end="")
    print(f"Evidence: {report_dir}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
