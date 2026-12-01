"""Build pinned host reference and compare independent Python analysis; no devices."""
import hashlib
import json
import platform
import struct
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio_analysis import StudioAnalysis

OUT = ROOT / "reports/studio-analysis"
from scripts.validation_support import ZIG, FIELDS, fingerprints, compiler_environment


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    command = [str(ZIG), "c++", "-std=c++17", "-O2", "-nostdlib++", "-fno-fast-math",
               "-ffp-contract=off", str(ROOT / "tests/reference/studio/lpf_envelope.cpp"),
               "-o", str(OUT / "reference.exe")]
    subprocess.run(command, check=True, cwd=ROOT, env=compiler_environment())
    version = subprocess.check_output([str(ZIG), "version"], text=True).strip()
    rng = np.random.default_rng(20261201)
    n = 2048
    t = np.arange(n) / 48000
    def stereo(l, r):
        return np.rint(np.clip(np.column_stack((l,r)), -1, 32767/32768)*32768).astype("<i2")
    zero = np.zeros(n)
    step = np.where(np.arange(n) < n//2, .5, 0)
    impulse = zero.copy(); impulse[0] = .75
    base = {
        "silence": stereo(zero,zero), "dc": stereo(zero+.5,zero-.5),
        "impulse_left": stereo(impulse,zero), "step_antiphase": stereo(step,-step),
        "noise": rng.integers(-32768,32768,(n,2),dtype=np.int16),
    }
    cases = []
    for fc in (20,60,80,400):
        signals = dict(base)
        for ratio in (.25,1,4):
            signals[f"sine_{ratio}"] = stereo(.7*np.sin(2*np.pi*fc*ratio*t),
                                               .3*np.cos(2*np.pi*fc*ratio*1.3*t))
        for slope in (6,12,24):
            for smooth in (0,30,100):
                for name,pcm in signals.items():
                    cases.append((f"{fc}/{slope}/{smooth}/{name}",
                                  [(pcm,fc,slope,smooth,True,True)]))
    # Changed settings preserve all state; disabled poles freeze; OFF freezes all.
    stream = base["noise"][:480]
    cases.append(("transitions", [
        (stream,60,24,30,True,True), (stream,400,6,100,True,False),
        (stream,20,12,0,False,False), (stream,80,24,30,True,False),
        (stream,80,24,30,True,True)]))
    # Keep all previous single-band cases; add valid split settings.
    cases = [(name, [segment + (0,100,100) for segment in segments]) for name,segments in cases]
    for xo in (30,50,100,200):
        for fc in (20,80,400):
            for slope in (6,12,24):
                for smooth in (0,30,100):
                    for gains in ((100,100),(100,40),(0,100),(100,0),(0,0)):
                        # Composite tone + step + noise, distinct stereo channels.
                        pcm = np.concatenate((base["impulse_left"][:240],base["noise"][:240],
                                              base["step_antiphase"][900:1300],
                                              stereo(.7*np.sin(2*np.pi*xo*t[:480]), .4*np.cos(2*np.pi*xo*4*t[:480]))))
                        cases.append((f"split/{xo}/{fc}/{slope}/{smooth}/{gains}",
                                      [(pcm,fc,slope,smooth,True,True,xo,*gains)]))
    cases.append(("split/transitions", [
        (stream,80,24,30,True,True,50,100,40),
        (stream,20,6,100,True,False,0,0,100),
        (stream,400,12,0,False,False,200,100,0),
        (stream,80,24,30,True,False,30,100,100),
        (stream,80,24,30,True,False,200,0,100),
        (stream,80,24,30,True,True,50,100,40)]))
    # Cover every valid integer main/split cutoff for coefficient parity.
    for fc in range(20,401):
        xo = 30 + (fc - 20) % 171
        cases.append((f"coefficient/{fc}/{xo}",
                      [(base["silence"][:1],fc,12,30,True,True,xo,100,100)]))
    expected = []
    spans = []
    cursor = 0
    with (OUT / "input.bin").open("wb") as f:
        for name, segments in cases:
            candidate = StudioAnalysis()
            rows = []
            for pcm,fc,slope,smooth,on,reset,xo,lg,hg in segments:
                f.write(struct.pack("<9I",len(pcm),fc,slope,smooth,on,reset,xo,lg,hg))
                f.write(pcm.tobytes())
                if reset:
                    candidate = StudioAnalysis()
                rows.append(candidate.process(pcm.astype(np.float32)/np.float32(32768),fc,slope,smooth,on,xover=xo,low_gain=lg,high_gain=hg))
            result = np.concatenate(rows)
            expected.append(result)
            spans.append((name,cursor,cursor+len(result)))
            cursor += len(result)
    subprocess.run([str(OUT/"reference.exe"),str(OUT/"input.bin"),str(OUT/"reference.bin")],check=True)
    ref = np.fromfile(OUT/"reference.bin",dtype="<f4").reshape(-1,len(FIELDS))
    got = np.concatenate(expected)
    if ref.shape != got.shape or not np.isfinite(ref).all() or not np.isfinite(got).all():
        raise AssertionError("invalid reference/candidate output")
    delta = np.abs(ref.astype(np.float64)-got)
    # ULP distance across signed zero, using monotonic integer ordering.
    def ordered(x):
        bits = x.view(np.int32).astype(np.int64)
        return np.where(bits < 0, -2147483648-bits, bits)
    ulp = np.abs(ordered(ref)-ordered(got))
    relative = np.divide(delta,np.abs(ref),out=np.zeros_like(delta),where=ref!=0)
    metrics = {}
    for col,field in enumerate(FIELDS):
        idx = int(np.argmax(delta[:,col]))
        name,start,_ = next(s for s in spans if s[1] <= idx < s[2])
        metrics[field] = dict(max_abs=float(delta[idx,col]),max_relative=float(relative[:,col].max()),
                              max_ulp=int(ulp[:,col].max()),case=name,sample=idx-start,
                              reference=float(ref[idx,col]),candidate=float(got[idx,col]),
                              nonzero_against_zero=int(np.count_nonzero((ref[:,col]==0)&(got[:,col]!=0))))
    # Block invariance for fixed settings; transitions are compared above.
    chunk_checks = 0
    for size in (1,17,48,239,240,480,"mixed"):
        for slope in (6,12,24):
            pcm = base["noise"].astype(np.float32)/np.float32(32768)
            whole = StudioAnalysis().process(pcm,80,slope,30)
            candidate = StudioAnalysis(); parts=[]; i=0; k=0
            while i < len(pcm):
                count = (1,17,48,239,240,480)[k%6] if size=="mixed" else size
                parts.append(candidate.process(pcm[i:i+count],80,slope,30))
                i += count; k += 1
            assert whole.tobytes() == np.concatenate(parts).tobytes()
            chunk_checks += 1
    # Boundary/semantic assertions independent of native comparison.
    silent = StudioAnalysis().process(np.zeros((20,2),np.float32))
    assert not silent[:,:12].any()
    left = StudioAnalysis().process(base["impulse_left"].astype(np.float32)/32768)
    assert not left[:,[1,3,5,7,9,11]].any()
    candidate = StudioAnalysis()
    candidate.process(stream.astype(np.float32)/32768,60,24,30)
    before = candidate.poles.copy(),candidate.envelope.copy()
    candidate.process(stream.astype(np.float32)/32768,60,24,30,False)
    np.testing.assert_array_equal(before[0],candidate.poles)
    np.testing.assert_array_equal(before[1],candidate.envelope)
    invalid = 0
    for kwargs in (dict(cutoff=19),dict(cutoff=401),dict(slope=18),dict(smooth=101),dict(xover=29),dict(xover=201),dict(low_gain=-1),dict(high_gain=101)):
        try:
            candidate.process(np.zeros((1,2),np.float32),**kwargs)
        except ValueError:
            invalid += 1
    assert invalid == 8
    for bad in (np.zeros((2,4),np.float32), np.zeros((2,2),np.float64),
                np.full((2,2),np.nan,np.float32), np.full((2,2),2,np.float32)):
        try:
            candidate.process(bad)
        except ValueError:
            invalid += 1
    assert invalid == 12
    # Initial strict contract: exact host float32 parity. Never widen automatically.
    passed = bool(np.array_equal(ref,got))
    files = ["studio_analysis.py","scripts/compare_studio_analysis.py",
             "tests/reference/studio/lpf_envelope.cpp","tests/reference/studio/audio.cpp.upstream",
             "tests/reference/studio/LICENSE-MIT.txt","tests/reference/studio/MPL-2.0.txt"]
    report = dict(passed=passed,contract="exact float32 values on pinned host",
                  completed_utc=datetime.now(timezone.utc).isoformat(),
                  cases=len(cases),frames=len(ref),chunk_checks=chunk_checks,
                  seed=20261201,python=sys.version,numpy=np.__version__,platform=platform.platform(),
                  compiler=version,command=command,
                  commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
                  metrics=metrics,
                  hashes=fingerprints(files),
                  input_sha256=hashlib.sha256((OUT/"input.bin").read_bytes()).hexdigest())
    (OUT/"latest.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k in ("passed","cases","frames","chunk_checks","metrics")},indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
