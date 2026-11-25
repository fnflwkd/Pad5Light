"""Byte-exact comparison against the user's pre-change filter and output adapter."""
import importlib.util
import sys
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from core import Controls, Processor, RumbleSample
import audio

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec)
    sys.modules[name]=m;spec.loader.exec_module(m);return m

class ExactOptimizationTests(unittest.TestCase):
    def test_stateful_float_and_pcm_identical(self):
        old=module('baseline_filter',Path(__file__).parent/'tests/fixtures/core_before_exact.py')
        rng=np.random.default_rng(151126)
        a=old.Processor();b=Processor();count=0
        for i in range(1800):
            n=(1,2,17,239,240,241,480,960)[i%8]
            x=rng.uniform(-1,1,(n,2)).astype(np.float32)
            if i%7==0:x[:]=0
            if i%7==1:x[:]=0;x[n//2]=1
            if i%7==2:x[:,0]=np.sin(np.arange(n)*.17);x[:,1]=-x[:,0]
            controls=Controls(strength=(i%101)/100,transient=i%3!=0,background=i%5!=0,mode='pure' if i%11==0 else 'normal',bypass=i%13==0)
            rumble=RumbleSample(timestamp=i*.005,left=.8,valid=i%2==0)
            expected=a.process(x,controls,rumble,i*.005);actual=b.process(x,controls,rumble,i*.005)
            self.assertEqual(expected.tobytes(),actual.tobytes(),f'float block {i}')
            pcm=lambda y:np.tile(np.clip(np.rint(y*32768),-32768,32767).astype('<i2'),(1,2)).tobytes()
            self.assertEqual(pcm(expected),pcm(actual),f'PCM block {i}')
            count+=n
        print(f'Exact filter comparison: {count} frames / 1800 blocks, float and PCM identical')
    def test_output_adapter_and_transitions(self):
        oldcore=module('baseline_output_core',Path(__file__).parent/'tests/fixtures/core_before_exact.py')
        oldaudio=module('baseline_output_audio',Path(__file__).parent/'tests/fixtures/audio_before_exact.py')
        oldaudio.Processor=oldcore.Processor
        a=oldaudio.OutputProcessor();b=audio.OutputProcessor();rng=np.random.default_rng(77)
        for i in range(400):
            n=(1,239,240,241,480,1024)[i%6]
            data=rng.integers(-32768,32768,(n,4),dtype=np.int16).tobytes()
            c=Controls(bypass=i%17<3,mode='pure' if i%19==0 else 'normal',strength=(i%11)/10,transient=i%2==0)
            self.assertEqual(a.process(data,c),b.process(data,c),f'adapter block {i}')
    def test_lazy_initialization(self):
        command="import sys; import audio; from core import Controls; p=audio.OutputProcessor(); assert 'scipy' not in sys.modules; assert p.process(bytes(1920),Controls(bypass=True))==bytes(1920); assert 'scipy' not in sys.modules; p.process(bytes(1920),Controls()); assert 'scipy.signal' in sys.modules"
        subprocess.run([sys.executable,'-c',command],check=True,timeout=30)
    def test_work_arrays_reused_and_output_owned(self):
        p=Processor();a=p.process(np.ones((240,2),np.float32));saved=a.copy();buffers=(id(p._bands),id(p._weighted),id(p._squared))
        p.process(np.zeros((240,2),np.float32))
        self.assertEqual(buffers,(id(p._bands),id(p._weighted),id(p._squared)))
        np.testing.assert_array_equal(a,saved)

if __name__=='__main__':unittest.main()
