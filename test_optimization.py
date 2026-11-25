"""Actual application modules versus preserved pre-optimization / v0.9.8 fixtures."""
import importlib.util,struct,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from audio import original_namespace,install_duplicate,OutputProcessor
from channel_mix import ChannelMixer
from core import Controls
from test_compat import route

def load(name,file):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).parent/'tests/fixtures'/file)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

class DuplicationTests(unittest.TestCase):
    def test_bytes_errors_ownership_and_other_modes(self):
        old=original_namespace();new=original_namespace();install_duplicate(new)
        rng=np.random.default_rng(62)
        for n in (0,1,2,239,240,479,480,481,1024,4096):
            raw=rng.integers(-32768,32768,(n,2),dtype=np.int16).tobytes()
            for data in (raw,bytearray(raw),memoryview(raw)):
                expected=old['map_stereo_to_4ch'](data,'duplicate');actual=new['map_stereo_to_4ch'](data,'duplicate')
                self.assertEqual(expected,actual);new['map_stereo_to_4ch'](bytes(len(data)),'duplicate');self.assertEqual(expected,actual)
            for mode in ('front','rear','mono_all'):
                self.assertEqual(old['map_stereo_to_4ch'](raw,mode),new['map_stereo_to_4ch'](raw,mode))
        for length in range(1,100):
            if length%4==0:continue
            for data in (bytes(length),bytearray(length),memoryview(bytes(length))):
                errors=[]
                for ns in (old,new):
                    try:ns['map_stereo_to_4ch'](data,'duplicate')
                    except Exception as exc:errors.append((type(exc),str(exc)))
                self.assertEqual(len(errors),2);self.assertEqual(errors[0],errors[1]);self.assertIs(errors[0][0],struct.error)
    def test_actual_namespace_run_invokes_new_mapper(self):
        ns=original_namespace();dup=install_duplicate(ns)
        x=np.random.default_rng(13).integers(-32768,32768,(960,2),dtype=np.int16)
        with patch.object(dup,'process',wraps=dup.process) as mapped:
            actual,_=route(ns,x,48000);self.assertEqual(mapped.call_count,2)
        expected,_=route(original_namespace(),x,48000);self.assertEqual(actual,expected)

class MixerEquivalenceTests(unittest.TestCase):
    def test_stateful_campaign_and_pipeline(self):
        old=load('mix098','channel_mix_098.py');pre=load('mixpre','channel_mix_preoptimization.py')
        rng=np.random.default_rng(940)
        for ch in (2,6,8):
            ref=(pre if ch==8 else old).ChannelMixer();actual=ChannelMixer();op=OutputProcessor();np_=OutputProcessor()
            ns=original_namespace();dup=install_duplicate(ns);reference=original_namespace()
            for i in range(350):
                n=(0,1,2,239,240,480,481,960)[i%8];rate=(44100,48000,96000)[i%3]
                x=rng.integers(-32768,32768,(n,ch),dtype=np.int16)
                if i%9==0:x[:]=0
                elif i%9==1:x[:]=32767
                elif i%9==2:x[:]=-32768
                elif i%9==3:x[:]=rng.integers(-2,3,x.shape,dtype=np.int16)
                args=(ch,rate,bool(i//7%2),bool(i//11%2),'soft' if i//13%2 else 'hard')
                a=ref.process(x.tobytes(),*args,center=bool(i//17%2));b=actual.process(x.tobytes(),*args,center=bool(i//17%2))
                self.assertEqual(a,b,(ch,i))
                for key in ('rear','lfe','center','gain','soft_mix'):self.assertEqual(getattr(ref,key),getattr(actual,key),(ch,i,key))
                stereo=np.frombuffer(a,'<i2').reshape(-1,ch)[:,:2].copy().tobytes()
                # Same resampler, clock call order, original OutputProcessor and core.
                stereo=reference['resample_stereo'](stereo,rate,48000)
                four=reference['map_stereo_to_4ch'](stereo,'duplicate');new_four=dup.process(stereo)
                c=Controls(bypass=i%23==0,mode='pure' if i%31==0 else 'normal',strength=(i%11)/10)
                with patch('audio.time.perf_counter',return_value=i*.02):out=op.process(four,c)
                with patch('audio.time.perf_counter',return_value=i*.02):new_out=np_.process(new_four,c)
                self.assertEqual(out,new_out)
                if op.processor is None:
                    self.assertIsNone(np_.processor)
                    continue
                for key,value in vars(op.processor).items():
                    other=getattr(np_.processor,key)
                    if isinstance(value,(np.ndarray,list)):np.testing.assert_equal(value,other)
                    else:self.assertEqual(value,other)

if __name__=='__main__':unittest.main()
