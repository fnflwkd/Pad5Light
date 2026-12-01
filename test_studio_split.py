"""Split state/meaning checks independent of C++ numerical parity."""
import unittest
import math
from decimal import Decimal, localcontext
import numpy as np
from studio_analysis import StudioAnalysis, _coefficient


class SplitTests(unittest.TestCase):
    def test_coefficients_against_high_precision_exp(self):
        with localcontext() as context:
            context.prec = 80
            for hz in range(20,401):
                x = np.float32(-2)*np.float32(np.pi)*np.float32(hz)/np.float32(48000)
                exact = Decimal(float(x)).exp()
                rounded = np.float32(float(exact))
                self.assertEqual(_coefficient(hz), np.float32(1)-rounded)
                self.assertEqual(np.float32(math.exp(float(x))), rounded)

    def setUp(self):
        self.pcm = np.random.default_rng(42).integers(-32768,32768,(960,2)).astype(np.float32)/32768

    def test_split_and_off_freeze_resume(self):
        a = StudioAnalysis()
        a.process(self.pcm,xover=50)
        states = a.split_poles.copy(),a.band_envelopes.copy(),a.xo_a
        off_split = a.process(self.pcm,xover=0)
        np.testing.assert_array_equal(off_split[:,26:28],off_split[:,2:4])
        np.testing.assert_array_equal(states[0],a.split_poles)
        np.testing.assert_array_equal(states[1],a.band_envelopes)
        self.assertEqual(states[2],a.xo_a)
        before = a.process(np.empty((0,2),np.float32),xover=0)
        self.assertEqual(before.shape,(0,29))
        poles,env = a.poles.copy(),a.envelope.copy()
        a.process(self.pcm,enabled=False,xover=200)
        np.testing.assert_array_equal(poles,a.poles)
        np.testing.assert_array_equal(env,a.envelope)
        np.testing.assert_array_equal(states[0],a.split_poles)
        np.testing.assert_array_equal(states[1],a.band_envelopes)
        self.assertEqual(states[2],a.xo_a)
        resumed=a.process(self.pcm,xover=50)
        fresh=StudioAnalysis().process(self.pcm,xover=50)
        self.assertFalse(np.array_equal(resumed[:,18:22],fresh[:,18:22]))

    def test_raw_input_split_and_gain_meaning(self):
        a=StudioAnalysis().process(self.pcm,20,24,xover=200,low_gain=100,high_gain=0)
        b=StudioAnalysis().process(self.pcm,400,6,xover=200,low_gain=0,high_gain=100)
        # Low band independent of main cutoff/slope proves raw-input routing.
        np.testing.assert_array_equal(a[:,14:20],b[:,14:20])
        np.testing.assert_array_equal(a[:,24:26],a[:,:2]-a[:,22:24])
        np.testing.assert_array_equal(a[:,26:28],a[:,18:20])
        np.testing.assert_array_equal(b[:,26:28],b[:,20:22])
        muted=StudioAnalysis().process(self.pcm,20,24,xover=200,low_gain=0,high_gain=0)
        np.testing.assert_array_equal(a[:,:26],muted[:,:26])
        self.assertFalse(muted[:,26:28].any())

    def test_silence_left_only_and_polarity(self):
        zero=StudioAnalysis().process(np.zeros((100,2),np.float32),xover=50)
        self.assertFalse(zero[:,:12].any())
        self.assertFalse(zero[:,14:28].any())
        left=self.pcm.copy(); left[:,1]=0
        result=StudioAnalysis().process(left,xover=50)
        self.assertFalse(result[:,list(range(1,12,2))+list(range(15,28,2))].any())
        neg=StudioAnalysis().process(-left,xover=50)
        np.testing.assert_array_equal(result[:,18:22],neg[:,18:22])

    def test_chunks_and_transitions(self):
        # 21 fixed-setting and seven lifecycle chunk checks.
        def run(slope, size, transition):
            a=StudioAnalysis(); rows=[]
            segments = [(50,True),(0,True),(200,False),(30,True)] if transition else [(50,True)]
            for xo,on in segments:
                i=0; k=0
                while i<len(self.pcm):
                    n=(1,17,48,239,240,480)[k%6] if size=='mixed' else size
                    rows.append(a.process(self.pcm[i:i+n],80,slope,xover=xo,enabled=on,high_gain=40))
                    i+=n; k+=1
            return np.concatenate(rows).tobytes()
        for size in (1,17,48,239,240,480,'mixed'):
            for slope in (6,12,24):
                self.assertEqual(run(slope,960,False),run(slope,size,False))
            self.assertEqual(run(24,960,True),run(24,size,True))


if __name__ == '__main__':
    unittest.main()
