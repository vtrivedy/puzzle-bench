"""Sync proof must not treat optional in-process LLM failure as gate-fatal."""
import unittest

from jigsawbench.rl.merge_sync import evaluate_sync_gate


class SyncInprocessPolicy(unittest.TestCase):
    def test_gate_ignores_absent_sync_error_when_api_server_proof_ok(self):
        # Recoverable in-process failure must be recorded as a note, NOT sync_error.
        g = evaluate_sync_gate(
            vision_mode='lora',
            hf_vision_changed=True,
            safetensors_delta={'vision_all_l2': 0.4, 'n_visual_keys_changed': 8},
            image_logprob_changed=True,
            vllm_merged_ready=True,
            sync_error=None,  # policy: do not promote inprocess failure to sync_error
        )
        self.assertTrue(g['ok'])

    def test_gate_fails_if_inprocess_error_wrongly_promoted(self):
        g = evaluate_sync_gate(
            vision_mode='lora',
            hf_vision_changed=True,
            safetensors_delta={'vision_all_l2': 0.4, 'n_visual_keys_changed': 8},
            image_logprob_changed=True,
            vllm_merged_ready=True,
            sync_error='AssertionError: pipeline model parallel group is not initialized',
        )
        self.assertFalse(g['ok'])
        self.assertTrue(any('sync_error' in r for r in g['reasons_failed']))


if __name__ == '__main__':
    unittest.main()
