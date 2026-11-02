#!/usr/bin/env python3
"""E2-fast GRPO: Qwen/Qwen3.5-4B (hybrid GDN) + native TRL GRPOTrainer + PuzzleToolTRLEnv.

Stack reused from scripts/c0/grpo_smoke.py: CUDA 13 image, pinned vLLM nightly
(c215f148), GDN kernels (FLA + causal-conv1d) installed AFTER vLLM. Knobs come
from scripts/e2_fast/tasks.json; nothing here invents a loss or kernel.

Modes (`modal run scripts/e2_fast/grpo_fast.py --mode <m>`):
  baseline  LR=0, G=2, 2 train prompts x 2 steps; gate: mean partial in (0, 1)
  nolearn   LR=0, CONSENSUS G x prompts, 2 updates; gate: s/update << 100
  verify    LR=config, 2 updates, small G; every gate incl. vLLM sync logprob probe
  learn     LR=config, ~30 updates; LoRA deltas, reward trend, sealed eval before/after

Every mode records evidence for all applicable gates (see BRIEF gates 1-11) in
report.json; non-applicable gates are pass=None. `ok` = every required gate passed.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import modal

_HERE = Path(__file__).resolve()
REPO = Path('/opt/jigsaw-bench') if Path('/opt/jigsaw-bench/jigsawbench').is_dir() else _HERE.parents[2]
OUT_LOCAL = Path('/workspace/puzzler-state/runs/e2/fast/results')
TASKS_CFG = json.loads((REPO / 'scripts/e2_fast/tasks.json').read_text())

# Exact nightly pin (bare --extra-index-url can resolve to PyPI 0.32.0 on Modal).
VLLM_PIN = {
    'index_commit': 'c215f14835241ea86086630e010a2fbe3e3fe951',
    'version': '0.33.0rc1.dev466+gc215f1483',
    'wheel_x86_64': (
        'https://wheels.vllm.ai/c215f14835241ea86086630e010a2fbe3e3fe951/'
        'vllm-0.33.0rc1.dev466%2Bgc215f1483-cp38-abi3-manylinux_2_28_x86_64.whl'
    ),
}

app = modal.App('jigsaw-e2-fast')
vol = modal.Volume.from_name('jigsaw-e2-fast', create_if_missing=True)

image = (
    modal.Image.from_registry('nvidia/cuda:13.0.2-devel-ubuntu22.04', add_python='3.12')
    .apt_install('git', 'curl', 'build-essential', 'g++', 'ffmpeg', 'libgl1', 'libglib2.0-0')
    .pip_install(
        'uv', 'huggingface_hub', 'openai', 'pillow', 'numpy', 'httpx',
        'peft', 'accelerate', 'safetensors', 'torch', 'datasets',
        'transformers>=5.2.0', 'trl>=0.27.0',
    )
    .run_commands(f'pip install --no-cache-dir "{VLLM_PIN["wheel_x86_64"]}"')
    # Installer must be present before GDN build (REVIEW6 R3: kernels AFTER vLLM).
    .add_local_file(
        str(REPO / 'scripts/c0/install_gdn_kernels.py'),
        remote_path='/opt/jigsaw-bench/scripts/c0/install_gdn_kernels.py',
        copy=True,
    )
    .run_commands('python /opt/jigsaw-bench/scripts/c0/install_gdn_kernels.py')
    .env({
        'HF_HOME': '/root/.cache/huggingface',
        'TOKENIZERS_PARALLELISM': 'false',
        'VLLM_WORKER_MULTIPROC_METHOD': 'spawn',
        'PYTHONPATH': '/opt/jigsaw-bench',
        'TRL_EXPERIMENTAL_SILENCE': '1',
        'JIGSAW_TASKS_ROOT': '/opt/jigsaw-bench/jigsawbench/tasks',
    })
    .add_local_dir(str(REPO / 'jigsawbench'), remote_path='/opt/jigsaw-bench/jigsawbench', copy=True)
    .add_local_file(str(REPO / 'pyproject.toml'), remote_path='/opt/jigsaw-bench/pyproject.toml', copy=True)
    .add_local_dir(str(REPO / 'scripts/c0'), remote_path='/opt/jigsaw-bench/scripts/c0', copy=True)
    .add_local_dir(str(REPO / 'scripts/e2_fast'), remote_path='/opt/jigsaw-bench/scripts/e2_fast', copy=True)
    # Modal entrypoint is /root/grpo_fast.py; keep helper beside it too (ap-XaoZy FileNotFoundError).
    .add_local_file(str(REPO / 'scripts/e2_fast/probe_logprob.py'), remote_path='/root/probe_logprob.py', copy=True)
    .run_commands('pip install mcp==2.3.0 uvicorn==0.54.0 httpx==0.28.1 pillow numpy')
)

hf_secret = modal.Secret.from_name('hf-token')

PROBE_TEXT = 'Describe the puzzle board briefly.'
PROBE_ANSWER = 'The board shows a partially assembled jigsaw puzzle with several pieces placed.'

# mode -> (steps, group, prompts_per_update, learning, dynamic_sampling, sealed_eval)
MODE_PRESETS = {
    'baseline': (2, 2, 2, False, False, False),
    'nolearn': (2, None, None, False, True, False),
    # 4 full-LR steps: ap-bEh9 verify-trl4 had warmup=1 → only 1 update → |Δlogp| under g7 noise floor
    'verify': (4, 4, 2, True, True, False),
    'learn': (30, None, None, True, True, True),
}


def _warmup_steps_for_run(steps: int, recipe_warmup: int) -> int:
    """Use full LR on every step when the run is shorter than recipe warmup.

    ap-bEh9 verify-official-trl4: warmup_steps=min(10, steps-1)=1 left step0 at LR=0
    so only one tiny LoRA update (max|Δ|≈1e-5). g7 then failed: |delta_vllm|=0.013
    < 10×noise thr=0.018 and signed HF/vLLM ratio flipped at the noise floor.
    Learn (30 steps) still uses recipe warmup=10.
    """
    rw = int(recipe_warmup)
    if int(steps) < rw:
        return 0
    return rw


def _smi() -> float:
    try:
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
            text=True, stderr=subprocess.DEVNULL,
        )
        return max(float(x.strip()) for x in out.strip().splitlines() if x.strip()) / 1024.0
    except Exception:
        return 0.0


def _write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + '\n')


def _hf_token():
    for key in ('HF_TOKEN', 'HUGGINGFACE_TOKEN', 'HUGGING_FACE_HUB_TOKEN',
                'HUGGINGFACE_HUB_TOKEN', 'huggingface', 'hf_token', 'token'):
        if os.environ.get(key):
            os.environ['HUGGING_FACE_HUB_TOKEN'] = os.environ[key]
            os.environ['HF_TOKEN'] = os.environ[key]
            return


def _download(model_id: str) -> str:
    from huggingface_hub import snapshot_download
    last = None
    for attempt in range(1, 6):
        try:
            return snapshot_download(model_id)
        except Exception as exc:
            last = exc
            print(f'snapshot_download {attempt}/5: {type(exc).__name__}: {exc}', flush=True)
            time.sleep(5 * attempt)
    raise RuntimeError(f'snapshot_download failed: {last}')


# --------------------------------------------------------------- gate 2: stack

def _stack_evidence() -> dict:
    """vLLM pin, GDN kernel imports, and which implementation transformers dispatches to."""
    import importlib

    from jigsawbench.rl.grpo_audit import kernel_impl
    ev: dict = {}
    import vllm
    ev['vllm_version'] = getattr(vllm, '__version__', None)
    ev['vllm_pin_version'] = VLLM_PIN['version']
    for mod in ('fla', 'causal_conv1d', 'trl', 'transformers', 'peft', 'torch'):
        try:
            m = importlib.import_module(mod)
            ev[f'{mod}_version'] = getattr(m, '__version__', 'unknown')
        except Exception as exc:
            ev[f'{mod}_error'] = f'{type(exc).__name__}: {exc}'
    mq = importlib.import_module('transformers.models.qwen3_5.modeling_qwen3_5')
    ev['hf_gdn_dispatch'] = {
        name: kernel_impl(getattr(mq, name))
        for name in ('torch_chunk_gated_delta_rule', 'torch_recurrent_gated_delta_rule',
                     'causal_conv1d_fn', 'causal_conv1d_update')
        if getattr(mq, name, None) is not None
    }
    return ev


# --------------------------------------------------- gate 7: fixed sync probe

def _probe_logprob_candidates(script_file: str | Path | None = None) -> list[Path]:
    """Resolve probe_logprob.py under local, image, and Modal /root mounts.

    Modal runs the entrypoint as /root/grpo_fast.py (ap-XaoZy… FileNotFoundError),
    while add_local_dir copies scripts/e2_fast → /opt/jigsaw-bench/scripts/e2_fast.
    """
    here = Path(script_file or __file__).resolve()
    return [
        here.parent / 'probe_logprob.py',
        Path('/opt/jigsaw-bench/scripts/e2_fast/probe_logprob.py'),
        Path('/root/probe_logprob.py'),
        REPO / 'scripts' / 'e2_fast' / 'probe_logprob.py',
    ]


def _load_probe_logprob(script_file: str | Path | None = None):
    import importlib.util
    tried: list[str] = []
    for p in _probe_logprob_candidates(script_file):
        tried.append(str(p))
        try:
            ok = p.is_file()
        except OSError:
            ok = False
        if not ok:
            continue
        spec = importlib.util.spec_from_file_location('e2_fast_probe_logprob', p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    raise FileNotFoundError(
        'probe_logprob.py not found for Modal/local mounts; tried: ' + ', '.join(tried)
    )


_probe_lp = _load_probe_logprob()
_PROBE_PROMPT_LOGPROBS = _probe_lp.PROBE_PROMPT_LOGPROBS
_PROBE_VISION_SPECIALS = _probe_lp.PROBE_VISION_SPECIALS
_mean_prompt_token_logprob = _probe_lp.mean_prompt_token_logprob
_probe_score_from = _probe_lp.probe_score_from


def _build_probe(processor):
    """One fixed multimodal prompt (board image + text + fixed answer) as token ids."""
    from jigsawbench.rl.vision_probe import load_probe_images
    probe = next(p for p in load_probe_images() if p['view'] == 'board')
    messages = [
        {'role': 'user', 'content': [{'type': 'image'}, {'type': 'text', 'text': PROBE_TEXT}]},
        {'role': 'assistant', 'content': PROBE_ANSWER},
    ]
    text = processor.apply_chat_template(messages, tokenize=False)
    inputs = processor(text=[text], images=[probe['image']], return_tensors='pt')
    ids = inputs['input_ids'][0].tolist()
    score_from = _probe_score_from(ids, processor.tokenizer)
    return {'inputs': inputs, 'ids': ids, 'image': probe['image'], 'score_from': score_from,
            'image_path': str(probe.get('abs_path')), 'n_scored': len(ids) - score_from}


def _hf_probe_logprob(model, probe) -> float:
    import torch
    was_training = model.training
    model.eval()
    try:
        with torch.no_grad():
            dev = next(p for p in model.parameters()).device
            out = model(**{k: v.to(dev) for k, v in probe['inputs'].items()})
        logits = out.logits[0, :-1].float()
        tgt = probe['inputs']['input_ids'][0, 1:].to(logits.device)
        lp = torch.log_softmax(logits, dim=-1).gather(-1, tgt[:, None]).squeeze(-1)
        return float(lp[probe['score_from'] - 1:].mean().item())
    finally:
        model.train(was_training)


def _vllm_probe_tokenizer(trainer):
    pc = getattr(trainer, 'processing_class', None)
    if pc is None:
        raise RuntimeError('trainer.processing_class missing; needed to score expanded vLLM prompt')
    return getattr(pc, 'tokenizer', pc)


def _vllm_probe_logprob(trainer, probe) -> float:
    """Push current training weights via TRL's own sync_weights, then score the probe in vLLM.

    ap-mljBe…: vLLM expands image placeholders (plp len 1187 vs HF ids 612). Always score
    against ``RequestOutput.prompt_token_ids`` (post-expansion), not the HF probe ids.
    """
    from vllm import SamplingParams
    vg = trainer.vllm_generation
    vg.sync_weights()  # same code path GRPOTrainer uses before each rollout batch
    sleep = bool(getattr(vg, 'enable_sleep_mode', False))
    if sleep:
        vg.llm.wake_up(tags=['kv_cache'])
    try:
        outs = vg.llm.generate(
            [{'prompt_token_ids': probe['ids'], 'multi_modal_data': {'image': probe['image']}}],
            sampling_params=SamplingParams(
                max_tokens=1, temperature=1.0, prompt_logprobs=_PROBE_PROMPT_LOGPROBS,
            ),
            use_tqdm=False,
        )
    finally:
        if sleep:
            vg.llm.sleep(level=2)
            vg._llm_weights_sleeping = True
    out = outs[0]
    vllm_ids = list(out.prompt_token_ids)
    score_from = _probe_score_from(vllm_ids, _vllm_probe_tokenizer(trainer))
    return _mean_prompt_token_logprob(out.prompt_logprobs, vllm_ids, score_from)


def _sync_probe(trainer, probe) -> dict:
    from jigsawbench.rl.grpo_audit import lora_digest
    m = trainer.accelerator.unwrap_model(trainer.model)
    return {
        'lora_sha256': lora_digest(m),
        'vllm_mean_logprob': _vllm_probe_logprob(trainer, probe),
        'vllm_mean_logprob_repeat': _vllm_probe_logprob(trainer, probe),
        'hf_mean_logprob': _hf_probe_logprob(m, probe),
    }


def _sync_gate(before: dict, after: dict) -> dict:
    d_v = after['vllm_mean_logprob'] - before['vllm_mean_logprob']
    d_h = after['hf_mean_logprob'] - before['hf_mean_logprob']
    noise = max(abs(before['vllm_mean_logprob_repeat'] - before['vllm_mean_logprob']),
                abs(after['vllm_mean_logprob_repeat'] - after['vllm_mean_logprob']))
    thr = max(1e-4, 10 * noise)
    ratio = (d_v / d_h) if abs(d_h) > 0 else None
    ev = {'before': before, 'after': after, 'delta_vllm': d_v, 'delta_hf': d_h,
          'vllm_repeat_noise': noise, 'change_threshold': thr, 'vllm_over_hf_ratio': ratio,
          'rule': 'hash changed AND |delta_vllm|>thr AND |delta_hf|>thr AND ratio in [0.5, 2]'}
    passed = (before['lora_sha256'] != after['lora_sha256'] and abs(d_v) > thr and abs(d_h) > thr
              and ratio is not None and 0.5 <= ratio <= 2.0)
    return {'pass': passed, 'required': True, 'evidence': ev}


# ------------------------------------------------------------------- trainer

def _build(*, cfg: dict, local: str, out: Path, report: dict, audit_cls):
    import torch
    from peft import get_peft_model
    from transformers import AutoModelForImageTextToText, AutoProcessor, TrainerCallback, get_scheduler
    from trl import GRPOConfig, GRPOTrainer

    from jigsawbench.rl.dynamic_sampling import install_dynamic_sampling
    from jigsawbench.rl.grpo_audit import grad_norms_by_bucket
    from jigsawbench.rl.lora_targets import (
        build_peft_lora_config, partition_param_groups, select_lora_targets, trainable_param_report,
    )
    from jigsawbench.rl.phase_timing import install_trl_timers
    from jigsawbench.rl.rope_safe import install_rope_safe_logps
    from jigsawbench.rl.trl_env import make_c0_dataset

    t = TASKS_CFG['trl']
    lcfg = TASKS_CFG['lora']
    processor = AutoProcessor.from_pretrained(local)
    base = AutoModelForImageTextToText.from_pretrained(local, dtype=torch.bfloat16, device_map='cuda')
    report['model_config'] = {
        'layer_types': list(getattr(base.config.get_text_config(), 'layer_types', []) or []),
        'tie_word_embeddings': bool(getattr(base.config.get_text_config(), 'tie_word_embeddings', False)
                                    or getattr(base.config, 'tie_word_embeddings', False)),
        'cast_lm_head_to_fp32': 'not set (tied embeddings; TRL supports it only when untied)',
    }
    sel = select_lora_targets(base, vision_trainable=True, vision_mode='lora', include_lm=True)
    names = sel['lora_target_modules']
    report['lora_selection'] = {
        'counts': sel['counts'], 'examples': sel['examples'], 'n_targets': len(names),
        'n_vision_blocks': sum(1 for n in names if 'visual.blocks' in n),
        'n_vision_merger': sum(1 for n in names if 'visual.merger' in n),
        'n_gdn_linear_attn': sum(1 for n in names if '.linear_attn.' in n),
        'n_self_attn': sum(1 for n in names if '.self_attn.' in n),
        'n_mlp': sum(1 for n in names if '.mlp.' in n and 'visual' not in n),
    }
    ls = report['lora_selection']
    if not (ls['n_vision_blocks'] and ls['n_vision_merger'] and ls['n_gdn_linear_attn'] and ls['n_self_attn']):
        raise RuntimeError(f'LoRA target set incomplete (vision blocks/merger + GDN + self_attn required): {ls}')
    peft_cfg = build_peft_lora_config(names, r=lcfg['r'], lora_alpha=lcfg['lora_alpha'],
                                      lora_dropout=lcfg['lora_dropout'])
    model = get_peft_model(base, peft_cfg)
    report['trainable'] = trainable_param_report(model)

    lr = float(t['learning_rate']) if cfg['learning'] else 0.0
    groups = partition_param_groups(model, vision_lr=lr, lm_lr=lr)
    opt = torch.optim.AdamW(groups, lr=lr, betas=(0.9, t['adam_beta2']), weight_decay=t['weight_decay'])

    g, ppu, steps = cfg['group'], cfg['prompts_per_update'], cfg['steps']
    train_ds = make_c0_dataset(cfg['train_ids'], repeats=steps * ppu * 4,
                               prefill_fraction=cfg['prefill'] or None)
    bad = sorted(set(train_ds['task_id']) - set(cfg['train_ids']))
    if bad:
        raise AssertionError(f'train dataset contains non-train ids {bad}')
    eval_ds = make_c0_dataset(cfg['eval_ids'], repeats=1, prefill_fraction=0.0) if cfg['sealed_eval'] else None
    sg = cfg['sealed_generations']

    args = GRPOConfig(
        output_dir=str(out / 'trainer'),
        max_steps=steps,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=g * ppu,
        generation_batch_size=g * ppu,
        num_generations=g,
        num_generations_eval=sg,
        per_device_eval_batch_size=sg * len(cfg['eval_ids']),
        max_completion_length=cfg['max_completion'],
        max_tool_calling_iterations=cfg['max_turns'],
        loss_type=t['loss_type'],
        beta=t['beta'],
        epsilon=t['epsilon'],
        epsilon_high=t['epsilon_high'],
        importance_sampling_level=t['importance_sampling_level'],
        mask_truncated_completions=t['mask_truncated_completions'],
        bf16=True,
        learning_rate=lr,
        weight_decay=t['weight_decay'],
        adam_beta1=0.9,
        adam_beta2=t['adam_beta2'],
        lr_scheduler_type=t['lr_scheduler_type'],
        warmup_steps=_warmup_steps_for_run(steps, t['warmup_steps']),
        max_grad_norm=t['max_grad_norm'],
        disable_dropout=t['disable_dropout'],
        logging_steps=1,
        report_to='none',
        use_vllm=True,
        vllm_mode=t['vllm_mode'],
        vllm_enable_sleep_mode=cfg['sleep'],
        vllm_gpu_memory_utilization=cfg['vllm_util'],
        vllm_max_model_length=cfg['max_model_len'],
        vllm_importance_sampling_correction=t['vllm_importance_sampling_correction'],
        vllm_importance_sampling_mode=t['vllm_importance_sampling_mode'],
        vllm_importance_sampling_clip_max=t['vllm_importance_sampling_clip_max'],
        chat_template_kwargs={'enable_thinking': bool(TASKS_CFG['enable_thinking'])},
        # TRL 1.17.1 defaults / recommended (see results/RECIPE_SOURCE.md)
        num_iterations=1,  # on-policy; TRL still computes old_logprobs when vLLM IS is on
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={'use_reentrant': False},  # TRL recommended non-reentrant
        remove_unused_columns=False,
        num_train_epochs=1,
        pad_to_multiple_of=None,  # GRPOConfig "auto" -> None on non-Neuron
    )
    report['recipe'] = {k: getattr(args, k) for k in (
        'num_generations', 'generation_batch_size', 'gradient_accumulation_steps', 'steps_per_generation',
        'per_device_train_batch_size', 'num_iterations', 'learning_rate',
        'loss_type', 'beta', 'epsilon', 'epsilon_high', 'importance_sampling_level',
        'vllm_importance_sampling_mode', 'vllm_importance_sampling_clip_max', 'vllm_enable_sleep_mode',
        'vllm_gpu_memory_utilization', 'vllm_max_model_length', 'max_completion_length',
        'max_tool_calling_iterations', 'mask_truncated_completions', 'disable_dropout',
        'weight_decay', 'adam_beta2', 'warmup_steps', 'max_grad_norm', 'chat_template_kwargs',
        'num_generations_eval', 'per_device_eval_batch_size', 'bf16', 'gradient_checkpointing',
        'gradient_checkpointing_kwargs', 'pad_to_multiple_of', 'use_vllm', 'vllm_mode',
    )}
    # TRL derives max_num_seqs = per_device_train_batch_size * vllm_tensor_parallel_size * steps_per_generation
    report['recipe']['vllm_max_num_seqs_derived'] = (
        int(args.per_device_train_batch_size) * int(args.vllm_tensor_parallel_size)
        * int(args.steps_per_generation)
    )
    report['recipe']['lora'] = {'r': peft_cfg.r, 'alpha': peft_cfg.lora_alpha, 'dropout': peft_cfg.lora_dropout}
    report['recipe']['prompts_per_update'] = ppu
    report['recipe']['dynamic_sampling'] = cfg['dynamic_sampling']

    class GradCallback(TrainerCallback):
        def __init__(self):
            self.rows = []

        def on_pre_optimizer_step(self, args, state, control, model=None, **kwargs):
            if model is not None:
                self.rows.append({'step': int(state.global_step), **grad_norms_by_bucket(model)})

    grad_cb = GradCallback()
    trainer = GRPOTrainer(
        model=model, args=args, train_dataset=train_ds, eval_dataset=eval_ds,
        processing_class=processor, environment_factory=audit_cls,
        optimizers=(opt, get_scheduler(args.lr_scheduler_type, optimizer=opt,
                                       num_warmup_steps=args.warmup_steps, num_training_steps=steps)),
        callbacks=[grad_cb],
    )
    install_rope_safe_logps(trainer)
    return trainer, processor, grad_cb, install_dynamic_sampling, install_trl_timers


# --------------------------------------------------------------------- gates

def g10_throughput_ok(
    *,
    tok_s: float,
    batch_ok: bool,
    overhead_reported: bool,
    tok_s_floor: float = 400.0,
) -> bool:
    """Required g10: throughput + batching + overhead reported (not wall-clock <<100)."""
    return bool(tok_s >= tok_s_floor and batch_ok and overhead_reported)


def _gates(*, mode: str, cfg: dict, report: dict, audit, sync: dict | None) -> dict:
    from jigsawbench.rl.grpo_audit import _mean, gate
    learning = cfg['learning']
    train_eps = audit.episodes_for('train')
    all_eps = audit.episodes
    G: dict = {}

    # 1 baseline signal (partial in (0, 1))
    mp = _mean([e.get('oriented_accuracy') for e in train_eps])
    G['g1_baseline_partial'] = gate(
        mp is not None and 0.0 < mp < 1.0,
        {'mean_oriented_accuracy': mp, 'n': len(train_eps),
         'mean_reward_delta': _mean([e.get('reward') for e in train_eps]),
         'prefill_fraction': cfg['prefill']},
        required=(mode == 'baseline'))

    # 2 GDN + vLLM
    st = report.get('stack') or {}
    disp = st.get('hf_gdn_dispatch') or {}
    G['g2_gdn_vllm'] = gate(
        st.get('vllm_version') == VLLM_PIN['version'] and 'fla_version' in st
        and 'causal_conv1d_version' in st and bool(disp) and all(d.get('fast') for d in disp.values())
        and not report.get('kernel_fallback_warnings'),
        {'stack': st, 'fallback_warnings': report.get('kernel_fallback_warnings')})

    # 3 images reach the model
    batches = [b for b in audit.batches if 'error' not in b]
    view_eps = [e for e in all_eps if 'view' in (e.get('env_tool_calls') or [])]
    img_ok_eps = [e for e in view_eps if (e.get('images') or {}).get('consistent')]
    G['g3_images'] = gate(
        bool(view_eps) and len(img_ok_eps) == len(view_eps)
        and all(b['pixel_rows_match_grid'] and b['num_images_match_tool_images'] for b in batches)
        and sum(b['pixel_rows'] for b in batches) > 0
        and audit.vision_forward.get('calls', 0) > 0
        and 'tool_image_png' in audit.artifacts
        and (getattr(audit, 'reconstruction_mae', None) is not None and audit.reconstruction_mae < 8.0),
        {'n_view_episodes': len(view_eps), 'n_consistent': len(img_ok_eps),
         'pixel_rows_total': sum(b['pixel_rows'] for b in batches),
         'vision_forward': audit.vision_forward,
         'reconstruction_mae_0_255': getattr(audit, 'reconstruction_mae', None),
         'artifacts': sorted(audit.artifacts),
         'audit_batch_errors': [b['error'] for b in audit.batches if 'error' in b]})

    # 4 tool-call parsing with the Qwen3.5 template
    emitted = sum(((e.get('mask_audit') or {}).get('tool_call_tokens_in_loss') or 0) for e in all_eps)
    parsed = sum(e.get('n_parsed_tool_calls') or 0 for e in all_eps)
    executed = sum(len(e.get('env_tool_calls') or []) for e in all_eps)
    rate = parsed / emitted if emitted else None
    G['g4_tool_parse'] = gate(
        parsed > 0 and rate is not None and rate >= 0.9,
        {'tool_call_tokens_emitted': emitted, 'parsed_tool_calls': parsed, 'env_executed_calls': executed,
         'parse_rate': rate, 'tool_names_seen': sorted({n for e in all_eps for n in (e.get('tool_names') or []) if n}),
         'samples': audit.samples[:2]})

    # 5 grader parity (env reward vs fresh-process task grader)
    errs = [e for e in all_eps if 'standalone_error' in e or 'error' in e]
    worst = max([e.get('parity_abs_diff', 0.0) for e in all_eps] + [0.0])
    worst_r = max([e.get('parity_reward_abs_diff', 0.0) for e in all_eps] + [0.0])
    G['g5_grader_parity'] = gate(
        bool(all_eps) and not errs and worst <= 1e-6 and worst_r <= 1e-6
        and all(e.get('parity_exact_match') for e in all_eps),
        {'n': len(all_eps), 'max_abs_diff_oriented': worst, 'max_abs_diff_reward': worst_r,
         'errors': [e.get('standalone_error') or e.get('error') for e in errs][:5]})

    # 6 loss masking
    bad_mask = [e for e in all_eps if not (e.get('mask_audit') or {}).get('ok')]
    G['g6_loss_mask'] = gate(
        bool(all_eps) and not bad_mask and all(b.get('mask_ok') for b in batches),
        {'trl_fields': ['completion_ids', 'completion_mask', 'tool_mask'],
         'rule': 'loss = completion_mask*tool_mask; no <tool_response>/<|image_pad|>/<|vision_start|> in loss; '
                 'every env span contains <tool_response>',
         'n_episodes': len(all_eps), 'n_bad': len(bad_mask),
         'loss_tokens': sum(e.get('loss_mask_tokens') or 0 for e in all_eps),
         'env_tokens': sum((e.get('mask_audit') or {}).get('n_env_tokens') or 0 for e in all_eps),
         'bad_examples': [e.get('mask_audit') for e in bad_mask[:3]]})

    # 7 vLLM weight sync
    G['g7_vllm_sync'] = sync if sync is not None else gate(None, {'reason': 'LR=0 mode'}, required=False)

    # 8 train/sealed disjoint at runtime
    tr_seen = {e.get('task_id') for e in train_eps}
    ev_seen = {e.get('task_id') for e in audit.episodes_for('eval')}
    G['g8_disjoint'] = gate(
        not (set(cfg['train_ids']) & set(cfg['eval_ids'])) and tr_seen <= set(cfg['train_ids'])
        and not (tr_seen & set(cfg['eval_ids'])) and ev_seen <= set(cfg['eval_ids']),
        {'train_task_ids_seen': sorted(tr_seen), 'eval_task_ids_seen': sorted(ev_seen),
         'train_ids': cfg['train_ids'], 'eval_ids': cfg['eval_ids']})

    # 9 limits: hard-fail mid-gen / completion-cap cuts only; turn-cap loops are soft.
    trunc = [e for e in all_eps if e.get('limit_truncated')]
    turn_caps = [e for e in all_eps if e.get('turn_cap_hit')]
    lens = [e.get('completion_tokens_total') or 0 for e in all_eps]
    G['g9_no_truncation'] = gate(
        bool(all_eps) and not trunc,
        {'n': len(all_eps), 'n_truncated': len(trunc), 'n_turn_cap_hits': len(turn_caps),
         'max_completion_tokens': max(lens or [0]), 'cap_completion': cfg['max_completion'],
         'max_tool_rounds': max([e.get('n_tool_rounds') or 0 for e in all_eps] + [0]),
         'cap_turns': cfg['max_turns'],
         'turn_cap_warnings': [{k: e.get(k) for k in ('task_id', 'step', 'completion_tokens_total', 'n_tool_rounds',
                                                       'truncated_no_eos', 'pending_tool_call_at_end')} for e in turn_caps[:8]],
         'truncated': [{k: e.get(k) for k in ('task_id', 'step', 'completion_tokens_total', 'n_tool_rounds',
                                              'truncated_no_eos', 'pending_tool_call_at_end', 'hit_completion_cap')} for e in trunc[:8]]})

    # 10 speed: tok/s + batching + overhead reported. Wall-clock <<100 is aspirational only
    # (gen alone ~264s/update at G=8 on 1xH200).
    spu = (report.get('train') or {}).get('sec_per_update')
    pt = report.get('phase_timing') or {}
    phases = pt.get('phases') or {}
    tok_s = float(pt.get('vllm_generate_tokens_per_sec') or 0.0)
    firsts = [f for f in (pt.get('first_generate_per_step') or []) if f.get('training') is not False]
    if firsts:
        batch_ok = all(int(f.get('n_prompts_in_flight') or 0) >= int(cfg['group']) for f in firsts)
    else:
        batch_ok = int((pt.get('concurrency') or {}).get('max_prompts_in_flight') or 0) >= int(cfg['group'])
    overhead_reported = all(k in phases for k in ('vllm_sleep', 'vllm_wake', 'weight_sync'))
    G['g10_speed'] = gate(
        g10_throughput_ok(tok_s=tok_s, batch_ok=batch_ok, overhead_reported=overhead_reported),
        {'sec_per_update': spu, 'vllm_generate_tokens_per_sec': tok_s, 'tok_s_floor': 400.0,
         'batch_ok': batch_ok, 'group': cfg['group'], 'first_generate_per_step': firsts[:8],
         'overhead_reported': overhead_reported, 'sleep_mode': cfg['sleep'],
         'rollouts_per_generate': cfg['group'] * cfg['prompts_per_update'],
         'phase_timing': {'phases': {k: phases.get(k) for k in
            ('vllm_turn_generate','weight_sync','vllm_wake','vllm_sleep','policy_backward')}}},
        required=(mode == 'nolearn'))
    G['g10_wall_clock_aspirational'] = gate(
        spu is not None and spu < 100.0,
        {'sec_per_update': spu, 'target': '< 100', 'note': 'aspirational on 1xH200 G=8 image multi-turn'},
        required=False)

    recipe_sleep = bool((report.get('recipe') or {}).get('vllm_enable_sleep_mode'))
    sleep_calls = int((phases.get('vllm_sleep') or {}).get('calls') or 0)
    if cfg['sleep']:
        sleep_ok = recipe_sleep and sleep_calls >= 1
    else:
        sleep_ok = (not recipe_sleep) and sleep_calls == 0
    G['g10b_sleep_enabled'] = gate(
        sleep_ok,
        {'cfg_sleep': cfg['sleep'], 'recipe_vllm_enable_sleep_mode': recipe_sleep,
         'phase_sleep_calls': sleep_calls},
        required=True)

    # 11 learning
    deltas = report.get('lora_deltas') or {}
    grads = report.get('grad_norms') or []
    # 9B PHASE_TIMING: grads>0 but train_lora_deltas={} — reject empty/mismatch snapshots.
    deltas_ok = (
        float(deltas.get('n_matched') or 0) > 0
        and not deltas.get('snapshot_empty')
        and not deltas.get('name_mismatch')
        and float(deltas.get('lm_all') or 0) > 0
        and float(deltas.get('vision_all') or 0) > 0
    )
    grads_ok = (any(r.get('lm_grad_norm', 0) > 0 for r in grads)
                and any(r.get('vision_grad_norm', 0) > 0 for r in grads))
    G['g11_learning'] = gate(
        (grads_ok and deltas_ok) if learning else None,
        {'lora_deltas': deltas, 'grad_norms': grads,
         'trainable_snapshot_before': report.get('trainable_snapshot_before'),
         'reward_series': audit.reward_series('train'),
         'sealed_before': report.get('sealed_before'), 'sealed_after': report.get('sealed_after'),
         'note': 'grads alone insufficient; require lm_all+vision_all>0 and nonempty matched snapshot'},
        required=learning)
    return G


# ---------------------------------------------------------------------- run

@app.function(image=image, gpu='H200', timeout=6 * 60 * 60, memory=65536,
              volumes={'/out': vol}, secrets=[hf_secret])
def run(mode: str = 'baseline', steps: int = 0, group: int = 0, prompts_per_update: int = 0,
        sleep: bool = True, vllm_util: float = 0.0, sealed_generations: int = 2, tag: str = '') -> dict:
    import torch

    from jigsawbench.rl.grpo_audit import AuditedPuzzleEnv, FallbackWarningCatcher, GRPOAudit
    from jigsawbench.rl.phase_timing import PhaseClock, install_env_timers
    from jigsawbench.rl.trl_env import EVAL_TASK_IDS, TRAIN_TASK_IDS, assert_train_eval_disjoint
    from jigsawbench.rl.vision_probe import snapshot_trainable_weights, weight_delta_norms

    if mode not in MODE_PRESETS:
        raise ValueError(f'mode must be one of {sorted(MODE_PRESETS)}')
    _hf_token()
    p_steps, p_group, p_ppu, learning, ds_on, sealed = MODE_PRESETS[mode]
    t = TASKS_CFG['trl']
    cfg = {
        'mode': mode, 'learning': learning, 'dynamic_sampling': ds_on, 'sealed_eval': sealed,
        'steps': steps or p_steps,
        'group': group or p_group or t['num_generations'],
        'prompts_per_update': prompts_per_update or p_ppu or t['prompts_per_update'],
        'sleep': bool(sleep) and bool(t['vllm_enable_sleep_mode']),
        'vllm_util': vllm_util or t['vllm_gpu_memory_utilization'],
        'max_turns': TASKS_CFG['max_tool_calling_iterations'],
        'max_completion': t['max_completion_length'],
        'max_model_len': t['vllm_max_model_length'],
        'prefill': float(TASKS_CFG['curriculum_prefill_fraction']),
        'train_ids': list(TASKS_CFG['train_tasks']),
        'eval_ids': list(TASKS_CFG['eval_tasks']),
        'sealed_generations': sealed_generations,
    }
    # Runtime seal: config split, env split, and their intersection.
    assert set(cfg['train_ids']) <= set(TRAIN_TASK_IDS), (cfg['train_ids'], TRAIN_TASK_IDS)
    assert set(cfg['eval_ids']) == set(EVAL_TASK_IDS), (cfg['eval_ids'], EVAL_TASK_IDS)
    assert_train_eval_disjoint(cfg['train_ids'], cfg['eval_ids'])

    model_id = TASKS_CFG['model']
    stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
    out = Path('/out') / f'{mode}_{stamp}{("_" + tag) if tag else ""}'
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {'mode': mode, 'model': model_id, 'cfg': cfg, 'vllm_pin': VLLM_PIN,
                    'volume_dir': str(out), 'started': stamp, 'ok': False}
    _write(out / 'report.json', report)
    vol.commit()

    catcher = FallbackWarningCatcher().install()
    clock = PhaseClock()
    install_env_timers(clock)
    audit = GRPOAudit(out=out, max_turns=cfg['max_turns'], train_ids=cfg['train_ids'], eval_ids=cfg['eval_ids'], max_completion=cfg['max_completion'])
    sync = None
    try:
        report['stack'] = _stack_evidence()
        local = _download(model_id)
        trainer, processor, grad_cb, install_ds, install_timers = _build(
            cfg=cfg, local=local, out=out, report=report, audit_cls=AuditedPuzzleEnv)
        # Audit wraps TRL's own generate first so each record pairs with trainer.environments;
        # dynamic sampling then wraps the audited call (every attempted group is recorded).
        audit.install(trainer)
        if ds_on:
            install_ds(trainer, max_resamples=3)
        # Probe before timers so its sync_weights calls stay out of phase timing.
        probe = _build_probe(processor) if learning else None
        sync_before = _sync_probe(trainer, probe) if learning else None
        install_timers(trainer, clock)
        _write(out / 'report.json', report)
        vol.commit()

        if sealed:
            print('=== sealed eval BEFORE ===', flush=True)
            n0 = len(audit.episodes)
            report['sealed_before'] = {'metrics': trainer.evaluate(metric_key_prefix='sealed_before'),
                                       'per_task': audit.per_task(audit.episodes[n0:])}
            _write(out / 'report.json', report)
            vol.commit()

        torch.cuda.reset_peak_memory_stats()
        from jigsawbench.rl.vision_probe import snapshot_trainable_counts
        w0 = snapshot_trainable_weights(trainer.model)
        report['trainable_snapshot_before'] = snapshot_trainable_counts(trainer.model)
        if len(w0) == 0:
            raise RuntimeError(
                'snapshot_trainable_weights empty before train — LoRA deltas would be {} '
                '(9B PHASE_TIMING bug). trainable=' + str(report['trainable_snapshot_before'])
            )
        vram0 = _smi()
        t0 = time.time()
        train_out = trainer.train()
        wall = time.time() - t0
        report['lora_deltas'] = weight_delta_norms(w0, trainer.model)
        if float(report['lora_deltas'].get('n_matched') or 0) == 0:
            raise RuntimeError(
                'weight_delta_norms matched 0 params (would report empty buckets). '
                f'deltas={report["lora_deltas"]}'
            )
        report['grad_norms'] = grad_cb.rows
        report['phase_timing'] = clock.summary()
        log_hist = list(trainer.state.log_history or [])
        report['train'] = {
            'wall_sec': round(wall, 2),
            'sec_per_update': round(wall / max(1, cfg['steps']), 2),
            'metrics': dict(train_out.metrics or {}),
            'log_history': log_hist,
            'vram_gb_smi_before': round(vram0, 2),
            'vram_gb_smi_after': round(_smi(), 2),
            'peak_vram_gb_torch_allocated': round(torch.cuda.max_memory_allocated() / 2**30, 2),
            'peak_vram_gb_torch_reserved': round(torch.cuda.max_memory_reserved() / 2**30, 2),
            'trl_sampling_logp_difference': [r.get('sampling/sampling_logp_difference/mean')
                                             for r in log_hist if 'sampling/sampling_logp_difference/mean' in r],
        }
        report['reward_series'] = audit.reward_series('train')

        if learning:
            sync_after = _sync_probe(trainer, probe)
            sync = _sync_gate(sync_before, sync_after)
            sync['evidence']['probe'] = {'text': PROBE_TEXT, 'answer': PROBE_ANSWER,
                                         'image': probe['image_path'], 'n_scored_tokens': probe['n_scored']}
            m = trainer.accelerator.unwrap_model(trainer.model)
            adapter = out / 'adapter_trained'
            m.save_pretrained(str(adapter))
            report['adapter_dir'] = str(adapter)
            report['adapter_lora_sha256'] = sync_after['lora_sha256']

        if sealed:
            print('=== sealed eval AFTER ===', flush=True)
            n0 = len(audit.episodes)
            report['sealed_after'] = {'metrics': trainer.evaluate(metric_key_prefix='sealed_after'),
                                      'per_task': audit.per_task(audit.episodes[n0:])}

        report['kernel_fallback_warnings'] = list(catcher.messages)
        report['gates'] = _gates(mode=mode, cfg=cfg, report=report, audit=audit, sync=sync)
        report['ok'] = all(g['pass'] for g in report['gates'].values() if g['required'])
        report['failed_required_gates'] = sorted(
            k for k, g in report['gates'].items() if g['required'] and not g['pass'])
    except Exception as exc:
        import traceback
        report['error'] = f'{type(exc).__name__}: {exc}'
        report['traceback'] = traceback.format_exc()[-6000:]
        report['kernel_fallback_warnings'] = list(catcher.messages)
    report['artifacts_b64'] = dict(audit.artifacts)
    report['samples'] = audit.samples
    report['n_episodes'] = len(audit.episodes)
    report['finished'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    report = json.loads(json.dumps(report, default=str))
    _write(out / 'report.json', {k: v for k, v in report.items() if k != 'artifacts_b64'})
    import base64
    for name, b64 in report['artifacts_b64'].items():
        (out / f'{name.removesuffix("_png")}.png').write_bytes(base64.b64decode(b64))
    vol.commit()
    return report


@app.local_entrypoint()
def main(mode: str = 'baseline', steps: int = 0, group: int = 0, prompts: int = 0,
         no_sleep: bool = False, vllm_util: float = 0.0, sealed_generations: int = 2, tag: str = '',
         wait: bool = False):
    """Launch the H200 job.

    Default is spawn-and-exit so a dying local client cannot cancel the remote
    (nolearn ap-e9f5… was cancelled mid-step when the waiting client got SIGTERM,
    even under ``modal run --detach``). Pass ``--wait`` only for interactive debugging.
    Always launch with: ``setsid nohup modal run --detach scripts/e2_fast/grpo_fast.py ...``
    """
    import base64

    kwargs = dict(mode=mode, steps=steps, group=group, prompts_per_update=prompts, sleep=not no_sleep,
                  vllm_util=vllm_util, sealed_generations=sealed_generations, tag=tag)
    print(json.dumps({'launching': kwargs, 'wait': wait}), flush=True)
    if not wait:
        fc = run.spawn(**kwargs)
        ticket = {
            'spawned': True,
            'function_call_id': getattr(fc, 'object_id', None) or str(fc),
            'kwargs': kwargs,
            'note': 'Remote keeps running under modal run --detach; poll volume jigsaw-e2-fast for report.json',
        }
        OUT_LOCAL.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
        ticket_path = OUT_LOCAL / f'spawn_{mode}_{stamp}.json'
        ticket_path.write_text(json.dumps(ticket, indent=2) + '\n')
        print(json.dumps({**ticket, 'ticket': str(ticket_path)}, indent=2), flush=True)
        return

    report = run.remote(**kwargs)
    dest = OUT_LOCAL / Path(report['volume_dir']).name
    dest.mkdir(parents=True, exist_ok=True)
    for name, b64 in (report.pop('artifacts_b64', None) or {}).items():
        (dest / f'{name.removesuffix("_png")}.png').write_bytes(base64.b64decode(b64))
    (dest / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({
        'saved': str(dest), 'ok': report.get('ok'), 'error': report.get('error'),
        'failed_required_gates': report.get('failed_required_gates'),
        'gates': {k: v.get('pass') for k, v in (report.get('gates') or {}).items()},
        'sec_per_update': (report.get('train') or {}).get('sec_per_update'),
    }, indent=2))
    if not report.get('ok'):
        raise SystemExit(1)
