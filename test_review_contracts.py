"""Regression checks found during the full offline review."""
import subprocess
import sys
import unittest
import numpy as np
from studio_analysis import StudioAnalysis,StudioGate
from scripts.benchmark_analysis_blocks import Settings,AnalysisExperiment
from core import Controls


class ReviewContractTests(unittest.TestCase):
    def test_analysis_rejects_wrong_types_without_state_change(self):
        state=StudioAnalysis(); x=np.full((20,2),.1,np.float32)
        state.process(x,xover=50)
        saved=state.poles.copy(),state.envelope.copy(),state.split_poles.copy(),state.band_envelopes.copy(),state.xo_a
        for kwargs in ({'smooth':True},{'slope':12.0},{'enabled':'off'},{'enabled':0},
                       {'cutoff':80.0},{'xover':True},{'high_gain':False}):
            with self.assertRaises(ValueError): state.process(x,**kwargs)
        for before,after in zip(saved,(state.poles,state.envelope,state.split_poles,state.band_envelopes,state.xo_a)):
            np.testing.assert_array_equal(before,after)

    def test_gate_rejects_truthy_off_string(self):
        gate=StudioGate(); x=np.full((10,2),.1,np.float32)
        gate.process(x,30); before=gate.gain.copy()
        for enabled in ('off',0,1,None,[]):
            with self.assertRaises(ValueError): gate.process(x,30,enabled=enabled)
        np.testing.assert_array_equal(before,gate.gain)

    def test_settings_rejected_before_pipeline_mutation(self):
        for kwargs in ({'gate':101},{'mode':'off'},{'intensity':201},{'slope':12.0}):
            with self.assertRaises(ValueError): Settings(**kwargs)
        experiment=AnalysisExperiment()
        with self.assertRaises(ValueError):
            experiment.process(np.zeros((10,2),np.int16),Controls(),object())
        self.assertIsNone(experiment.processor)
        self.assertFalse(experiment.analysis.poles.any())

    def test_optimized_python_cannot_silently_skip_assertions(self):
        result=subprocess.run([sys.executable,'-O','-c','import scripts.validation_support'],
                              capture_output=True,text=True,timeout=30)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('requires assertions',result.stderr)


if __name__=='__main__':
    unittest.main()
