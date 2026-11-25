"""Serial offline computation benchmark; not device latency or whole-app CPU."""
import hashlib,json,os,platform,statistics,time
from pathlib import Path
import numpy as np,scipy
from audio import OutputProcessor,original_namespace,install_duplicate
from core import Controls
from channel_mix import ChannelMixer
from test_optimization import load

def run():
    pre=load('prebench','channel_mix_preoptimization.py')
    rng=np.random.default_rng(428);results=[]
    for channels in (2,6,8):
        for policy in ('hard','soft') if channels!=2 else ('hard',):
            data=[rng.integers(-22000,22000,(480,channels),dtype=np.int16).tobytes() for _ in range(32)]
            samples={name:[] for name in ('baseline','selected')}
            for repeat in range(8):
                for name in (('baseline','selected') if repeat%2==0 else ('selected','baseline')):
                    mixer=(pre.ChannelMixer if name=='baseline' else ChannelMixer)();out=OutputProcessor();ns=original_namespace()
                    if name=='selected':install_duplicate(ns)
                    def block(i):
                        pcm=mixer.process(data[i%len(data)],channels,48000,True,True,policy,True)
                        stereo=np.frombuffer(pcm,'<i2').reshape(-1,channels)[:,:2].copy().tobytes()
                        return out.process(ns['map_stereo_to_4ch'](stereo,'duplicate'),Controls())
                    for i in range(30):block(i)
                    cpu=time.process_time();wall=time.perf_counter();times=[]
                    for i in range(250):
                        start=time.perf_counter_ns();block(i);times.append((time.perf_counter_ns()-start)/1e6)
                    samples[name].append(dict(wall_ms=(time.perf_counter()-wall)*1000/250,cpu_ms=(time.process_time()-cpu)*1000/250,p95_ms=float(np.percentile(times,95)),p99_ms=float(np.percentile(times,99))))
            summary={k:{metric:statistics.median(x[metric] for x in v) for metric in v[0]} for k,v in samples.items()}
            summary['wall_reduction_percent']=100*(1-summary['selected']['wall_ms']/summary['baseline']['wall_ms'])
            results.append(dict(channels=channels,limiter=policy,summary=summary,repeats=samples))
    report=dict(kind='offline serial 48kHz/480; no device I/O',environment=dict(platform=platform.platform(),python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__),hashes={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in ('audio.py','channel_mix.py','core.py','stereo_duplicate.py','tests/fixtures/channel_mix_preoptimization.py')},results=results)
    Path('reports').mkdir(exist_ok=True);Path('reports/offline_benchmark.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps([{k:r[k] for k in ('channels','limiter','summary')} for r in results],indent=2))
if __name__=='__main__':run()
