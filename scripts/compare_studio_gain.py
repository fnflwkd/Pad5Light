"""Compare settings-only gain to pinned host C++; no envelope/motor processing."""
import hashlib
import json
import platform
import struct
import subprocess
import sys
from datetime import datetime,timezone
from decimal import Decimal,localcontext
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio_gain import studio_gain
from scripts.validation_support import ZIG, fingerprints, compiler_environment

OUT=ROOT/'reports/studio-gain'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    command=[str(ZIG),'c++','-std=c++17','-O2','-nostdlib++','-fno-fast-math',
             '-ffp-contract=off',str(ROOT/'tests/reference/studio/gain_probe.cpp'),
             '-o',str(OUT/'reference.exe')]
    subprocess.run(command, check=True, cwd=ROOT, env=compiler_environment())
    f=np.float32
    gains=[f(1),np.nextafter(f(1),f(2)),f(1.1),f(1.25),f(1.3),f(1.5),f(1.75),
           np.nextafter(f(2),f(1)),f(2)]
    cases=[(i,m,h) for i in range(201) for m in (0,1,2) for h in gains]
    rng=np.random.default_rng(20261201)
    cases += [(int(rng.integers(0,201)),int(rng.integers(0,3)),f(rng.uniform(1,2)))
              for _ in range(2048)]
    cases += [(100,1,f(1.3)),(0,2,f(1)),(200,0,f(2)),(200,2,f(2)),
              (50,1,f(1)),(100,1,f(1.3))]
    with (OUT/'input.bin').open('wb') as stream:
        for i,m,h in cases: stream.write(struct.pack('<2If',i,m,h))
    subprocess.run([str(OUT/'reference.exe'),str(OUT/'input.bin'),str(OUT/'reference.bin')],check=True)
    reference=np.fromfile(OUT/'reference.bin',dtype='<f4').reshape(-1,4)
    candidate=[]
    for i,m,h in cases:
        n=f(i)/f(200); root=np.sqrt(n)
        candidate.append((n,root,n*root,studio_gain(i,h,m)))
    candidate=np.array(candidate,np.float32)
    assert candidate.shape==reference.shape and np.isfinite(reference).all()
    metrics={}
    for col,name in enumerate(('normalized','sqrt','curved','gain')):
        delta=np.abs(candidate[:,col].astype(np.float64)-reference[:,col])
        ulp=np.abs(candidate[:,col].view(np.int32).astype(np.int64)-reference[:,col].view(np.int32))
        idx=int(delta.argmax()); i,m,h=cases[idx]
        metrics[name]=dict(max_abs=float(delta[idx]),max_ulp=int(ulp.max()),
                           case=dict(intensity=i,mode=m,haptics_gain=float(h)),
                           candidate=float(candidate[idx,col]),reference=float(reference[idx,col]))
    # Independent high-precision oracle for all 201 possible sqrt arguments.
    with localcontext() as ctx:
        ctx.prec=80
        for i in range(201):
            n=f(i)/f(200)
            expected=f(float(Decimal(float(n)).sqrt()))
            assert np.sqrt(n)==expected
    passed=bool(np.array_equal(candidate,reference))
    # Deliberately wrong linear curve must be caught by the reference vector.
    wrong=np.array([f(f(i)/f(200)*f(9)*h) if m else f(0) for i,m,h in cases])
    detected=not np.array_equal(wrong,reference[:,3]); assert detected
    files=['studio_gain.py','scripts/compare_studio_gain.py','test_studio_gain.py',
           'tests/reference/studio/gain_probe.cpp','tests/reference/studio/audio.cpp.upstream',
           'tests/reference/studio/LICENSE-MIT.txt','tests/reference/studio/MPL-2.0.txt']
    report=dict(completed_utc=datetime.now(timezone.utc).isoformat(),passed=passed,cases=len(cases),
                grid_cases=201*3*len(gains),random_cases=2048,transition_cases=6,seed=20261201,
                sqrt_decimal_checks=201,negative_control_detected=detected,metrics=metrics,
                python=sys.version,numpy=np.__version__,platform=platform.platform(),command=command,
                compiler=subprocess.check_output([str(ZIG),'version'],text=True).strip(),
                commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                hashes=fingerprints(files),
                input_sha256=hashlib.sha256((OUT/'input.bin').read_bytes()).hexdigest())
    (OUT/'latest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('hashes','command')},indent=2))
    return 0 if passed else 1


if __name__=='__main__':
    raise SystemExit(main())
