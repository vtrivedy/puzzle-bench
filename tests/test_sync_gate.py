"""Pure sync-gate tests (no torch GPU required for the gate itself)."""
import unittest

from jigsawbench.rl.merge_sync import evaluate_sync_gate


class TestSyncGate(unittest.TestCase):
    def test_frozen_ok(self):
        g = evaluate_sync_gate(
            vision_mode='frozen',
            hf_vision_changed=False,
            safetensors_delta={},
            image_logprob_changed=False,
            vllm_merged_ready=False,
            sync_error=None,
        )
        self.assertTrue(g['ok'])

    def test_rejects_weight_delta_alone(self):
        g = evaluate_sync_gate(
            vision_mode='lora',
            hf_vision_changed=True,
            safetensors_delta={'vision_all_l2': 1.0, 'n_visual_keys_changed': 10},
            image_logprob_changed=False,
            vllm_merged_ready=True,
            sync_error=None,
        )
        self.assertFalse(g['ok'])
        self.assertIn('image_logprob_unchanged', g['reasons_failed'])

    def test_rejects_unchanged_safetensors(self):
        g = evaluate_sync_gate(
            vision_mode='lora',
            hf_vision_changed=True,
            safetensors_delta={'vision_all_l2': 0.0, 'n_visual_keys_changed': 0},
            image_logprob_changed=True,
            vllm_merged_ready=True,
            sync_error=None,
        )
        self.assertFalse(g['ok'])
        self.assertIn('merged_safetensors_vision_unchanged', g['reasons_failed'])

    def test_accepts_full_proof(self):
        g = evaluate_sync_gate(
            vision_mode='lora',
            hf_vision_changed=True,
            safetensors_delta={'vision_all_l2': 0.5, 'n_visual_keys_changed': 4},
            image_logprob_changed=True,
            vllm_merged_ready=True,
            sync_error=None,
            embed_dims_match=True,
            vllm_vision_changed_same_dim=True,
        )
        self.assertTrue(g['ok'])
        self.assertEqual(g['reasons_failed'], [])


if __name__ == '__main__':
    unittest.main()
