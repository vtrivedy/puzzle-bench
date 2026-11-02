#!/usr/bin/env python3
"""E1 oracle-trajectory LoRA SFT warm-start (PLAN-v3) before GRPO.

Builds multi-turn tool trajectories on TRAIN curriculum (≤64 pcs) with a
board view image, LoRA-tunes vision+LM on Qwen3.5-2B, writes adapter to
Modal volume. NOT a full training run — format + correct-edit warm start.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import subprocess
import time
from pathlib import Path

import modal

_HERE = Path(__file__).resolve()
REPO = Path('/opt/jigsaw-bench') if Path('/opt/jigsaw-bench/jigsawbench').is_dir() else _HERE.parents[2]
OUT_LOCAL = Path('/workspace/puzzler-state/runs/overnight-1102/e1_sft')

app = modal.App('jigsaw-c0-e1-sft')
vol = modal.Volume.from_name('jigsaw-c0-calibration', create_if_missing=True)

image = (
    modal.Image.from_registry('nvidia/cuda:12.8.1-devel-ubuntu22.04', add_python='3.12')
    .apt_install('git', 'curl', 'build-essential', 'ffmpeg', 'libgl1', 'libglib2.0-0')
    .pip_install(
        'uv', 'huggingface_hub', 'openai', 'pillow', 'numpy', 'httpx',
        'peft', 'accelerate', 'safetensors', 'torch', 'torchvision',
        'datasets', 'pyarrow',
        'transformers>=5.2.0', 'trl>=0.27.0',
    )
    .env({
        'HF_HOME': '/root/.cache/huggingface',
        'TOKENIZERS_PARALLELISM': 'false',
        'PYTHONPATH': '/opt/jigsaw-bench',
        'TRL_EXPERIMENTAL_SILENCE': '1',
        'JIGSAW_TASKS_ROOT': '/opt/jigsaw-bench/jigsawbench/tasks',
    })
    .add_local_dir(str(REPO / 'jigsawbench'), remote_path='/opt/jigsaw-bench/jigsawbench', copy=True)
    .add_local_file(str(REPO / 'pyproject.toml'), remote_path='/opt/jigsaw-bench/pyproject.toml', copy=True)
    .add_local_dir(str(REPO / 'scripts/c0'), remote_path='/opt/jigsaw-bench/scripts/c0', copy=True)
    .run_commands('pip install mcp==2.3.0 uvicorn==0.54.0 httpx==0.28.1 pillow numpy')
)

hf_secret = modal.Secret.from_name('hf-token')


def _smi() -> float:
    try:
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
            text=True, stderr=subprocess.DEVNULL,
        )
        return max(float(x.strip()) for x in out.strip().splitlines() if x.strip()) / 1024.0
    except Exception:
        return 0.0


def _jsonable(obj):
    """Recursively coerce for Modal return + json.dumps."""
    import math
    if obj is None or isinstance(obj, (str, bool, int)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else str(obj)
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if hasattr(obj, 'item'):
        try:
            return _jsonable(obj.item())
        except Exception:
            pass
    return str(obj)


def _write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(obj), indent=2) + '\n')


def _png_b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode('ascii')


def build_oracle_rows(task_ids: list[str], repeats: int = 2) -> list[dict]:
    """Oracle tool trajs with one board view image in the user turn."""
    from jigsawbench.rl.env import PuzzleToolEnv, oracle_placements

    rows = []
    system = (
        'Solve this visual jigsaw using only the tools status, view, '
        'edit_board, and submit. Call submit exactly once when finished. '
        'Some pieces may already be placed correctly on the board.'
    )
    for tid in task_ids:
        root = Path(f'/opt/jigsaw-bench/jigsawbench/tasks/{tid}')
        if not root.is_dir():
            continue
        instruction = (root / 'instruction.md').read_text()
        for rep in range(max(1, repeats)):
            env = PuzzleToolEnv.open(root)
            placements = list(oracle_placements(root))
            # Prefill half so SFT learns to finish from curriculum state
            n_pre = len(placements) // 2
            pre = placements[:n_pre]
            rest = placements[n_pre:]
            if pre:
                env.call('edit_board', {'placements': pre})
                sess = getattr(env, 'session', None)
                hist = getattr(sess, '_history', None) if sess is not None else None
                if isinstance(hist, list):
                    hist.clear()
            # Capture board view (capped PNG via env image path)
            from jigsawbench.mcp.observations import image_bytes as _ib
            view = env.call('view', {'target': 'board'})
            board_png = None
            for part in (view.content or []):
                if not isinstance(part, dict):
                    continue
                if part.get('type') == 'image' or str(part.get('mimeType', '')).startswith('image/'):
                    try:
                        board_png = _ib(part)
                    except Exception:
                        raw = part.get('data')
                        if isinstance(raw, str):
                            board_png = base64.b64decode(raw)
                        elif isinstance(raw, (bytes, bytearray)):
                            board_png = bytes(raw)
                    if board_png:
                        break
            user_content: list | str
            if board_png:
                user_content = [
                    {'type': 'image', 'image': f'data:image/png;base64,{_png_b64(board_png)}'},
                    {'type': 'text', 'text': instruction},
                ]
            else:
                user_content = instruction

            messages = [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': user_content},
            ]
            # status
            messages.append({'role': 'assistant', 'content': None, 'tool_calls': [
                {'id': 'c0', 'type': 'function', 'function': {'name': 'status', 'arguments': '{}'}}
            ]})
            r = env.call('status', {})
            txt = ''
            if r.content and isinstance(r.content[0], dict):
                txt = r.content[0].get('text') or ''
            messages.append({'role': 'tool', 'tool_call_id': 'c0', 'content': txt[:4000]})
            chunk = 4
            for i in range(0, len(rest), chunk):
                batch = rest[i:i + chunk]
                cid = f'e{i}'
                messages.append({'role': 'assistant', 'content': None, 'tool_calls': [
                    {'id': cid, 'type': 'function', 'function': {
                        'name': 'edit_board',
                        'arguments': json.dumps({'placements': batch}),
                    }}
                ]})
                rr = env.call('edit_board', {'placements': batch})
                messages.append({
                    'role': 'tool', 'tool_call_id': cid,
                    'content': 'ok' if not rr.is_error else 'error',
                })
            messages.append({'role': 'assistant', 'content': None, 'tool_calls': [
                {'id': 'sub', 'type': 'function', 'function': {'name': 'submit', 'arguments': '{}'}}
            ]})
            env.call('submit', {})
            g = env.grade()
            messages.append({'role': 'tool', 'tool_call_id': 'sub', 'content': json.dumps({
                'oriented_accuracy': g.get('oriented_accuracy'),
                'exact': g.get('exact_completion'),
            })})
            env.close()
            rows.append({
                'task_id': tid,
                'repeat': rep,
                'messages': messages,
                'oriented_accuracy': g.get('oriented_accuracy'),
                'exact_completion': g.get('exact_completion'),
                'n_prefill': n_pre,
                'n_rest': len(rest),
                'has_board_image': board_png is not None,
                # Keep PNG out of HF Dataset; used by multimodal train loop.
                'board_png_b64': _png_b64(board_png) if board_png else None,
            })
    return rows


@app.function(
    image=image,
    gpu='H100',
    timeout=2 * 60 * 60,
    memory=65536,
    volumes={'/out': vol},
    secrets=[hf_secret],
)
def sft(
    model_id: str = 'Qwen/Qwen3.5-2B',
    epochs: int = 1,
    repeats: int = 4,
    max_seq_length: int = 8192,
    vision_mode: str = 'lora',
) -> dict:
    import torch
    from datasets import Dataset
    from huggingface_hub import snapshot_download
    from transformers import AutoProcessor
    try:
        from transformers import AutoModelForImageTextToText as ModelCls
    except Exception:
        from transformers import AutoModelForCausalLM as ModelCls
    from peft import get_peft_model, PeftModel
    from trl import SFTConfig, SFTTrainer

    from jigsawbench.rl.lora_targets import (
        select_lora_targets, build_peft_lora_config, partition_param_groups,
        trainable_param_report,
    )
    from jigsawbench.rl.trl_env import TRAIN_TASK_IDS

    # HF token bootstrap (same as grpo_smoke)
    for k in ('HF_TOKEN', 'HUGGINGFACE_HUB_TOKEN', 'hf-token'):
        v = os.environ.get(k) or os.environ.get('HF_TOKEN')
        if v:
            os.environ['HF_TOKEN'] = v
            os.environ['HUGGINGFACE_HUB_TOKEN'] = v
            break

    out = Path('/out/c0/e1_sft')
    out.mkdir(parents=True, exist_ok=True)
    report = {
        'model': model_id,
        'epochs': epochs,
        'repeats': repeats,
        'vision_mode': vision_mode,
        'started': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'purpose': 'E1 SFT warm-start (PLAN-v3) after cold GRPO zero-std',
    }

    task_ids = list(TRAIN_TASK_IDS)
    report['task_ids'] = task_ids
    rows = build_oracle_rows(task_ids, repeats=repeats)
    report['n_rows'] = len(rows)
    report['exact_all'] = all(bool(r.get('exact_completion')) for r in rows) if rows else False
    report['frac_with_board_image'] = (
        sum(1 for r in rows if r.get('has_board_image')) / max(1, len(rows))
    )
    _write(out / 'oracle_rows_meta.json', {
        'n': len(rows),
        'tasks': sorted({r['task_id'] for r in rows}),
        'exact_all': report['exact_all'],
        'frac_with_board_image': report['frac_with_board_image'],
    })
    # Persist messages without huge duplication of meta
    with (out / 'oracle_traj_sft.jsonl').open('w') as f:
        for r in rows:
            # Strip data-URL images from persisted traj (bytes stay on row for train).
            slim_msgs = []
            for m in r['messages']:
                m = dict(m)
                c = m.get('content')
                if isinstance(c, list):
                    m['content'] = [
                        ({'type': 'image'} if isinstance(p, dict) and p.get('type') == 'image' else p)
                        for p in c
                    ]
                slim_msgs.append(m)
            f.write(json.dumps({
                'messages': slim_msgs,
                'task_id': r['task_id'],
                'has_board_image': r.get('has_board_image'),
            }) + '\n')
    vol.commit()

    if not rows or not report['exact_all']:
        report['ok'] = False
        report['error'] = 'oracle traj build failed or non-exact'
        _write(out / 'report.json', report)
        vol.commit()
        return _jsonable(report)

    local = snapshot_download(model_id, local_dir_use_symlinks=False)
    try:
        processor = AutoProcessor.from_pretrained(local, trust_remote_code=True)
    except ImportError as exc:
        # Vision E1 must have a real image processor; text-only fallback left
        # vision lora_B at 0 (e1c). Fail closed.
        report['ok'] = False
        report['error'] = f'AutoProcessor ImportError (need torchvision): {exc}'[:500]
        _write(out / 'report.json', report)
        vol.commit()
        return _jsonable(report)
    if not hasattr(processor, 'image_processor') and not hasattr(processor, 'image_processor_class'):
        # Some processors expose images via __call__ only; require image path.
        report['processor_has_image_processor'] = hasattr(processor, 'image_processor')
    base = ModelCls.from_pretrained(
        local, torch_dtype=torch.bfloat16, trust_remote_code=True, device_map='auto',
    )
    sel = select_lora_targets(base, vision_trainable=True, vision_mode=vision_mode)
    report['lora_selection'] = {
        'counts': sel.get('counts'),
        'n_total': len(sel['lora_target_modules']),
        'mode': sel.get('vision_mode'),
        'examples': sel.get('examples'),
    }
    peft_cfg = build_peft_lora_config(sel['lora_target_modules'], r=8, lora_alpha=16)
    model = get_peft_model(base, peft_cfg)
    report['trainable'] = trainable_param_report(model)
    model.print_trainable_parameters()

    vision_lr, lm_lr = 5e-6, 1e-5
    groups = partition_param_groups(model, vision_lr=vision_lr, lm_lr=lm_lr)
    opt = torch.optim.AdamW(groups, weight_decay=0.0)
    report['lrs'] = {'vision_lr': vision_lr, 'lm_lr': lm_lr}

    # Multimodal train loop: text-only SFT (e1c) left vision lora_B at 0 —
    # PEFT never saw image activations. Forward real board PNGs here.
    from PIL import Image

    def _norm_messages_for_processor(msgs):
        norm = []
        for m in msgs:
            m = dict(m)
            if m.get('role') == 'assistant' and m.get('tool_calls') and not m.get('content'):
                calls = []
                for tc in m['tool_calls']:
                    fn = tc.get('function') or {}
                    calls.append(f"call {fn.get('name')} {fn.get('arguments')}")
                m['content'] = '\n'.join(calls)
                m.pop('tool_calls', None)
            if m.get('role') == 'tool':
                m = {'role': 'user', 'content': f"Tool result: {m.get('content')}"}
            c = m.get('content')
            if isinstance(c, list):
                # Keep image parts as type=image without giant data URLs;
                # actual PIL is passed via processor(images=...).
                new_c = []
                for part in c:
                    if isinstance(part, dict) and part.get('type') == 'image':
                        new_c.append({'type': 'image'})
                    elif isinstance(part, dict) and part.get('type') == 'text':
                        new_c.append({'type': 'text', 'text': part.get('text') or ''})
                    elif isinstance(part, str):
                        new_c.append({'type': 'text', 'text': part})
                m['content'] = new_c if new_c else str(c)
            norm.append(m)
        return norm

    def _row_to_batch(row):
        msgs = _norm_messages_for_processor(row['messages'])
        try:
            text = processor.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=False,
                chat_template_kwargs={'enable_thinking': False},
            )
        except TypeError:
            text = processor.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=False,
            )
        images = None
        b64 = row.get('board_png_b64')
        if b64:
            images = [Image.open(io.BytesIO(base64.b64decode(b64))).convert('RGB')]
        if images is not None and hasattr(processor, 'image_processor'):
            batch = processor(
                text=[text], images=images, return_tensors='pt', padding=True,
            )
        else:
            # Tokenizer-only fallback (should not happen once torchvision is present)
            batch = processor(text=[text], return_tensors='pt', padding=True)
            if not isinstance(batch, dict):
                batch = {'input_ids': batch.input_ids, 'attention_mask': batch.attention_mask}
        # Truncate to max_seq_length
        for k, v in list(batch.items()):
            if hasattr(v, 'shape') and v.dim() >= 2 and v.shape[-1] > max_seq_length:
                batch[k] = v[..., :max_seq_length]
        return batch, bool(images)

    # Drop huge b64 from meta dump already written; count modality
    report['multimodal_train'] = True
    report['n_rows_with_image'] = sum(1 for r in rows if r.get('board_png_b64'))

    model.train()
    device = next(model.parameters()).device
    t0 = time.time()
    v0 = _smi()
    log_hist = []
    global_step = 0
    accum = 4
    opt.zero_grad(set_to_none=True)
    running = 0.0
    n_img_fwd = 0
    n_txt_fwd = 0
    for ep in range(max(1, epochs)):
        for ri, row in enumerate(rows):
            batch, used_img = _row_to_batch(row)
            if used_img:
                n_img_fwd += 1
            else:
                n_txt_fwd += 1
            batch = {
                k: (v.to(device) if hasattr(v, 'to') else v)
                for k, v in batch.items()
            }
            labels = batch['input_ids'].clone()
            # Mask pad
            pad_id = getattr(getattr(processor, 'tokenizer', processor), 'pad_token_id', None)
            if pad_id is not None:
                labels[labels == pad_id] = -100
            out_m = model(**batch, labels=labels)
            loss = out_m.loss / accum
            loss.backward()
            running += float(loss.detach().float().item()) * accum
            global_step += 1
            if global_step % accum == 0:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
                opt.zero_grad(set_to_none=True)
                entry = {
                    'loss': running / accum,
                    'epoch': ep + (ri + 1) / max(1, len(rows)),
                    'step': global_step // accum,
                    'n_img_fwd': n_img_fwd,
                    'n_txt_fwd': n_txt_fwd,
                }
                log_hist.append(entry)
                running = 0.0
        # flush remainder
        if global_step % accum != 0:
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            opt.zero_grad(set_to_none=True)
    wall = time.time() - t0
    v1 = _smi()
    report['train'] = {
        'metrics': {
            'train_loss': (sum(e['loss'] for e in log_hist) / max(1, len(log_hist))) if log_hist else None,
            'n_optimizer_steps': len(log_hist),
            'n_img_fwd': n_img_fwd,
            'n_txt_fwd': n_txt_fwd,
        },
        'log_history_tail': log_hist[-12:],
        'wall_sec': wall,
        'vram_gb_smi_before': v0,
        'vram_gb_smi_after': v1,
        'peak_vram_gb_smi': max(v0, v1),
        'path': 'multimodal_manual_loop',
    }
    # Audit vision lora_B immediately (fail closed if still zero)
    try:
        vis_b_nz = 0
        vis_b_n = 0
        for name, param in model.named_parameters():
            if 'visual' in name and 'lora_B' in name and param.requires_grad:
                vis_b_n += 1
                if float(param.detach().float().norm().item()) > 1e-8:
                    vis_b_nz += 1
        report['vision_lora_B_audit'] = {
            'n': vis_b_n, 'nonzero': vis_b_nz,
            'ok': vis_b_nz > 0,
        }
        if vis_b_nz == 0:
            report['ok'] = False
            report['error'] = 'vision lora_B still zero after multimodal SFT'
    except Exception as exc:
        report['vision_lora_B_audit'] = {'error': str(exc)[:300]}

    adapter_dir = out / 'adapter'
    adapter_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(adapter_dir))
    if hasattr(processor, 'save_pretrained'):
        processor.save_pretrained(str(adapter_dir))

    log_hist = list(getattr(getattr(trainer, 'state', None), 'log_history', []) or [])
    report['train'] = {
        'metrics': dict(train_out.metrics) if train_out and train_out.metrics else {},
        'log_history_tail': log_hist[-12:],
        'wall_sec': wall,
        'vram_gb_smi_before': v0,
        'vram_gb_smi_after': v1,
        'peak_vram_gb_smi': max(v0, v1),
    }
    report['adapter_dir'] = str(adapter_dir)
    if report.get('ok') is not False:
        report['ok'] = True
    report['finished'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    _write(out / 'report.json', report)
    vol.commit()
    # Also mirror a small local-facing copy name
    _write(out / 'Qwen_E1_SFT_report.json', report)
    vol.commit()
    return _jsonable(report)


@app.local_entrypoint()
def main(
    model: str = 'Qwen/Qwen3.5-2B',
    epochs: int = 1,
    repeats: int = 4,
    max_seq_length: int = 8192,
):
    OUT_LOCAL.mkdir(parents=True, exist_ok=True)
    print(f'E1 SFT launch model={model} epochs={epochs} repeats={repeats}')
    rep = sft.remote(
        model_id=model,
        epochs=epochs,
        repeats=repeats,
        max_seq_length=max_seq_length,
    )
    path = OUT_LOCAL / 'report.json'
    path.write_text(json.dumps(rep, indent=2) + '\n')
    print('ok=', rep.get('ok'), 'n_rows=', rep.get('n_rows'), 'exact_all=', rep.get('exact_all'))
    print('wrote', path)
