"""Offline wiring/timing experiment. No capture, device output or DSP duplication.

Existing algorithms retain their own licenses. This harness only calls them.
Input is already channel-mixed/resampled 48kHz int16 stereo PCM.
"""
import hashlib
import ast
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime,timezone
from dataclasses import dataclass
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core import Controls,Processor
from pcm_processing import suppress_stereo_pcm
from studio_analysis import StudioAnalysis,StudioGate,validate_analysis_settings,validate_gate_settings
from studio_gain import studio_gain
from scripts.validation_support import fingerprints

OUT=ROOT/'reports/analysis-blocks'


@dataclass(frozen=True)
class Settings:
    cutoff:int=80
    slope:int=24
    smooth:int=30
    xover:int=50
    low_gain:int=100
    high_gain:int=40
    gate:int=30
    intensity:int=100
    haptics_gain:float=1.3
    mode:int=1

    def __post_init__(self):
        studio_gain(self.intensity,self.haptics_gain,self.mode)
        validate_analysis_settings(self.cutoff,self.slope,self.smooth,self.mode>0,
                                   self.xover,self.low_gain,self.high_gain)
        validate_gate_settings(self.gate,self.mode>0)


class AnalysisExperiment:
    """Test-only normal/bypass adapter; no production failure/lifecycle policy.

    Settings are valid snapshots applied at each packet boundary. PC bypass
    resumes with a new Processor; Studio states survive bypass and mode OFF.
    Gain is returned separately and is not multiplied into an output waveform.
    """
    def __init__(self):
        self.processor=None
        self.was_bypass=False
        self.analysis=StudioAnalysis()
        self.gate=StudioGate()

    def prepare(self,controls):
        if not controls.bypass and self.processor is None:
            self.processor=Processor()

    def process(self,pcm,controls,settings):
        if not isinstance(settings,Settings):
            raise ValueError('experiment requires a validated Settings snapshot')
        if (not isinstance(pcm,np.ndarray) or pcm.dtype!=np.int16
                or pcm.ndim!=2 or pcm.shape[1]!=2 or len(pcm)==0):
            raise ValueError('experiment expects nonempty int16 stereo at 48kHz')
        if controls.mode!='normal':
            raise ValueError('experiment only supports normal/bypass PC policy')
        start=time.perf_counter_ns(); tick=start; timings={}
        x=pcm.astype(np.float32)/np.float32(32768)
        now=time.perf_counter_ns(); timings['decode']=now-tick; tick=now
        if controls.bypass:
            filtered=x
        else:
            if self.processor is None or self.was_bypass:
                self.processor=Processor()
            filtered=suppress_stereo_pcm(x,controls,self.processor)
        self.was_bypass=controls.bypass
        now=time.perf_counter_ns(); timings['pc_suppression']=now-tick; tick=now
        # Preserve DS5Light output quantization before Studio DSP. Bypass is exact.
        quantized=pcm.copy() if controls.bypass else np.clip(np.rint(filtered*32768),-32768,32767).astype('<i2')
        studio_pcm=quantized.astype(np.float32)/np.float32(32768)
        now=time.perf_counter_ns(); timings['quantize_decode']=now-tick; tick=now
        active=settings.mode>0
        analysis=self.analysis.process(studio_pcm,settings.cutoff,settings.slope,settings.smooth,active,
                                       xover=settings.xover,low_gain=settings.low_gain,high_gain=settings.high_gain)
        now=time.perf_counter_ns(); timings['studio_analysis']=now-tick; tick=now
        gate=self.gate.process(analysis[:,26:28],settings.gate,enabled=active)
        now=time.perf_counter_ns(); timings['gate']=now-tick; tick=now
        gain=studio_gain(settings.intensity,settings.haptics_gain,settings.mode)
        now=time.perf_counter_ns(); timings['settings_gain']=now-tick
        timings['total']=now-start
        return dict(pcm=quantized,analysis=analysis,gate=gate,gain=gain,timings_ns=timings)


def verify():
    # Independent preserved pre-extraction adapter checks PC wiring and resets.
    path=ROOT/'tests/fixtures/audio_before_exact.py'
    # Load only the preserved adapter class, never fixture transport imports.
    tree=ast.parse(path.read_text(encoding='utf-8'))
    adapter=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='OutputProcessor')
    namespace={'np':np,'Processor':Processor,'time':time}
    exec(compile(ast.Module(body=[adapter],type_ignores=[]),str(path),'exec'),namespace)
    reference=namespace['OutputProcessor'](); experiment=AnalysisExperiment()
    rng=np.random.default_rng(62)
    analysis=StudioAnalysis(); gate=StudioGate(); pcs=[]; packet_checks=0
    for j in range(12):
        size=(48,120,240,480,960,239)[j%6]
        pcm=rng.integers(-32768,32768,(size,2),dtype=np.int16)
        controls=Controls(bypass=j in (3,4,8),strength=(j%3)*.3)
        settings=Settings(mode=(0,1,2)[j%3],xover=0 if j%2 else 50,gate=0 if j==4 else 30)
        saved=pcm.copy(); result=experiment.process(pcm,controls,settings)
        expected=reference.process(np.tile(pcm,(1,2)).tobytes(),controls)
        expected=np.frombuffer(expected,dtype='<i2').reshape(-1,4)[:,:2]
        assert result['pcm'].tobytes()==expected.tobytes()
        np.testing.assert_array_equal(saved,pcm)
        a=analysis.process(expected.astype(np.float32)/32768,settings.cutoff,settings.slope,settings.smooth,
                           settings.mode>0,xover=settings.xover,high_gain=settings.high_gain)
        g=gate.process(a[:,26:28],settings.gate,enabled=settings.mode>0)
        np.testing.assert_array_equal(result['analysis'],a)
        np.testing.assert_array_equal(result['gate'],g)
        assert result['gain']==studio_gain(settings.intensity,settings.haptics_gain,settings.mode)
        pcs.append(expected.copy()); packet_checks+=1
    # Only downstream splitting is guaranteed invariant: PC packet boundaries stay fixed.
    fixed=np.concatenate(pcs).astype(np.float32)/32768
    a=StudioAnalysis().process(fixed,80,24,30,xover=50,high_gain=40)
    g=StudioGate().process(a[:,26:28],30)
    for size in (1,17,48,239,240,480,960):
        aa=StudioAnalysis(); gg=StudioGate(); rows=[]
        for offset in range(0,len(fixed),size):
            ar=aa.process(fixed[offset:offset+size],80,24,30,xover=50,high_gain=40)
            rows.append(np.column_stack((ar,gg.process(ar[:,26:28],30))))
        assert np.concatenate(rows).tobytes()==np.column_stack((a,g)).tobytes()
    # Measure, do not conceal, PC statistical dependence on input packet size.
    raw=rng.integers(-32768,32768,(1920,2),dtype=np.int16).astype(np.float32)/32768
    def pc(size):
        proc=Processor(); return np.concatenate([suppress_stereo_pcm(raw[i:i+size],Controls(),proc)
                                                for i in range(0,len(raw),size)])
    base=pc(480)
    diffs={str(n):float(np.max(np.abs(pc(n)-base))) for n in (48,120,240,480,960)}
    assert diffs['240']==0 and diffs['960']==0
    assert diffs['48']>0 and diffs['120']>0
    assert not {'audio','pyaudiowpatch','hid','runtime_guard','studio_slots'} & sys.modules.keys()
    return dict(packet_reference_checks=packet_checks,downstream_chunk_checks=7,
                pc_packet_max_abs_vs_480=diffs,transport_modules_absent=True)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    started=time.perf_counter_ns(); first=AnalysisExperiment(); first.prepare(Controls())
    first_prepare_ms=(time.perf_counter_ns()-started)/1e6
    correctness=verify()
    rng=np.random.default_rng(20261201); measurements=[]
    for frames in (48,120,240,480,960):
        for bypass in (False,True):
            for split in (False,True):
                # Four signal packets avoid timing a single all-zero steady state.
                t=np.arange(frames)/48000
                signals=[np.zeros((frames,2),np.int16),
                         rng.integers(-20000,20000,(frames,2),dtype=np.int16),
                         np.rint(np.column_stack((.6*np.sin(2*np.pi*60*t),.4*np.sin(2*np.pi*120*t)))*32768).astype(np.int16),
                         np.full((frames,2),(16000,-8000),np.int16)]
                controls=Controls(bypass=bypass)
                settings=Settings(xover=50 if split else 0,gate=30 if split else 0)
                experiment=AnalysisExperiment()
                start=time.perf_counter_ns(); experiment.prepare(controls)
                prepare_ms=(time.perf_counter_ns()-start)/1e6
                cold=experiment.process(signals[0],controls,settings)['timings_ns']
                for k in range(5): experiment.process(signals[k%4],controls,settings)
                records=[experiment.process(signals[k%4],controls,settings)['timings_ns'] for k in range(40)]
                budget_ms=frames/48
                stages={}
                for field in records[0]:
                    values=np.array([r[field] for r in records])/1e6
                    stages[field]=dict(median_ms=float(np.median(values)),p95_ms=float(np.percentile(values,95)),
                                       max_ms=float(values.max()))
                measurements.append(dict(frames=frames,pc_bypass=bypass,split_and_gate=split,
                                         samples=40,warmup=5,prepare_ms=prepare_ms,
                                         first_block_ms=cold['total']/1e6,audio_duration_ms=budget_ms,
                                         over_budget=sum(r['total']/1e6>budget_ms for r in records),
                                         median_realtime_ratio=stages['total']['median_ms']/budget_ms,stages=stages))
    files=['scripts/benchmark_analysis_blocks.py','pcm_processing.py','core.py','studio_analysis.py',
           'studio_gain.py','tests/fixtures/audio_before_exact.py']
    report=dict(completed_utc=datetime.now(timezone.utc).isoformat(),correctness=correctness,
                seed=20261201,first_processor_prepare_ms=first_prepare_ms,measurements=measurements,
                platform=platform.platform(),processor=platform.processor(),python=sys.version,numpy=np.__version__,
                scipy=sys.modules['scipy'].__version__,clock=time.get_clock_info('perf_counter')._asdict()
                if hasattr(time.get_clock_info('perf_counter'),'_asdict') else vars(time.get_clock_info('perf_counter')),
                commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                hashes=fingerprints(files),
                limitations='Instrumented offline diagnostic allocations included; no capture/scheduling/output. Not a real-time guarantee.')
    (OUT/'latest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(correctness,indent=2))
    for r in measurements:
        print(r['frames'],'bypass',r['pc_bypass'],'split/gate',r['split_and_gate'],
              'median ms',round(r['stages']['total']['median_ms'],3),'ratio',round(r['median_realtime_ratio'],2),
              'late',r['over_budget'])


if __name__=='__main__':
    main()
