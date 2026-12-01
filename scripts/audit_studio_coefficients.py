"""Separate coefficient-library differences from DSP recurrence correctness.

No app changes: host coefficients are injected only under a scoped test patch.
"""
import hashlib
import json
import platform
import struct
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import studio_analysis as dsp
from scripts.validation_support import ZIG, FIELDS, fingerprints, compiler_environment

OUT = ROOT / 'reports/studio-coefficients'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    command = [str(ZIG), 'c++', '-std=c++17', '-O2', '-nostdlib++',
               '-fno-fast-math', '-ffp-contract=off',
               str(ROOT/'tests/reference/studio/lpf_envelope.cpp'),
               '-o', str(OUT/'reference.exe')]
    subprocess.run(command, check=True, cwd=ROOT, env=compiler_environment())
    def native(name, segments):
        with (OUT/f'{name}.in').open('wb') as f:
            for pcm,fc,slope,smooth,on,reset,xo in segments:
                f.write(struct.pack('<9I',len(pcm),fc,slope,smooth,on,reset,xo,100,40))
                f.write(pcm.astype('<i2').tobytes())
        subprocess.run([str(OUT/'reference.exe'),str(OUT/f'{name}.in'),
                        str(OUT/f'{name}.out')],check=True)
        return np.fromfile(OUT/f'{name}.out',dtype='<f4').reshape(-1,len(FIELDS))

    # All valid main frequencies include all valid crossover frequencies.
    sweep = native('sweep', [(np.zeros((1,2),np.int16),fc,12,30,True,True,
                             fc if 30 <= fc <= 200 else 0) for fc in range(20,401)])
    host = {fc:sweep[fc-20,12] for fc in range(20,401)}
    mismatches=[]
    with localcontext() as ctx:
        ctx.prec=80
        for fc in host:
            arg=np.float32(-2)*np.float32(np.pi)*np.float32(fc)/np.float32(48000)
            exp=np.float32(float(Decimal(float(arg)).exp()))
            canonical=np.float32(1)-exp
            assert dsp._coefficient(fc)==canonical
            if 30 <= fc <= 200:
                assert sweep[fc-20,28]==host[fc]
            if host[fc]!=canonical:
                mismatches.append(dict(hz=fc,host=float(host[fc]),canonical=float(canonical),
                                       abs_error=abs(float(host[fc])-float(canonical)),
                                       exponential_ulp=float(np.spacing(exp))))
    affected=[m['hz'] for m in mismatches]
    assert affected, 'Expected pinned host difference absent: review compiler/environment'
    rng=np.random.default_rng(20261201)
    cases=[]
    for fc in affected:
        t=np.arange(480)/48000
        impulse=np.zeros((480,2)); impulse[0]=(.9,-.7)
        step=np.full((480,2),(.65,-.4))
        noise=rng.uniform(-.8,.8,(480,2))
        sine=np.column_stack((.8*np.sin(2*np.pi*fc*t),.6*np.cos(2*np.pi*fc*1.3*t)))
        pcm=np.rint(np.concatenate((impulse,step,noise,sine))*32768).astype(np.int16)
        for slope in (6,12,24):
            for smooth in (0,100):
                for xo in (0,167,197):
                    cases.append((f'{fc}/{slope}/{smooth}/{xo}',[(pcm,fc,slope,smooth,True,True,xo)]))
    # One second each, with a long release tail; both differing split cutoffs.
    for xo in (167,197):
        tail=np.zeros((48000,2),np.int16); tail[:2400]=(24000,-18000)
        cases.append((f'tail/{xo}',[(tail,xo,24,100,True,True,xo)]))
    # State persists through coefficient change, disabled split, OFF and reset.
    cases.append(('transitions',[(pcm,fc,24,100,on,reset,xo) for fc,on,reset,xo in
                  [(167,True,True,197),(197,True,False,0),(281,False,False,167),
                   (298,True,False,197),(371,True,False,167),(167,True,True,167)]]))
    ref=native('response',[segment for _,segments in cases for segment in segments])
    def candidate(segments):
        a=dsp.StudioAnalysis(); rows=[]
        for pcm,fc,slope,smooth,on,reset,xo in segments:
            if reset: a=dsp.StudioAnalysis()
            rows.append(a.process(pcm.astype(np.float32)/32768,fc,slope,smooth,on,
                                  xover=xo,low_gain=100,high_gain=40))
        return np.concatenate(rows)
    results=[]; offset=0; matched_all=True; raw_exact=True
    for name,segments in cases:
        raw=candidate(segments)
        with patch.object(dsp,'_coefficient',side_effect=lambda hz:host[hz]):
            matched=candidate(segments)
        expected=ref[offset:offset+len(raw)]; offset+=len(raw)
        assert np.isfinite(raw).all() and np.isfinite(expected).all()
        exact=np.array_equal(matched,expected)
        matched_all &= exact; raw_exact &= np.array_equal(raw,expected)
        metrics={}
        for col,field in enumerate(FIELDS):
            error=np.abs(raw[:,col].astype(np.float64)-expected[:,col])
            idx=int(np.argmax(error))
            metrics[field]=dict(max_abs=float(error[idx]),rms=float(np.sqrt(np.mean(error**2))),
                                sample=idx,seconds=idx/48000,host=float(expected[idx,col]),
                                candidate=float(raw[idx,col]))
        results.append(dict(case=name,frames=len(raw),matched_coefficients_exact=exact,metrics=metrics))
    assert offset==len(ref)
    # Negative control: a materially wrong coefficient must be detected.
    name,segments=cases[0]
    with patch.object(dsp,'_coefficient',side_effect=lambda hz:np.float32(host[hz]*np.float32(1.01))):
        bad=candidate(segments)
    detected=not np.array_equal(bad,ref[:len(bad)])
    assert detected
    files=['studio_analysis.py','scripts/audit_studio_coefficients.py',
           'scripts/compare_studio_analysis.py','tests/reference/studio/lpf_envelope.cpp',
           'tests/reference/studio/audio.cpp.upstream','test_studio_split.py']
    maxima={field:max((dict(case=r['case'],**r['metrics'][field]) for r in results),
                     key=lambda m:m['max_abs']) for field in FIELDS}
    report=dict(completed_utc=datetime.now(timezone.utc).isoformat(),
                passed=bool(matched_all and detected),raw_host_exact=bool(raw_exact),
                canonical_coefficients_checked=381,coefficient_mismatches=mismatches,
                cases=len(cases),frames=len(ref),matched_coefficients_exact=bool(matched_all),
                negative_control_detected=detected,maxima=maxima,results=results,
                python=sys.version,numpy=np.__version__,platform=platform.platform(),
                compiler=subprocess.check_output([str(ZIG),'version'],text=True).strip(),command=command,
                commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                hashes=fingerprints(files),
                input_sha256=hashlib.sha256((OUT/'response.in').read_bytes()).hexdigest())
    (OUT/'latest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('results','hashes','command','maxima')},indent=2))
    print('Weighted envelope maxima:', maxima['use_env_l'],maxima['use_env_r'])
    return 0 if report['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
