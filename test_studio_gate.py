"""Gate meaning/lifecycle checks independent of host reference comparisons."""
import unittest
import numpy as np
from studio_analysis import StudioGate


class GateTests(unittest.TestCase):
    def test_open_close_and_channel_independence(self):
        gate=StudioGate()
        result=gate.process(np.array([[.1,0]],np.float32),30)
        self.assertEqual(result[0,0],np.float32(.2))
        self.assertEqual(result[0,1],0)
        self.assertGreater(result[0,2],0)
        self.assertEqual(result[0,3],0)
        # Closing slews the state even though silence makes output exactly zero.
        closed=gate.process(np.zeros((1,2),np.float32),30)
        self.assertGreater(closed[0,0],0)
        self.assertLess(closed[0,0],result[0,0])
        self.assertFalse(closed[0,2:].any())

    def test_bypass_and_analysis_off_preserve_state(self):
        gate=StudioGate(); loud=np.full((20,2),.2,np.float32)
        gate.process(loud,30); before=gate.gain.copy()
        bypass=gate.process(loud,0)
        np.testing.assert_array_equal(bypass[:,2:],loud)
        np.testing.assert_array_equal(gate.gain,before)
        off=gate.process(loud,100,enabled=False)
        self.assertFalse(off[:,2:].any())
        np.testing.assert_array_equal(gate.gain,before)
        resumed=gate.process(loud,30)
        fresh=StudioGate().process(loud,30)
        self.assertFalse(np.array_equal(resumed,fresh))
        np.testing.assert_array_equal(StudioGate().process(loud,30),fresh)

    def test_threshold_knee_and_bounds(self):
        for g in (1,30,100):
            t=np.float32(g)*np.float32(.001)
            below=np.full((100,2),t,np.float32)
            self.assertFalse(StudioGate().process(below,g).any())
            # Clearly above knee: both channels have equal gain despite amplitude.
            high=np.tile(np.array([.5,1],np.float32),(100,1))
            result=StudioGate().process(high,g)
            np.testing.assert_array_equal(result[:,0],result[:,1])
            self.assertTrue(np.all((result[:,:2]>=0)&(result[:,:2]<=1)))
            self.assertTrue(np.all(result[:,2:]<=high))

    def test_reject_invalid_without_mutation(self):
        gate=StudioGate(); valid=np.ones((1,2),np.float32)
        for setting in (-1,101,1.5,True):
            with self.assertRaises(ValueError): gate.process(valid,setting)
        for value in (np.ones((2,3),np.float32),np.ones((2,2),np.float64),
                      np.full((2,2),np.nan,np.float32),np.full((2,2),-.1,np.float32)):
            with self.assertRaises(ValueError): gate.process(value,30)
        self.assertFalse(gate.gain.any())
        self.assertEqual(gate.process(np.empty((0,2),np.float32),30).shape,(0,4))

    def test_chunk_invariance_across_settings(self):
        env=np.random.default_rng(20261201).uniform(0,.2,(480,2)).astype(np.float32)
        def run(size):
            gate=StudioGate(); rows=[]
            for setting,on in ((30,True),(0,True),(100,False),(100,True),(1,True)):
                start=0; index=0
                while start<len(env):
                    n=(1,17,48,239,240,480)[index%6] if size=='mixed' else size
                    rows.append(gate.process(env[start:start+n],setting,enabled=on))
                    start+=n; index+=1
            return np.concatenate(rows).tobytes()
        whole=run(480)
        for size in (1,17,48,239,240,480,'mixed'):
            self.assertEqual(whole,run(size))


if __name__=='__main__':
    unittest.main()
