"""Settings semantics independent of the native numerical comparison."""
import unittest
import numpy as np
from studio_gain import studio_gain


class GainTests(unittest.TestCase):
    def test_boundaries_and_modes(self):
        self.assertEqual(studio_gain(50,1,1),np.float32(1.125))
        self.assertEqual(studio_gain(200,2,2),np.float32(18))
        for mode in (0,1,2):
            self.assertEqual(studio_gain(0,2,mode),0)
        for i in range(201):
            self.assertIsInstance(studio_gain(i,1.3,1),np.float32)
            self.assertEqual(studio_gain(i,1.3,0),0)
            self.assertEqual(studio_gain(i,1.3,1),studio_gain(i,1.3,2))

    def test_monotonicity_and_no_stale_settings(self):
        values=[studio_gain(i,1,1) for i in range(201)]
        self.assertTrue(np.all(np.diff(values)>0))
        sequence=[(100,1.3,1),(0,1,2),(200,2,0),(200,2,2),(50,1,1)]
        forward=[studio_gain(*args) for args in sequence]
        reverse=[studio_gain(*args) for args in reversed(sequence)]
        self.assertEqual(forward,list(reversed(reverse)))
        for i in (1,50,100,200):
            self.assertLess(studio_gain(i,1,1),studio_gain(i,2,1))

    def test_invalid_settings_rejected_even_when_off(self):
        for mode in (0,1,2):
            for i in (-1,201,255,1.5,True,'100',None):
                with self.assertRaises(ValueError): studio_gain(i,1,mode)
            for h in (0,10**1000,2.00000001,1-1e-10,np.nan,np.inf,-np.inf,True,'1.3',None,[1.3]):
                with self.assertRaises(ValueError): studio_gain(100,h,mode)
        for mode in (-1,3,255,True,1.0,None):
            with self.assertRaises(ValueError): studio_gain(100,1,mode)


if __name__=='__main__':
    unittest.main()
