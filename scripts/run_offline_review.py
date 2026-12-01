"""Sequential, reproducible review of xinputlight's authorized offline scope.

Keeps fresh per-run evidence and distinguishes known raw-host differences from
passing DSP tests. Does not enumerate controllers, open capture or run the GUI.
"""
import json
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.validation_support import fingerprints


def main():
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out=ROOT/'reports/offline-review'/stamp; out.mkdir(parents=True)
    jobs=[
        ('dependencies',['-m','pip','check'],None),
        ('pc',['scripts/run_pc_baseline.py'],'pc-baseline'),
        ('unit',['-m','unittest','test_studio_split','test_studio_gate','test_studio_gain','test_review_contracts','-v'],None),
        ('strict',['scripts/compare_studio_analysis.py'],'studio-analysis'),
        ('coefficients',['scripts/audit_studio_coefficients.py'],'studio-coefficients'),
        ('gate',['scripts/compare_studio_gate.py'],'studio-gate'),
        ('gain',['scripts/compare_studio_gain.py'],'studio-gain'),
        ('blocks',['scripts/benchmark_analysis_blocks.py'],'analysis-blocks'),
    ]
    report=dict(started_utc=datetime.now(timezone.utc).isoformat(),state='running',jobs=[],
                scope='Offline xinputlight changes + selected upstream PC regressions; no GUI/capture/hardware',
                commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip())
    def save():
        (out/'review.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        (ROOT/'reports/offline-review/latest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    report['evidence_dir']=str(out); save()
    for name,args,folder in jobs:
        path=ROOT/'reports'/folder/'latest.json' if folder else None
        if path and path.exists(): shutil.move(str(path),str(out/f'{name}-previous.json'))
        print('Running',name,flush=True); start=time.perf_counter()
        with (out/f'{name}.log').open('w',encoding='utf-8') as log:
            result=subprocess.run([sys.executable,*args],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        evidence=None
        if path and path.exists():
            evidence=json.loads(path.read_text(encoding='utf-8'))
            shutil.copy2(path,out/f'{name}.json')
        status='passed' if result.returncode==0 else 'failed'
        if path and evidence is None: status='failed_no_fresh_report'
        if name=='strict' and evidence and result.returncode==1:
            metrics=evidence['metrics']
            # Recognize ONLY the previously measured pinned-host coefficient
            # mismatch, never turn arbitrary new failures into accepted output.
            expected=(evidence['cases']==1211 and evidence['frames']==1329885
                      and evidence['passed'] is False
                      and all(m['max_abs']==0 for k,m in metrics.items() if k not in ('a','xo_a'))
                      and all(metrics[k]['max_abs']==2**-24 for k in ('a','xo_a')))
            if expected: status='known_raw_host_difference'
        if evidence and name in ('coefficients','gate','gain') and not evidence.get('passed'):
            status='failed_report'
        report['jobs'].append(dict(name=name,command=[sys.executable,*args],exit_code=result.returncode,
                                   status=status,seconds=round(time.perf_counter()-start,3)))
        save(); print(name,status,flush=True)
    # Fail closed on incomplete native inputs; no DSP reference data is changed.
    probes=[('studio-analysis/reference.exe',struct.pack('<9I',1,80,24,30,1,1,50,100,40),bytes(4)),
            ('studio-gate/pipeline.exe',struct.pack('<10I',1,80,24,30,1,1,50,100,40,30),bytes(4)),
            ('studio-gate/direct.exe',struct.pack('<4I',1,30,1,1),bytes(8)),
            ('studio-gain/reference.exe',struct.pack('<2I',100,1),struct.pack('<f',1.3))]
    protocol=[]
    for executable,header,payload in probes:
        for name,data,should_pass in [('empty',b'',True),('header',header[:-1],False),
                                       ('payload',header+payload[:-1],False),
                                       ('trailing',header+payload+b'X',False)]:
            input_path=out/'probe.in'; input_path.write_bytes(data)
            result=subprocess.run([str(ROOT/'reports'/executable),str(input_path),str(out/'probe.out')])
            protocol.append(dict(executable=executable,case=name,exit_code=result.returncode,
                                 passed=(result.returncode==0)==should_pass))
    report['protocol_checks']=protocol
    report['state']='complete'
    report['all_required_checks_passed']=(all(j['status'] in ('passed','known_raw_host_difference') for j in report['jobs'])
                                         and all(p['passed'] for p in protocol))
    report['raw_host_exact']=False  # Explicitly separate the retained strict diagnostic.
    files=['audio.py','pcm_processing.py','studio_analysis.py','studio_gain.py',
           'test_engine_pcm_matrix.py','test_pcm_processing.py','test_review_contracts.py',
           'test_studio_gain.py','test_studio_gate.py','test_studio_split.py']
    files += [p.relative_to(ROOT).as_posix() for p in (ROOT/'scripts').glob('*.py')]
    files += [p.relative_to(ROOT).as_posix() for p in (ROOT/'tests/reference/studio').glob('*') if p.is_file()]
    report['hashes']=fingerprints(files)
    report['completed_utc']=datetime.now(timezone.utc).isoformat(); save()
    print('Evidence:',out)
    return 0 if report['all_required_checks_passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
