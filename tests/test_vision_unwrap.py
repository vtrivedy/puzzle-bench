"""Unit tests for unwrap_vision_tensor (no model download)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace


class FakeTensor:
    def __init__(self, ndim):
        self.ndim = ndim


class TestUnwrap(unittest.TestCase):
    def test_tensor_passthrough(self):
        from jigsawbench.rl.vision_probe import unwrap_vision_tensor
        t = FakeTensor(3)
        self.assertIs(unwrap_vision_tensor(t), t)

    def test_tuple(self):
        from jigsawbench.rl.vision_probe import unwrap_vision_tensor
        t = FakeTensor(2)
        self.assertIs(unwrap_vision_tensor((t, 'x')), t)

    def test_basemodel_output_with_pooling(self):
        from jigsawbench.rl.vision_probe import unwrap_vision_tensor
        lhs = FakeTensor(3)
        out = SimpleNamespace(last_hidden_state=lhs, pooler_output=FakeTensor(2))
        self.assertIs(unwrap_vision_tensor(out), lhs)

    def test_pooler_fallback(self):
        from jigsawbench.rl.vision_probe import unwrap_vision_tensor
        pool = FakeTensor(2)
        out = SimpleNamespace(last_hidden_state=None, pooler_output=pool)
        self.assertIs(unwrap_vision_tensor(out), pool)

    def test_to_tuple(self):
        from jigsawbench.rl.vision_probe import unwrap_vision_tensor
        t = FakeTensor(3)
        out = SimpleNamespace(
            last_hidden_state=None,
            pooler_output=None,
            to_tuple=lambda: (t, None),
        )
        self.assertIs(unwrap_vision_tensor(out), t)

    def test_bad_type(self):
        from jigsawbench.rl.vision_probe import unwrap_vision_tensor
        with self.assertRaises(TypeError):
            unwrap_vision_tensor(42)


if __name__ == '__main__':
    unittest.main()
