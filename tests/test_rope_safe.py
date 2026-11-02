"""Unit tests for Qwen3.5 RoPE-safe vision slicing (launch12 empty-tensor crash)."""
from __future__ import annotations

import unittest

import torch

from jigsawbench.rl.rope_safe import (
    as_int_list,
    drop_vision_if_token_feature_mismatch,
    slice_vision_for_sample,
)


class AsIntListTests(unittest.TestCase):
    def test_list(self):
        self.assertEqual(as_int_list([2, 0, 3]), [2, 0, 3])

    def test_tensor(self):
        self.assertEqual(as_int_list(torch.tensor([2, 0, 3])), [2, 0, 3])

    def test_none(self):
        self.assertEqual(as_int_list(None), [])


class SliceVisionTests(unittest.TestCase):
    def _batch(self):
        # 3 images: grids give 4, 8, 4 patch rows; samples have 2, 0, 1 images
        grid = torch.tensor([
            [1, 2, 2],  # prod=4
            [1, 2, 4],  # prod=8
            [1, 2, 2],  # prod=4
        ], dtype=torch.long)
        pix = torch.randn(16, 8)  # 4+8+4 rows
        nimg = [2, 0, 1]
        return pix, grid, nimg

    def test_nonzero_sample_gets_vision(self):
        pix, grid, nimg = self._batch()
        local = slice_vision_for_sample(
            0, 1, pixel_values=pix, image_grid_thw=grid, num_images=nimg,
        )
        self.assertIn('pixel_values', local)
        self.assertEqual(tuple(local['image_grid_thw'].shape), (2, 3))
        self.assertEqual(local['pixel_values'].shape[0], 12)  # 4+8
        self.assertEqual(local['num_images'], [2])
        self.assertIsInstance(local['num_images'], list)

    def test_zero_image_sample_omits_vision(self):
        pix, grid, nimg = self._batch()
        local = slice_vision_for_sample(
            1, 2, pixel_values=pix, image_grid_thw=grid, num_images=nimg,
        )
        self.assertNotIn('pixel_values', local)
        self.assertNotIn('image_grid_thw', local)
        self.assertNotIn('num_images', local)

    def test_last_sample(self):
        pix, grid, nimg = self._batch()
        local = slice_vision_for_sample(
            2, 3, pixel_values=pix, image_grid_thw=grid, num_images=nimg,
        )
        self.assertEqual(local['pixel_values'].shape[0], 4)
        self.assertEqual(tuple(local['image_grid_thw'].shape), (1, 3))
        self.assertEqual(local['num_images'], [1])

    def test_tensor_num_images(self):
        pix, grid, nimg = self._batch()
        local = slice_vision_for_sample(
            0, 1,
            pixel_values=pix,
            image_grid_thw=grid,
            num_images=torch.tensor(nimg),
        )
        self.assertEqual(local['num_images'], [2])


class DropMismatchTests(unittest.TestCase):
    def test_empty_grid_dropped(self):
        local = {
            'pixel_values': torch.zeros(0, 8),
            'image_grid_thw': torch.zeros(0, 3, dtype=torch.long),
            'num_images': [0],
        }
        ids = torch.tensor([[1, 2, 3]])
        out = drop_vision_if_token_feature_mismatch(
            local, ids, image_pad_id=99, merge_length=4,
        )
        self.assertNotIn('pixel_values', out)
        self.assertNotIn('image_grid_thw', out)

    def test_mismatch_dropped(self):
        # 1 image, prod=16 → 16/4=4 features; ids have 2 image pads
        local = {
            'pixel_values': torch.randn(16, 8),
            'image_grid_thw': torch.tensor([[1, 4, 4]], dtype=torch.long),
            'num_images': [1],
            'mm_token_type_ids': torch.tensor([[0, 1, 1, 0]]),
        }
        ids = torch.tensor([[5, 99, 99, 7]])  # 2 pads, need 4 features
        out = drop_vision_if_token_feature_mismatch(
            local, ids, image_pad_id=99, merge_length=4,
        )
        self.assertNotIn('pixel_values', out)
        self.assertTrue(torch.equal(out['mm_token_type_ids'], torch.zeros_like(out['mm_token_type_ids'])))


    def test_mismatch_fail_closed_raises(self):
        local = {
            'pixel_values': torch.randn(16, 8),
            'image_grid_thw': torch.tensor([[1, 4, 4]], dtype=torch.long),
            'num_images': [1],
        }
        ids = torch.tensor([[5, 99, 99, 7]])  # 2 pads, need 4 features
        with self.assertRaisesRegex(RuntimeError, 'fail-closed'):
            drop_vision_if_token_feature_mismatch(
                local, ids, image_pad_id=99, merge_length=4, fail_closed=True,
            )

    def test_match_kept(self):
        local = {
            'pixel_values': torch.randn(16, 8),
            'image_grid_thw': torch.tensor([[1, 4, 4]], dtype=torch.long),
            'num_images': [1],
        }
        ids = torch.tensor([[5, 99, 99, 99, 99, 7]])  # 4 pads
        out = drop_vision_if_token_feature_mismatch(
            local, ids, image_pad_id=99, merge_length=4,
        )
        self.assertIn('pixel_values', out)
        self.assertEqual(out['num_images'], [1])


class InstallRopeSafeLogpsTests(unittest.TestCase):
    """G=8 multimodal RoPE: divergent completion lengths must not crash logps."""

    def test_install_requires_pad_id(self):
        from types import SimpleNamespace
        from jigsawbench.rl.rope_safe import install_rope_safe_logps
        trainer = SimpleNamespace(
            _get_per_token_logps_and_entropies=lambda *a, **kw: None,
            processing_class=None,
        )
        with self.assertRaisesRegex(RuntimeError, 'image-pad token id'):
            install_rope_safe_logps(trainer)

    def test_nonempty_vision_without_pad_id_fails_closed(self):
        for local in (
            {'pixel_values': torch.ones(4, 3)},
            {'pixel_values': torch.ones(4, 3), 'image_grid_thw': torch.tensor([[1, 2, 2]])},
        ):
            with self.assertRaisesRegex(RuntimeError, 'image-pad token id'):
                drop_vision_if_token_feature_mismatch(
                    local, torch.ones(1, 4), image_pad_id=None, fail_closed=True,
                )

    def test_divergent_lengths_survive_via_per_sample_forwards(self):
        import types

        from jigsawbench.rl.rope_safe import install_rope_safe_logps

        class FakeTrainer:
            processing_class = types.SimpleNamespace(
                image_processor=types.SimpleNamespace(merge_size=2),
                tokenizer=None,
            )
            _image_pad_token_id = 99

            def _get_per_token_logps_and_entropies(
                self, model, input_ids, attention_mask, logits_to_keep,
                batch_size=None, compute_entropy=False, compute_aux_loss=False,
                **kwargs,
            ):
                # Stand-in for Qwen get_rope_index: positions sized to batch-max
                # length, written through a per-row boolean mask. Divergent
                # completion lengths → shape mismatch when B>1.
                B, T = input_ids.shape
                length = int(attention_mask.sum(dim=-1).max().item())
                positions = torch.zeros(3, B, T)
                for row in range(B):
                    m = attention_mask[row].bool()
                    # Right-hand side is length; left is mask.sum() — crashes if ≠
                    positions[:, row, m] = torch.arange(length, dtype=torch.float).expand(3, -1)
                return input_ids.float().mean(dim=-1, keepdim=True).expand(B, 1), None, None

        trainer = FakeTrainer()
        install_rope_safe_logps(trainer)

        # G=8 group, divergent completion lengths (launch10-style)
        lengths = [40, 55, 32, 60, 45, 38, 50, 42]
        T = max(lengths)
        input_ids = torch.randint(0, 100, (8, T))
        attention_mask = torch.zeros(8, T, dtype=torch.long)
        for i, L in enumerate(lengths):
            attention_mask[i, :L] = 1

        # Batched original path would crash; installed wrapper must succeed.
        with self.assertRaises(RuntimeError):
            FakeTrainer._get_per_token_logps_and_entropies(
                trainer, None, input_ids, attention_mask, 1,
            )
        logps, ents, aux = trainer._get_per_token_logps_and_entropies(
            None, input_ids, attention_mask, 1,
        )
        self.assertEqual(tuple(logps.shape), (8, 1))
        self.assertIsNone(ents)
        self.assertIsNone(aux)


if __name__ == '__main__':
    unittest.main()
