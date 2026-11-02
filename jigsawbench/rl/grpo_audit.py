"""Runtime evidence for E2 GRPO gates (scripts/e2_fast/grpo_fast.py).

Observes TRL GRPOTrainer without changing what it trains on:
  - AuditedPuzzleEnv: per-episode record + standalone-grader parity (fresh
    `python -I tests/grader.py` process on the episode's answer.json).
  - install_batch_audit: wraps `_generate` / `_generate_and_score_completions`
    to audit TRL batch fields (completion_ids, completion_mask, tool_mask,
    pixel_values, image_grid_thw, num_images) per episode.
  - Pure helpers (mask_audit, episode_turns, closure kernel path) are torch-free
    so tests run without GPU deps.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from jigsawbench.rl.trl_env import PuzzleToolTRLEnv, TASKS_ROOT

PARITY_TOL = 1e-6


def standalone_grade(task_id: str, answer_path: Path) -> dict:
    """Grade with the task's own Harbor verifier in a fresh isolated process."""
    task_dir = TASKS_ROOT / task_id
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(
            [sys.executable, '-I', str(task_dir / 'tests' / 'grader.py'),
             '--key', str(task_dir / 'tests' / 'key.json'),
             '--answer', str(answer_path), '--output', td],
            check=True, capture_output=True, text=True, timeout=120,
        )
        return json.loads((Path(td) / 'reward.json').read_text())


class AuditedPuzzleEnv(PuzzleToolTRLEnv):
    """PuzzleToolTRLEnv + per-episode audit. Adds no public methods (= no new tools)."""

    def reset(self, **kwargs):
        self._audit = None
        self._group_key = kwargs.get('group_key')
        return super().reset(**kwargs)

    def get_reward(self) -> float:
        reward = super().get_reward()
        if getattr(self, '_audit', None) is None and self._env is not None:
            self._audit = self._episode_record(reward)
        return reward

    def _episode_record(self, reward: float) -> dict:
        rec: dict[str, Any] = {
            'task_id': self.task_id,
            'group_key': getattr(self, '_group_key', None),
            'reward': float(reward),
            'oriented_accuracy': float(self.oriented_accuracy),
            'exact': bool(self.exact_completion),
            'prefill_baseline': float(self.prefill_baseline),
            'submitted': bool(self.submitted),
            'answer_source': self.grade.get('answer_source'),
            'env_tool_calls': list(self.tool_names),
            'env_images_returned': int(self.n_images_returned),
        }
        ap = self._env.answer_path()
        try:
            sg = standalone_grade(self.task_id, ap)
            rec['standalone'] = sg
            rec['parity_abs_diff'] = abs(float(sg['oriented_accuracy']) - self.oriented_accuracy)
            rec['parity_reward_abs_diff'] = abs(
                (float(sg['oriented_accuracy']) - self.prefill_baseline) - float(reward))
            rec['parity_exact_match'] = bool(sg['exact']) == bool(self.exact_completion)
        except Exception as exc:
            rec['standalone_error'] = f'{type(exc).__name__}: {exc}'
        return rec


# ---------------------------------------------------------------- pure helpers

def contiguous_spans(mask: list[int], value: int) -> list[tuple[int, int]]:
    spans, start = [], None
    for i, m in enumerate(list(mask) + [None]):
        if m == value and start is None:
            start = i
        elif m != value and start is not None:
            spans.append((start, i))
            start = None
    return spans


def mask_audit(ids: list[int], completion_mask: list[int], tool_mask: list[int],
               special: dict[str, int | None]) -> dict:
    """Check the GRPO loss mask (completion_mask * tool_mask) against token content.

    Independent of how TRL built tool_mask: every env span (tool_mask=0) must
    carry a <tool_response>, and no trained token may be an env/vision token.
    """
    n = len(ids)
    loss = [int(completion_mask[i]) * int(tool_mask[i]) for i in range(n)]
    valid = [int(completion_mask[i]) for i in range(n)]
    env_only = [int(valid[i] and not tool_mask[i]) for i in range(n)]
    forbidden = {k: v for k, v in special.items()
                 if k in ('tool_response', 'image_pad', 'vision_start') and v is not None}
    in_loss = {k: sum(1 for i in range(n) if loss[i] and ids[i] == v) for k, v in forbidden.items()}
    env_spans = contiguous_spans(env_only, 1)
    tr = special.get('tool_response')
    spans_without_response = sum(
        1 for a, b in env_spans if tr is not None and tr not in ids[a:b])
    tc = special.get('tool_call')
    return {
        'n_tokens': sum(valid),
        'n_loss_tokens': sum(loss),
        'n_env_tokens': sum(env_only),
        'n_env_spans': len(env_spans),
        'env_spans_without_tool_response': spans_without_response,
        'forbidden_in_loss': in_loss,
        'tool_call_tokens_in_loss': (sum(1 for i in range(n) if loss[i] and ids[i] == tc)
                                     if tc is not None else None),
        'image_pad_in_env': (sum(1 for i in range(n) if env_only[i] and ids[i] == special['image_pad'])
                             if special.get('image_pad') is not None else None),
        'ok': all(v == 0 for v in in_loss.values()) and spans_without_response == 0,
    }


def classify_limit_truncation(
    *,
    truncated_no_eos: bool,
    pending_tool_call_at_end: bool,
    max_turns_hit: bool,
    hit_completion_cap: bool,
) -> bool:
    """True = hard fail for g9 (mid-gen / length cut). Turn-cap loops are soft."""
    return bool(
        truncated_no_eos
        or hit_completion_cap
        or (pending_tool_call_at_end and not max_turns_hit)
    )


def episode_turns(messages: list[dict], max_turns: int) -> dict:
    """Turn / tool-call accounting from TRL's parsed completion messages."""
    assistant = [m for m in messages if m.get('role') == 'assistant']
    n_tool_msgs = sum(1 for m in messages if m.get('role') == 'tool')
    calls = [tc for m in assistant for tc in (m.get('tool_calls') or [])]
    last = messages[-1] if messages else {}
    pending = bool(last.get('role') == 'assistant' and last.get('tool_calls'))
    rounds = sum(1 for i, m in enumerate(messages)
                 if m.get('role') == 'tool' and (i == 0 or messages[i - 1].get('role') != 'tool'))
    return {
        'n_assistant_turns': len(assistant),
        'n_tool_rounds': rounds,
        'n_parsed_tool_calls': len(calls),
        'n_tool_messages': n_tool_msgs,
        'tool_names': [((tc.get('function') or {}).get('name')) for tc in calls],
        'pending_tool_call_at_end': pending,
        'max_turns_hit': pending and rounds >= max_turns,
    }


def closure_vars(fn) -> dict:
    code = getattr(fn, '__code__', None)
    cells = getattr(fn, '__closure__', None) or ()
    if code is None:
        return {}
    out = {}
    for name, cell in zip(code.co_freevars, cells):
        try:
            out[name] = cell.cell_contents
        except ValueError:
            pass
    return out


def kernel_impl(fn) -> dict:
    """Which implementation a transformers `use_kernel_func_from_hub_with_fallback` fn dispatches to."""
    seen = 0
    while fn is not None and seen < 6:
        cv = closure_vars(fn)
        if 'is_new_implementation' in cv:
            impl = cv.get('implementation')
            return {'fast': bool(cv['is_new_implementation']),
                    'impl_module': getattr(impl, '__module__', None),
                    'impl_name': getattr(impl, '__qualname__', None)}
        fn = getattr(fn, '__wrapped__', None)
        seen += 1
    return {'fast': None, 'error': 'dispatch closure not found'}


class FallbackWarningCatcher(logging.Handler):
    """Collect transformers 'falling back to its reference PyTorch implementation' warnings."""

    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record):
        msg = record.getMessage()
        if 'falling back' in msg and 'implementation' in msg:
            self.messages.append(msg)

    def install(self):
        logging.getLogger('transformers').addHandler(self)
        return self


def gate(passed, evidence: dict, required: bool = True) -> dict:
    return {'pass': None if passed is None else bool(passed), 'required': required, 'evidence': evidence}


def png_b64(img) -> str:
    import base64
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()


# ------------------------------------------------------------ runtime (torch)

def special_token_ids(tokenizer) -> dict[str, int | None]:
    out = {}
    for key, tok in (('tool_response', '<tool_response>'), ('tool_call', '<tool_call>'),
                     ('image_pad', '<|image_pad|>'), ('vision_start', '<|vision_start|>'),
                     ('im_end', '<|im_end|>')):
        tid = tokenizer.convert_tokens_to_ids(tok)
        out[key] = None if tid is None or tid == tokenizer.unk_token_id else int(tid)
    return out


def reconstruct_qwen_image(pixel_rows, grid_thw, image_processor):
    """Invert Qwen2-VL-style patch flattening for one image → PIL (frame 0)."""
    import numpy as np
    from PIL import Image
    t, h, w = (int(x) for x in grid_thw)
    m = int(getattr(image_processor, 'merge_size', 2))
    p = int(getattr(image_processor, 'patch_size', 16))
    tp = int(getattr(image_processor, 'temporal_patch_size', 2))
    x = pixel_rows.float().cpu().reshape(t, h // m, w // m, m, m, 3, tp, p, p)
    x = x.permute(0, 6, 5, 1, 3, 7, 2, 4, 8).reshape(t * tp, 3, h * p, w * p)[0]
    mean = np.array(getattr(image_processor, 'image_mean', [0.5, 0.5, 0.5]), dtype=np.float32)
    std = np.array(getattr(image_processor, 'image_std', [0.5, 0.5, 0.5]), dtype=np.float32)
    arr = x.permute(1, 2, 0).numpy() * std + mean
    return Image.fromarray(np.clip(arr * 255.0, 0, 255).astype('uint8'))


class GRPOAudit:
    """Collects per-episode / per-batch evidence from a live GRPOTrainer."""

    def __init__(self, *, out: Path, max_turns: int, train_ids: list[str], eval_ids: list[str], max_completion: int = 0):
        self.out = out
        self.max_turns = int(max_turns)
        self.max_completion = int(max_completion)
        self.train_ids = set(train_ids)
        self.eval_ids = set(eval_ids)
        self.episodes: list[dict] = []
        self.batches: list[dict] = []
        self.samples: list[dict] = []  # raw assistant text / tool calls for eyes-on review
        self.artifacts: dict[str, str] = {}
        self.vision_forward = {'calls': 0, 'rows': 0}
        self.grad_norms: list[dict] = []
        self._pending: dict | None = None
        (out / 'episodes.jsonl').write_text('')

    # -- hooks ---------------------------------------------------------------
    def install(self, trainer) -> None:
        orig_generate = trainer._generate
        orig_gas = trainer._generate_and_score_completions

        def _generate(prompts):
            result = orig_generate(prompts)
            # (prompt_ids, completion_ids, tool_mask, completions, logprobs, sampling_mask,
            #  extra_fields, images, tool_images)
            self._pending = {'completions': result[3], 'tool_images': result[8],
                             'raw_lens': [len(x) for x in result[1]]}
            return result

        def _gas(inputs):
            output = orig_gas(inputs)
            try:
                self._record_batch(trainer, inputs, output)
            except Exception as exc:  # evidence failure must be visible, not fatal mid-run
                self.batches.append({'error': f'{type(exc).__name__}: {exc}'})
            return output

        trainer._generate = _generate
        trainer._generate_and_score_completions = _gas

        visual = _find_visual(trainer.model)
        if visual is not None:
            def _hook(_mod, args, kwargs):
                pv = args[0] if args else kwargs.get('hidden_states', kwargs.get('pixel_values'))
                self.vision_forward['calls'] += 1
                if hasattr(pv, 'shape'):
                    self.vision_forward['rows'] += int(pv.shape[0])
            visual.register_forward_pre_hook(_hook, with_kwargs=True)
        self.vision_forward['hooked'] = visual is not None

    def _record_batch(self, trainer, inputs, output) -> None:
        import torch
        pend = self._pending or {}
        self._pending = None
        completions = pend.get('completions') or []
        tool_images = pend.get('tool_images') or []
        mode = 'train' if trainer.model.training else 'eval'
        step = int(trainer.state.global_step)
        tok = trainer._tokenizer
        special = special_token_ids(tok)
        merge = int(getattr(trainer.processing_class.image_processor, 'merge_size', 2)) ** 2

        cids = output['completion_ids'].tolist()
        cmask = output['completion_mask'].tolist()
        tmask = output['tool_mask'].tolist() if output.get('tool_mask') is not None else [[1] * len(r) for r in cids]
        num_images = list(output.get('num_images') or [0] * len(cids))
        grid = output.get('image_grid_thw')
        grid_rows = grid.prod(dim=-1).tolist() if grid is not None else []
        pv = output.get('pixel_values')
        eos = set(trainer.eos_token_ids) | {tok.pad_token_id}
        raw_lens = pend.get('raw_lens') or [len(r) for r in cids]
        envs = list(trainer.environments or [])

        batch = {
            'mode': mode, 'step': step, 'n': len(cids),
            'fields_checked': ['completion_ids', 'completion_mask', 'tool_mask', 'num_images',
                               'image_grid_thw', 'pixel_values', 'advantages'],
            'pixel_rows': int(pv.shape[0]) if pv is not None else 0,
            'grid_rows_sum': int(sum(grid_rows)),
            'num_images_sum': int(sum(num_images)),
            'tool_images_sum': int(sum(len(x or []) for x in tool_images)),
            'n_images_grid': int(grid.shape[0]) if grid is not None else 0,
        }
        batch['pixel_rows_match_grid'] = batch['pixel_rows'] == batch['grid_rows_sum']
        batch['num_images_match_tool_images'] = batch['num_images_sum'] == batch['tool_images_sum']
        adv = output.get('advantages')
        if adv is not None:
            g = int(trainer.num_generations if mode == 'train' else trainer.num_generations_eval)
            a = adv.view(-1, g)
            batch['n_groups'] = int(a.shape[0])
            batch['n_groups_nonzero_adv'] = int((a.abs().sum(dim=1) > 0).sum().item())

        img_cursor = 0
        mask_ok = True
        for i, ids_padded in enumerate(cids):
            raw_len = int(raw_lens[i])
            ids = ids_padded[:raw_len]
            loss_tokens = int(sum(cmask[i][k] * tmask[i][k] for k in range(len(cmask[i]))))
            truncated = bool(ids) and ids[-1] not in eos
            ma = mask_audit(ids, [1] * raw_len, tmask[i][:raw_len], special)
            mask_ok = mask_ok and ma['ok']
            msgs = completions[i] if i < len(completions) else []
            turns = episode_turns(msgs, self.max_turns)
            n_img = int(num_images[i]) if i < len(num_images) else 0
            rows_i = grid_rows[img_cursor:img_cursor + n_img]
            img_cursor += n_img
            n_pad = sum(1 for t in ids if t == special['image_pad']) if special['image_pad'] is not None else None
            n_vs = sum(1 for t in ids if t == special['vision_start']) if special['vision_start'] is not None else None
            env = envs[i] if i < len(envs) else None
            rec = dict(getattr(env, '_audit', None) or {'error': 'no env audit record'})
            rec.update({
                'mode': mode, 'step': step, 'index': i,
                'completion_tokens_total': raw_len,
                'completion_tokens_model': ma['n_loss_tokens'],
                'loss_mask_tokens': loss_tokens,
                'truncated_no_eos': truncated,
                'mask_truncated_zeroed': truncated and loss_tokens == 0,
                'mask_audit': ma,
                **turns,
                'images': {
                    'env_returned': rec.get('env_images_returned'),
                    'trl_tool_images': len(tool_images[i] or []) if i < len(tool_images) else None,
                    'num_images_field': n_img,
                    'vision_start_tokens': n_vs,
                    'image_pad_tokens': n_pad,
                    'image_pad_expected': int(sum(rows_i) // merge),
                },
            })
            im = rec['images']
            im['consistent'] = (
                im['trl_tool_images'] == n_img == n_vs
                and n_pad == im['image_pad_expected']
                and (im['env_returned'] == n_img or rec['pending_tool_call_at_end'])
            )
            # Hard truncation: mid-gen cut (no EOS), hit completion cap, or pending
            # tool call while still under max_turns (TRL length-stopped the loop).
            # Soft: hit max_turns with pending tool (model looped; limits are fine).
            max_turns_hit = bool(turns.get('max_turns_hit'))
            pending = bool(rec.get('pending_tool_call_at_end'))
            hit_completion_cap = bool(self.max_completion) and raw_len >= self.max_completion
            hard = classify_limit_truncation(
                truncated_no_eos=bool(truncated),
                pending_tool_call_at_end=pending,
                max_turns_hit=max_turns_hit,
                hit_completion_cap=hit_completion_cap,
            )
            rec['hit_completion_cap'] = hit_completion_cap
            rec['turn_cap_hit'] = max_turns_hit
            rec['limit_truncated'] = hard
            self.episodes.append(rec)
            with (self.out / 'episodes.jsonl').open('a') as f:
                f.write(json.dumps(rec, default=str) + '\n')
            if len(self.samples) < 4 and turns['n_parsed_tool_calls'] > 0:
                self.samples.append(self._sample(tok, ids, tmask[i][:raw_len], msgs, rec))
        batch['mask_ok'] = mask_ok

        if pv is not None and 'tool_image_png' not in self.artifacts:
            self._save_first_image(trainer, tool_images, num_images, grid, pv)
        self.batches.append(batch)

    def _sample(self, tok, ids, tmask, msgs, rec) -> dict:
        spans = contiguous_spans(tmask, 1)
        return {
            'task_id': rec.get('task_id'), 'mode': rec.get('mode'), 'step': rec.get('step'),
            'model_spans_raw': [tok.decode(ids[a:b], skip_special_tokens=False)[:3000] for a, b in spans[:4]],
            'env_span_raw_head': [tok.decode(ids[a:b], skip_special_tokens=False)[:600]
                                  for a, b in contiguous_spans(tmask, 0)[:2]],
            'parsed_tool_calls': [m.get('tool_calls') for m in msgs if m.get('role') == 'assistant'][:6],
        }

    def _save_first_image(self, trainer, tool_images, num_images, grid, pv) -> None:
        import numpy as np
        rows = [int(r) for r in grid.prod(dim=-1).tolist()]
        img_idx = row_off = 0
        for i, n in enumerate(num_images):
            if n and i < len(tool_images) and tool_images[i]:
                src = tool_images[i][0]
                self.artifacts['tool_image_png'] = png_b64(src)
                rec = reconstruct_qwen_image(pv[row_off:row_off + rows[img_idx]], grid[img_idx].tolist(),
                                             trainer.processing_class.image_processor)
                self.artifacts['pixel_values_reconstruction_png'] = png_b64(rec)
                ref = np.asarray(src.convert('RGB').resize(rec.size), dtype=np.float32)
                self.reconstruction_mae = float(np.abs(ref - np.asarray(rec, dtype=np.float32)).mean())
                return
            for _ in range(int(n)):
                row_off += rows[img_idx]
                img_idx += 1

    # -- summaries -----------------------------------------------------------
    def episodes_for(self, mode: str) -> list[dict]:
        return [e for e in self.episodes if e.get('mode') == mode]

    def reward_series(self, mode: str = 'train') -> list[dict]:
        by_step: dict[int, list[dict]] = {}
        for e in self.episodes_for(mode):
            by_step.setdefault(int(e['step']), []).append(e)
        out = []
        for s, eps in sorted(by_step.items()):
            out.append({
                'step': s, 'n': len(eps),
                'mean_reward': _mean([e.get('reward') for e in eps]),
                'mean_oriented_accuracy': _mean([e.get('oriented_accuracy') for e in eps]),
                'exact_solves': sum(1 for e in eps if e.get('exact')),
                'submitted': sum(1 for e in eps if e.get('submitted')),
            })
        return out

    def per_task(self, eps: list[dict]) -> dict:
        out: dict[str, dict] = {}
        for e in eps:
            t = out.setdefault(e.get('task_id'), {'n': 0, 'exact': 0, 'oriented': []})
            t['n'] += 1
            t['exact'] += int(bool(e.get('exact')))
            t['oriented'].append(e.get('oriented_accuracy'))
        for t in out.values():
            t['mean_oriented_accuracy'] = _mean(t.pop('oriented'))
        return out


def _mean(xs):
    xs = [float(x) for x in xs if isinstance(x, (int, float))]
    return sum(xs) / len(xs) if xs else None


def _find_visual(model):
    for name, mod in model.named_modules():
        if name.endswith('visual') and hasattr(mod, 'blocks'):
            return mod
    return None


def lora_digest(model) -> str:
    h = hashlib.sha256()
    for n, p in sorted(model.named_parameters(), key=lambda x: x[0]):
        if p.requires_grad:
            h.update(n.encode())
            h.update(p.detach().float().cpu().numpy().tobytes())
    return h.hexdigest()


def grad_norms_by_bucket(model) -> dict:
    sq = {'vision': 0.0, 'lm': 0.0}
    n = {'vision': 0, 'lm': 0}
    for name, p in model.named_parameters():
        if not p.requires_grad or p.grad is None:
            continue
        b = 'vision' if 'visual' in name else 'lm'
        sq[b] += float(p.grad.detach().float().norm().item()) ** 2
        n[b] += 1
    return {f'{b}_grad_norm': sq[b] ** 0.5 for b in sq} | {f'{b}_n_with_grad': n[b] for b in n}


def _strip_wrappers(name: str) -> str:
    while name.startswith('module.'):
        name = name[len('module.'):]
    return name


def lora_snapshot(model) -> dict:
    """CPU fp32 copy of every LoRA tensor (any requires_grad), keyed by wrapper-free name."""
    return {_strip_wrappers(n): (p.detach().float().cpu().clone(), bool(p.requires_grad))
            for n, p in model.named_parameters() if 'lora_' in n}


def lora_census(snap: dict) -> dict:
    out = {'n_tensors': len(snap)}
    for b in ('lm', 'vision'):
        trainable = [t for n, (t, rg) in snap.items() if rg and (('visual' in n) == (b == 'vision'))]
        out[f'n_{b}_trainable_tensors'] = len(trainable)
        out[f'n_{b}_trainable_params'] = int(sum(t.numel() for t in trainable))
    return out


def lora_delta_report(before: dict, model) -> dict:
    """L2 / max-abs LoRA deltas by bucket. Never returns an empty dict: counts say what matched."""
    after = lora_snapshot(model)
    matched = sorted(before.keys() & after.keys())
    sq = {'lm': 0.0, 'vision': 0.0}
    changed = {'lm': 0, 'vision': 0}
    max_abs = 0.0
    for n in matched:
        d = after[n][0] - before[n][0]
        b = 'vision' if 'visual' in n else 'lm'
        sq[b] += float(d.norm().item()) ** 2
        m = float(d.abs().max().item()) if d.numel() else 0.0
        max_abs = max(max_abs, m)
        changed[b] += int(m > 0)
    return {
        'n_before': len(before), 'n_after': len(after), 'n_matched': len(matched),
        'lm_all': sq['lm'] ** 0.5, 'vision_all': sq['vision'] ** 0.5,
        'n_changed_lm_tensors': changed['lm'], 'n_changed_vision_tensors': changed['vision'],
        'max_abs_delta': max_abs,
    }
