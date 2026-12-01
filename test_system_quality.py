"""Focused offline checks; profile isolation is supplied by the QA runner."""
import unittest

from scripts.audit_system_quality import run_probes


class SystemQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_probes()

    def test_product_defaults_match_supplied_profile(self):
        self.assertTrue(self.result['profile_default_exact_after_float32'])

    def test_default_pipeline_matches_independent_completed_oracles(self):
        self.assertEqual(self.result['current_default_oracle']['status'], 'passed')

    def test_all_modes_and_pc_bypass_share_exact_stages_once(self):
        self.assertEqual(len(self.result['stage_parity_cases']), 6)
        for row in self.result['stage_parity_cases']:
            self.assertTrue(row['exact_shared_stages'])
            self.assertEqual(set(row['calls'].values()), {6})

    def test_bridge_adds_only_documented_pcm16_boundary_in_pc_path(self):
        self.assertLessEqual(max(row['added_pcm16_max_abs_error']
                                 for row in self.result['stage_parity_cases']), 1 / 32768)

    def test_motor_policy_loss_is_separate_from_physical_limitations(self):
        loss = self.result['motor_information_loss']
        for key in ('stereo_swap_same', 'polarity_flip_same',
                    'same_energy_different_spectrum_same', 'single_strength_two_fixed_gains',
                    'partition_final_state_exact'):
            self.assertTrue(loss[key])

    def test_shared_44100_resampler_drift_is_fixed_and_original_difference_is_explicit(self):
        row = next(row for row in self.result['shared_input_resampler'] if row['source_rate'] == 44100)
        self.assertEqual(row['output_frames'], 522)
        self.assertAlmostEqual(row['legacy_packet_rounding_error_per_1000_packets_ms'], -9.353741496598236)
        self.assertTrue(row['packet_rounding_drift_fixed'])
        self.assertEqual(row['corrected_packet_lengths'], [522, 523])
        self.assertEqual(row['corrected_output_frames_per_1000_packets'], 522448)
        self.assertLess(abs(row['retained_boundary_duration_ms']), 1000 / 44100)

    def test_reused_evidence_dsp_sources_still_match(self):
        for row in self.result['reused_evidence']:
            self.assertTrue(row['original_passed'])
            self.assertTrue(all(row['checked_dsp'].values()))


if __name__ == '__main__':
    unittest.main()
