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


if __name__ == '__main__':
    unittest.main()
