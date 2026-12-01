"""Gate reference, state transitions, and coefficient sensitivity; no devices."""
import hashlib
import json
import platform
import struct
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import studio_analysis as dsp
from scripts.validation_support import ZIG, fingerprints, compiler_environment

OUT=ROOT/'reports/studio-gate'
F=np.float32


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    commands=[]
    for name,source,flags in [('direct','gate_probe.cpp',[]),
                              ('pipeline','lpf_envelope.cpp',['-DSTUDIO_GATE_REFERENCE']),
                              ('legacy','lpf_envelope.cpp',[])]:
        command=[str(ZIG),'c++','-std=c++17','-O2','-nostdlib++','-fno-fast-math',
                 '-ffp-contract=off',*flags,str(ROOT/'tests/reference/studio'/source),
                 '-o',str(OUT/f'{name}.exe')]
        subprocess.run(command, check=True, cwd=ROOT, env=compiler_environment()); commands.append(command)
    def execute(name, rows):
        subprocess.run([str(OUT/f'{name}.exe'),str(OUT/f'{name}.in'),str(OUT/f'{name}.out')],check=True)
        return np.fromfile(OUT/f'{name}.out',dtype='<f4').reshape(-1,rows)

    # Every valid gate plus float32 neighbors around lower/upper knee boundaries.
    cases=[]
    for gate in range(101):
        threshold=F(gate)*F(.001); top=threshold+F(.04)
        points=[F(0),np.nextafter(threshold,F(0)),threshold,np.nextafter(threshold,F(1)),
                threshold+F(.02),np.nextafter(top,F(0)),top,np.nextafter(top,F(1)),F(.9)]
        env=np.repeat(np.column_stack((points,points[::-1])).astype(np.float32),32,axis=0)
        cases.append((f'direct/{gate}',[(env,gate,True,True)]))
    env=np.tile(np.array([[.09,.01],[.01,.09]],np.float32),(120,1))
    cases.append(('direct/transitions',[(env,g,on,reset) for g,on,reset in
                  [(30,True,True),(0,True,False),(100,False,False),(100,True,False),
                   (1,True,False),(30,True,True)]]))
    direct_expected=[]
    with (OUT/'direct.in').open('wb') as f:
        for name,segments in cases:
            state=dsp.StudioGate()
            for env,g,on,reset in segments:
                if reset: state=dsp.StudioGate()
                f.write(struct.pack('<4I',len(env),g,on,reset)); f.write(env.astype('<f4').tobytes())
                direct_expected.append(state.process(env,g,enabled=on))
    direct=execute('direct',4); direct_candidate=np.concatenate(direct_expected)
    direct_exact=np.array_equal(direct,direct_candidate)

    # Obtain host coefficients without changing either recurrence implementation.
    with (OUT/'legacy.in').open('wb') as f:
        for hz in range(20,401):
            f.write(struct.pack('<9I',1,hz,12,30,1,1,0,100,40)); f.write(bytes(4))
    coefficients=execute('legacy',29)
    host={hz:coefficients[hz-20,12] for hz in range(20,401)}
    scenarios=[]
    for fc in (167,197,281,298,318,371):
        for slope in (6,24):
            for xo in (0,167):
                for gate in (1,30,100):
                    threshold=F(gate)*F(.001)
                    # Slowly approach, cross and leave both gate boundaries.
                    values=np.concatenate((np.linspace(0,float(threshold)+.06,720),
                                           np.linspace(float(threshold)+.06,0,720)))
                    pcm=np.rint(np.column_stack((values,-values[::-1]))*32768).astype('<i2')
                    scenarios.append((f'{fc}/{slope}/{xo}/{gate}',[(pcm,fc,slope,xo,gate,True,True)]))
    scenarios.append(('pipeline/transitions',[(pcm,fc,24,xo,g,on,reset) for fc,xo,g,on,reset in
                      [(167,197,30,True,True),(197,0,0,True,False),(281,167,100,False,False),
                       (298,197,100,True,False),(371,167,1,True,False),(167,167,30,True,True)]]))
    with (OUT/'pipeline.in').open('wb') as f:
        for name,segments in scenarios:
            for pcm,fc,slope,xo,g,on,reset in segments:
                f.write(struct.pack('<10I',len(pcm),fc,slope,30,on,reset,xo,100,40,g))
                f.write(pcm.tobytes())
    reference=execute('pipeline',33)
    def candidate(segments):
        a=dsp.StudioAnalysis(); gate=dsp.StudioGate(); rows=[]
        for pcm,fc,slope,xo,g,on,reset in segments:
            if reset: a=dsp.StudioAnalysis(); gate=dsp.StudioGate()
            analysis=a.process(pcm.astype(np.float32)/32768,fc,slope,30,on,xover=xo,high_gain=40)
            rows.append(np.column_stack((analysis,gate.process(analysis[:,26:28],g,enabled=on))))
        return np.concatenate(rows)
    offset=0; matched_all=True; raw_exact=True; metrics=[]
    for name,segments in scenarios:
        raw=candidate(segments)
        with patch.object(dsp,'_coefficient',side_effect=lambda hz:host[hz]):
            matched=candidate(segments)
        ref=reference[offset:offset+len(raw)]; offset+=len(raw)
        assert np.isfinite(raw).all() and np.isfinite(ref).all()
        exact=np.array_equal(matched,ref); matched_all &= exact
        raw_exact &= np.array_equal(raw,ref)
        row=dict(case=name,matched_exact=exact,fields={})
        for field,col in [('gain_l',29),('gain_r',30),('gated_l',31),('gated_r',32)]:
            err=np.abs(raw[:,col].astype(np.float64)-ref[:,col]); idx=int(err.argmax())
            row['fields'][field]=dict(max_abs=float(err[idx]),rms=float(np.sqrt(np.mean(err**2))),
                                     sample=idx,host=float(ref[idx,col]),candidate=float(raw[idx,col]))
        # Count region disagreement at the knee, not just nonzero output samples.
        region_mismatches=0; start=0
        for pcm,fc,slope,xo,g,on,reset in segments:
            stop=start+len(pcm)
            if on and g:
                t=F(g)*F(.001)
                def region(x):
                    target=(x-t)/F(.04)
                    return (target>0).astype(np.int8)+(target>=1).astype(np.int8)
                region_mismatches+=int(np.count_nonzero(region(raw[start:stop,26:28]) !=
                                                         region(ref[start:stop,26:28])))
            start=stop
        row['knee_region_disagreements']=region_mismatches
        metrics.append(row)
    # Existing legacy path remains byte-identical to previous captured reference.
    old=ROOT/'reports/studio-coefficients'
    legacy_checked=False
    if (old/'response.in').exists() and (old/'response.out').exists():
        subprocess.run([str(OUT/'legacy.exe'),str(old/'response.in'),str(OUT/'legacy-regression.out')],check=True)
        assert (OUT/'legacy-regression.out').read_bytes()==(old/'response.out').read_bytes()
        legacy_checked=True
    # Wrong initial Gate state must not pass the direct reference comparison.
    wrong=dsp.StudioGate(); wrong.gain[:]=1
    test_env=cases[1][1][0][0]
    assert not np.array_equal(wrong.process(test_env,1),direct[len(test_env):2*len(test_env)])
    files=['studio_analysis.py','scripts/compare_studio_gate.py','scripts/compare_studio_analysis.py',
           'tests/reference/studio/lpf_envelope.cpp','tests/reference/studio/gate_reference.h',
           'tests/reference/studio/gate_probe.cpp','tests/reference/studio/audio.cpp.upstream']
    report=dict(completed_utc=datetime.now(timezone.utc).isoformat(),passed=bool(direct_exact and matched_all),
                direct_cases=len(cases),direct_frames=len(direct),direct_exact=bool(direct_exact),
                pipeline_cases=len(scenarios),pipeline_frames=len(reference),matched_exact=bool(matched_all),
                raw_host_exact=bool(raw_exact),legacy_bytes_checked=legacy_checked,negative_control_detected=True,
                metrics=metrics,knee_region_disagreements=sum(r['knee_region_disagreements'] for r in metrics),
                maxima={field:max((dict(case=r['case'],**r['fields'][field]) for r in metrics),
                                  key=lambda v:v['max_abs']) for field in ('gain_l','gain_r','gated_l','gated_r')},
                platform=platform.platform(),python=sys.version,numpy=np.__version__,commands=commands,
                compiler=subprocess.check_output([str(ZIG),'version'],text=True).strip(),
                commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                hashes=fingerprints(files),
                inputs={name:hashlib.sha256((OUT/f'{name}.in').read_bytes()).hexdigest()
                        for name in ('direct','pipeline','legacy')})
    (OUT/'latest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('metrics','commands','hashes','inputs')},indent=2))
    return 0 if report['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
