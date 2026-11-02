"""Vision-trainable LoRA targeting + TRL env smoke (CPU, no model weights)."""
from __future__ import annotations

import asyncio

import unittest
from pathlib import Path

import torch
import torch.nn as nn

from jigsawbench.rl.lora_targets import (
    select_lora_targets, VISION_LORA_RE, LM_LINEAR_RE, partition_param_groups,
    trainable_param_report, build_peft_lora_config,
)
from jigsawbench.rl.trl_env import PuzzleToolTRLEnv, DEFAULT_TASK_IDS
from jigsawbench.rl.vision_probe import load_probe_manifest, PROBE_ROOT


class _FakeAttn(nn.Module):
    def __init__(self):
        super().__init__()
        self.qkv = nn.Linear(8, 24)
        self.proj = nn.Linear(8, 8)


class _FakeMLP(nn.Module):
    def __init__(self):
        super().__init__()
        self.linear_fc1 = nn.Linear(8, 16)
        self.linear_fc2 = nn.Linear(16, 8)


class _FakeBlock(nn.Module):
    def __init__(self):
        super().__init__()
        self.attn = _FakeAttn()
        self.mlp = _FakeMLP()


class _FakeMerger(nn.Module):
    def __init__(self):
        super().__init__()
        self.linear_fc1 = nn.Linear(8, 8)
        self.linear_fc2 = nn.Linear(8, 8)


class _FakeVisual(nn.Module):
    def __init__(self):
        super().__init__()
        self.patch_embed = nn.Linear(3, 8)  # must NOT be selected for LoRA
        self.blocks = nn.ModuleList([_FakeBlock(), _FakeBlock()])
        self.merger = _FakeMerger()


class _FakeSelfAttn(nn.Module):
    def __init__(self):
        super().__init__()
        self.q_proj = nn.Linear(8, 8)
        self.k_proj = nn.Linear(8, 8)
        self.v_proj = nn.Linear(8, 8)
        self.o_proj = nn.Linear(8, 8)


class _FakeLinearAttn(nn.Module):
    def __init__(self):
        super().__init__()
        self.in_proj_qkv = nn.Linear(8, 24)
        self.in_proj_z = nn.Linear(8, 8)
        self.in_proj_a = nn.Linear(8, 8)
        self.in_proj_b = nn.Linear(8, 8)
        self.out_proj = nn.Linear(8, 8)


class _FakeLmMLP(nn.Module):
    def __init__(self):
        super().__init__()
        self.gate_proj = nn.Linear(8, 16)
        self.up_proj = nn.Linear(8, 16)
        self.down_proj = nn.Linear(16, 8)


class _FakeLayer(nn.Module):
    def __init__(self):
        super().__init__()
        self.self_attn = _FakeSelfAttn()
        self.linear_attn = _FakeLinearAttn()
        self.mlp = _FakeLmMLP()


class _FakeLM(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.ModuleList([_FakeLayer()])


class FakeQwen35(nn.Module):
    def __init__(self):
        super().__init__()
        self.visual = _FakeVisual()
        self.language_model = _FakeLM()
        self.lm_head = nn.Linear(8, 32)


class TestLoraTargets(unittest.TestCase):
    def test_regex_matches_expected(self):
        self.assertTrue(VISION_LORA_RE.search('visual.blocks.0.attn.qkv'))
        self.assertTrue(VISION_LORA_RE.search('model.visual.merger.linear_fc1'))
        self.assertFalse(VISION_LORA_RE.search('visual.patch_embed'))
        self.assertTrue(LM_LINEAR_RE.search('language_model.layers.0.self_attn.q_proj'))
        self.assertTrue(LM_LINEAR_RE.search('language_model.layers.0.linear_attn.in_proj_a'))
        self.assertFalse(LM_LINEAR_RE.search('visual.blocks.0.attn.qkv'))

    def test_select_default_includes_vision(self):
        m = FakeQwen35()
        sel = select_lora_targets(m, vision_trainable=True, vision_mode='lora')
        self.assertEqual(sel['vision_mode'], 'lora')
        self.assertGreater(sel['counts']['vision_lora'], 0)
        self.assertGreater(sel['counts']['lm_lora'], 0)
        joined = ' '.join(sel['lora_target_modules'])
        self.assertIn('visual.blocks', joined)
        self.assertIn('visual.merger', joined)
        self.assertIn('language_model.layers', joined)
        self.assertNotIn('patch_embed', joined)

    def test_frozen_ablation(self):
        m = FakeQwen35()
        sel = select_lora_targets(m, vision_trainable=False, vision_mode='frozen')
        self.assertEqual(sel['vision_mode'], 'frozen')
        self.assertEqual(sel['counts']['lora_total'], sel['counts']['lm_lora'])
        self.assertTrue(all('visual' not in n for n in sel['lora_target_modules']))

    def test_full_ft_lists_vision(self):
        m = FakeQwen35()
        sel = select_lora_targets(m, vision_trainable=True, vision_mode='full_ft')
        self.assertEqual(sel['vision_mode'], 'full_ft')
        self.assertGreater(len(sel['vision_full_ft_modules']), 0)
        self.assertTrue(all('visual' not in n for n in sel['lora_target_modules']))

    def test_peft_config_builds(self):
        m = FakeQwen35()
        sel = select_lora_targets(m)
        cfg = build_peft_lora_config(sel['lora_target_modules'], r=4)
        self.assertEqual(cfg.r, 4)




class _Fake4BLayer(nn.Module):
    """Qwen3.5 hybrid layer: GDN linear_attn OR full self_attn, plus mlp."""
    def __init__(self, layer_type: str):
        super().__init__()
        if layer_type == 'linear_attention':
            self.linear_attn = _FakeLinearAttn()
        else:
            self.self_attn = _FakeSelfAttn()
        self.mlp = _FakeLmMLP()


class _Fake4BLM(nn.Module):
    # Qwen/Qwen3.5-4B config.layer_types: (3x linear_attention, full_attention) x 8
    LAYER_TYPES = (['linear_attention'] * 3 + ['full_attention']) * 8

    def __init__(self):
        super().__init__()
        self.layers = nn.ModuleList([_Fake4BLayer(t) for t in self.LAYER_TYPES])


class FakeQwen35_4B(nn.Module):
    def __init__(self):
        super().__init__()
        self.visual = _FakeVisual()
        self.language_model = _Fake4BLM()
        self.lm_head = nn.Linear(8, 32)


class TestQwen35_4BTargets(unittest.TestCase):
    def test_every_gdn_and_full_attn_layer_plus_vision(self):
        sel = select_lora_targets(FakeQwen35_4B(), vision_trainable=True, vision_mode='lora')
        names = sel['lora_target_modules']
        self.assertEqual(sum(1 for n in names if n.endswith('linear_attn.in_proj_qkv')), 24)
        self.assertEqual(sum(1 for n in names if '.linear_attn.' in n), 24 * 5)
        self.assertEqual(sum(1 for n in names if n.endswith('self_attn.q_proj')), 8)
        self.assertEqual(sum(1 for n in names if n.endswith('mlp.down_proj') and 'visual' not in n), 32)
        self.assertEqual(sum(1 for n in names if 'visual.blocks' in n), 2 * 4)
        self.assertEqual(sum(1 for n in names if 'visual.merger' in n), 2)
        self.assertFalse(any('patch_embed' in n or 'lm_head' in n for n in names))


class TestProbeSet(unittest.TestCase):
    def test_probe_set_committed(self):
        man = load_probe_manifest()
        self.assertGreaterEqual(man['n'] if 'n' in man else len(man['items']), 8)
        views = {i['view'] for i in man['items']}
        self.assertTrue({'board', 'tray', 'piece'} <= views)
        for it in man['items']:
            self.assertTrue((PROBE_ROOT / it['path']).is_file())


class TestTRLEnv(unittest.TestCase):
    def test_public_tools_and_reset(self):
        env = PuzzleToolTRLEnv()
        # self-sampled reset returns prompt string
        prompt = env.reset(task_id=DEFAULT_TASK_IDS[0])
        self.assertIsInstance(prompt, str)
        self.assertIn('jigsaw', prompt.lower())
        st = asyncio.run(env.status())
        self.assertIsInstance(st, str)
        # dataset-style reset returns None
        env2 = PuzzleToolTRLEnv()
        self.assertIsNone(env2.reset(task_id=DEFAULT_TASK_IDS[0], prompt=[{'role': 'user', 'content': 'x'}]))
        asyncio.run(env2.submit())
        self.assertGreaterEqual(env2.get_reward(), 0.0)
        for e in (env, env2):
            if e._env is not None:
                e._env.close()
                e._env = None


if __name__ == '__main__':
    unittest.main()
