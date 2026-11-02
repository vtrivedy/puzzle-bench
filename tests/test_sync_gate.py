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


class MemoryAndLinkTests(unittest.TestCase):
    def test_adaptive_budget_and_insufficient_memory(self):
        from jigsawbench.rl.merge_sync import adaptive_gpu_utilization
        self.assertAlmostEqual(adaptive_gpu_utilization(33 << 30, 80 << 30), 33/80 - .03)
        with self.assertRaisesRegex(RuntimeError, 'insufficient free'):
            adaptive_gpu_utilization(10 << 30, 80 << 30)

    def test_publication_requires_exact_adapter_merge_link(self):
        import tempfile
        from pathlib import Path
        from jigsawbench.rl.merge_sync import safetensors_digest, write_sync_report, require_checked_adapter
        with tempfile.TemporaryDirectory() as d:
            adapter, merged = Path(d)/'adapter', Path(d)/'merged'
            adapter.mkdir(); merged.mkdir()
            (adapter/'adapter_model.safetensors').write_bytes(b'trained')
            (merged/'model.safetensors').write_bytes(b'merged')
            link = dict(adapter_trained_sha256=safetensors_digest(adapter), merged_sha256=safetensors_digest(merged))
            write_sync_report(merged/'merge_link.json', link)
            proof = dict(ok=True, **link)
            self.assertEqual(require_checked_adapter(adapter, merged, proof), link)
            with self.assertRaises(RuntimeError):
                require_checked_adapter(adapter, merged, dict(proof, ok=False))
            (adapter/'adapter_model.safetensors').write_bytes(b'other')
            with self.assertRaisesRegex(RuntimeError, 'hash link mismatch'):
                require_checked_adapter(adapter, merged, proof)


if __name__ == '__main__':
    unittest.main()
