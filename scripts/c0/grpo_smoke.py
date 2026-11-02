#!/usr/bin/env python3
"""GRPO smoke via TRL environment_factory — vision LoRA trainable + merge→vLLM sync proof.

NOT a training run. Default: Qwen3.5-2B, few steps, small G, 1–2 C0 tasks.
Pins exact vLLM nightly wheel. Default: vision ViT blocks+merger LoRA + LM LoRA.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

import modal

_HERE = Path(__file__).resolve()
REPO = Path('/opt/jigsaw-bench') if Path('/opt/jigsaw-bench/jigsawbench').is_dir() else _HERE.parents[2]
OUT_LOCAL = Path('/workspace/puzzler-state/runs/c0/grpo_smoke')

# Exact nightly pin (bare --extra-index-url can resolve to PyPI 0.32.0 on Modal).
VLLM_PIN = {
    'index_commit': 'c215f14835241ea86086630e010a2fbe3e3fe951',
    'version': '0.33.0rc1.dev466+gc215f1483',
    'wheel_x86_64': (
        'https://wheels.vllm.ai/c215f14835241ea86086630e010a2fbe3e3fe951/'
        'vllm-0.33.0rc1.dev466%2Bgc215f1483-cp38-abi3-manylinux_2_28_x86_64.whl'
    ),
}

app = modal.App('jigsaw-c0-grpo-smoke')
vol = modal.Volume.from_name('jigsaw-c0-calibration', create_if_missing=True)

image = (
    modal.Image.from_registry('nvidia/cuda:12.8.1-devel-ubuntu22.04', add_python='3.12')
    .apt_install('git', 'curl', 'build-essential', 'ffmpeg', 'libgl1', 'libglib2.0-0')
    .pip_install(
        'uv', 'huggingface_hub', 'openai', 'pillow', 'numpy', 'httpx',
        'peft', 'accelerate', 'safetensors', 'torch', 'datasets',
        'transformers>=5.2.0', 'trl>=0.27.0',
    )
    .run_commands(f'pip install --no-cache-dir "{VLLM_PIN["wheel_x86_64"]}"')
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


def _write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + '\n')


@app.function(
    image=image,
    gpu='H100',
    timeout=3 * 60 * 60,
    memory=65536,
    volumes={'/out': vol},
    secrets=[hf_secret],
)
def smoke(
    model_id: str = 'Qwen/Qwen3.5-2B',
    steps: int = 2,
    group: int = 2,
    max_turns: int = 8,
    max_completion: int = 2048,
    max_model_len: int = 16384,
    enable_thinking: bool = False,
    vision_mode: str = 'lora',  # lora | frozen | full_ft
    prefill_fraction: float = 0.0,
    smoke_task_ids: list | None = None,
    require_sync_proof: bool = True,
    adapter_dir: str | None = None,
) -> dict:
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoProcessor
    try:
        from transformers import AutoModelForImageTextToText as ModelCls
    except Exception:
        from transformers import AutoModelForCausalLM as ModelCls
    from peft import get_peft_model, PeftModel
    from trl import GRPOConfig, GRPOTrainer
    from transformers import TrainerCallback

    from jigsawbench.rl.lora_targets import (
        select_lora_targets, build_peft_lora_config, partition_param_groups,
        trainable_param_report, apply_vision_full_ft,
    )
    from jigsawbench.rl.trl_env import PuzzleToolTRLEnv, make_c0_dataset
    from jigsawbench.rl.vision_probe import (
        load_probe_images, snapshot_trainable_weights, weight_delta_norms,
        encode_probe_embeddings, save_embedding_dump, drift_report, load_embedding_dump,
    )
    from jigsawbench.rl.merge_sync import (
        merge_lora_to_dir, hf_vision_embedding_fingerprint, cosine,
        try_vllm_vision_embedding, multimodal_mean_logprob_vllm, write_sync_report,
    vision_safetensors_l2_delta,
    evaluate_sync_gate,
)

    # Map HF secret env names (Modal secret `hf-token` key varies)
    for key in ('HF_TOKEN', 'HUGGINGFACE_TOKEN', 'HUGGING_FACE_HUB_TOKEN',
                'HUGGINGFACE_HUB_TOKEN', 'huggingface', 'hf_token', 'token'):
        if os.environ.get(key):
            os.environ['HUGGING_FACE_HUB_TOKEN'] = os.environ[key]
            os.environ['HF_TOKEN'] = os.environ[key]
            break
    else:
        pin_keys = sorted(k for k in os.environ if 'HF' in k.upper() or 'HUGG' in k.upper() or 'TOKEN' in k.upper())
        print(f'HF token env candidates: {pin_keys}', flush=True)

    out = Path('/out/grpo_smoke') / model_id.replace('/', '_')
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {
        'model': model_id,
        'steps': steps,
        'group': group,
        'max_turns': max_turns,
        'max_completion': max_completion,
        'max_model_len': max_model_len,
        'enable_thinking': enable_thinking,
        'vision_mode': vision_mode,
        'vllm_pin': VLLM_PIN,
        'train_path': 'TRL GRPOTrainer environment_factory=PuzzleToolTRLEnv',
        'started': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'ok': False,
    }

    # Pin check
    try:
        import vllm as _vllm
        report['vllm_installed_version'] = getattr(_vllm, '__version__', None)
    except Exception as exc:
        report['error'] = f'vllm import failed: {exc}'
        _write(out / 'report.json', report)
        vol.commit()
        return report

    local = None
    last_exc = None
    for attempt in range(1, 6):
        try:
            local = snapshot_download(model_id, local_dir_use_symlinks=False)
            break
        except Exception as exc:
            last_exc = exc
            print(f'snapshot_download attempt {attempt}/5 failed: {type(exc).__name__}: {exc}', flush=True)
            time.sleep(5 * attempt)
    if local is None:
        report['error'] = f'snapshot_download failed: {type(last_exc).__name__}: {last_exc}'
        _write(out / 'report.json', report)
        vol.commit()
        return report
    processor = AutoProcessor.from_pretrained(local, trust_remote_code=True)

    # ---- Load base, discover LoRA targets (vision default ON) ----
    base = ModelCls.from_pretrained(
        local, torch_dtype=torch.bfloat16, device_map='cuda', trust_remote_code=True,
    )
    sel = select_lora_targets(
        base,
        vision_trainable=(vision_mode != 'frozen'),
        vision_mode=vision_mode if vision_mode != 'frozen' else 'frozen',
        include_lm=True,
    )
    report['lora_selection'] = {
        'vision_mode': sel['vision_mode'],
        'counts': sel['counts'],
        'examples': sel['examples'],
        'n_lora_targets': len(sel['lora_target_modules']),
    }
    _write(out / 'lora_targets.json', {
        'modules': sel['lora_target_modules'],
        'vision_full_ft': sel['vision_full_ft_modules'],
        **report['lora_selection'],
    })

    peft_cfg = build_peft_lora_config(sel['lora_target_modules'], r=8, lora_alpha=16)
    # Probe embeddings on base (before LoRA wrap — same visual weights)
    probes = load_probe_images()
    # Use first board crop as fixed sync image
    sync_img = next(p for p in probes if p['view'] == 'board')
    base_vis_fp = hf_vision_embedding_fingerprint(base, processor, sync_img['image'])
    base_probe_dump = encode_probe_embeddings(base, processor, probes)
    save_embedding_dump(base_probe_dump, out / 'probe_embeddings_base.json')

    model = get_peft_model(base, peft_cfg)
    if adapter_dir:
        # Warm-start from E1 SFT adapter (same LoRA target set).
        # FINDINGS_v5 M2/M3: fail closed on missing/unexpected keys + require
        # a sibling report.json with ok=true (or ADAPTER_SHA256 provenance).
        from peft import set_peft_model_state_dict
        import hashlib
        import safetensors.torch as st
        ap = Path(adapter_dir)
        if not ap.is_dir():
            raise FileNotFoundError(f'adapter_dir missing: {ap}')
        # Provenance: prefer report.json next to adapter or parent e1_sft/report.json
        prov = None
        for cand in (ap / 'report.json', ap.parent / 'report.json'):
            if cand.is_file():
                prov = json.loads(cand.read_text())
                break
        if prov is not None and prov.get('ok') is not True:
            raise RuntimeError(
                f'refusing adapter at {ap}: provenance report ok!=true '
                f'(error={prov.get("error")!r})'
            )
        weight_file = ap / 'adapter_model.safetensors'
        if not weight_file.is_file():
            weight_file = ap / 'adapter_model.bin'
        if not weight_file.is_file():
            raise FileNotFoundError(f'no adapter weights under {ap}')
        sha = hashlib.sha256(weight_file.read_bytes()).hexdigest()
        expected = None
        sha_file = ap / 'ADAPTER_SHA256'
        if sha_file.is_file():
            expected = sha_file.read_text().strip().split()[0]
            if expected != sha:
                raise RuntimeError(
                    f'adapter sha256 mismatch: file={sha} expected={expected}'
                )
        if weight_file.suffix == '.safetensors':
            state = st.load_file(str(weight_file))
        else:
            state = torch.load(str(weight_file), map_location='cpu')
        load_result = set_peft_model_state_dict(model, state)
        unexpected = list(getattr(load_result, 'unexpected_keys', None) or [])
        # peft may return a dict-like or None on older versions
        if isinstance(load_result, dict):
            unexpected = list(load_result.get('unexpected_keys') or unexpected)
        if unexpected:
            raise RuntimeError(
                f'adapter load unexpected_keys ({len(unexpected)}): '
                f'{unexpected[:8]}'
            )
        # Post-load vision/LM lora_B norms must be nonzero when E1 was multimodal.
        vis_b_nz = lm_b_nz = 0
        vis_b_n = lm_b_n = 0
        for name, param in model.named_parameters():
            if 'lora_B' not in name or not param.requires_grad:
                continue
            nrm = float(param.detach().float().norm().item())
            if 'visual' in name:
                vis_b_n += 1
                if nrm > 1e-8:
                    vis_b_nz += 1
            else:
                lm_b_n += 1
                if nrm > 1e-8:
                    lm_b_nz += 1
        report['adapter_dir'] = str(adapter_dir)
        report['adapter_loaded'] = True
        report['adapter_sha256'] = sha
        report['adapter_load'] = {
            'unexpected_keys': unexpected,
            'vision_lora_B': {'n': vis_b_n, 'nonzero': vis_b_nz},
            'lm_lora_B': {'n': lm_b_n, 'nonzero': lm_b_nz},
            'provenance_ok': None if prov is None else True,
        }
        if vision_mode == 'lora' and vis_b_n > 0 and vis_b_nz == 0:
            raise RuntimeError(
                'adapter load left vision lora_B at 0 under vision_mode=lora; '
                'refusing fail-open warm-start (FINDINGS_v5 M2)'
            )
        # M4: re-take vision baselines AFTER adapter load so GRPO deltas
        # are not credited with the E1 change.
        base_vis_fp = hf_vision_embedding_fingerprint(model, processor, sync_img['image'])
        base_probe_dump = encode_probe_embeddings(model, processor, probes)
        save_embedding_dump(base_probe_dump, out / 'probe_embeddings_post_adapter.json')
        report['baselines_retaken_after_adapter'] = True
    if vision_mode == 'full_ft':
        n_ft = apply_vision_full_ft(model, sel['vision_full_ft_modules'])
        report['vision_full_ft_params_enabled'] = n_ft
    report['trainable'] = trainable_param_report(model)
    model.print_trainable_parameters()

    # Param groups: lower LR for vision
    vision_lr, lm_lr = 5e-6, 1e-5
    groups = partition_param_groups(model, vision_lr=vision_lr, lm_lr=lm_lr)
    opt = torch.optim.AdamW(groups, weight_decay=0.0)
    report['lrs'] = {'vision_lr': vision_lr, 'lm_lr': lm_lr, 'n_groups': len(groups)}

    # Dataset: identical task within each GRPO group
    # Prefer disjoint train curriculum when prefill>0; else legacy C0 smoke pair.
    # Prefill curriculum: prefer easy match (6 pcs, Δ=+1/6) over assembly-n02
    # (16 pcs). Prior default kept n02 and starved positive-Δ (FINDINGS_v5 H2).
    task_ids = list(smoke_task_ids) if smoke_task_ids else (
        ['match-greenhouse-contour'] if float(prefill_fraction or 0) > 0 else
        ['match-greenhouse-contour', 'match-market-flat']
    )
    if float(prefill_fraction or 0) > 0:
        # Per-row prefill_fraction via make_c0_dataset (no process-wide env; avoids eval crash).
        report['curriculum_prefill_fraction'] = float(prefill_fraction)
        report['curriculum_reward'] = 'oriented_accuracy - prefill_baseline (delta)'
    report['smoke_task_ids'] = task_ids
    # num_generations=group; need batch size multiple of G. One unique prompt per step group.
    # Repeat each task so trainer can form groups of size G from same prompt.
    # Smoke uses one task so each GRPO group is homogeneous; report lists that task.
    smoke_tid = task_ids[:1]
    report['smoke_task_ids_effective'] = list(smoke_tid)
    ds = make_c0_dataset(
        smoke_tid,
        repeats=max(1, steps),
        prefill_fraction=float(prefill_fraction or 0) or None,
    )

    class VisionInstrumentCallback(TrainerCallback):
        def __init__(self):
            self.before = None
            self.deltas = []
            self.drifts = []

        def on_step_begin(self, args, state, control, **kwargs):
            m = kwargs.get('model')
            if m is not None:
                self.before = snapshot_trainable_weights(m)

        def on_step_end(self, args, state, control, **kwargs):
            m = kwargs.get('model')
            if m is None or self.before is None:
                return
            deltas = weight_delta_norms(self.before, m)
            self.deltas.append({'step': int(state.global_step), **deltas})
            try:
                dump = encode_probe_embeddings(m, processor, probes)
                save_embedding_dump(dump, out / f'probe_embeddings_step{state.global_step}.json')
                self.drifts.append({
                    'step': int(state.global_step),
                    **drift_report(base_probe_dump, dump),
                })
            except Exception as exc:
                self.drifts.append({'step': int(state.global_step), 'error': str(exc)})
            _write(out / 'vision_deltas.json', {'deltas': self.deltas, 'drifts': self.drifts})
            vol.commit()

    cb = VisionInstrumentCallback()

    args = GRPOConfig(
        output_dir=str(out / 'trainer'),
        max_steps=steps,
        per_device_train_batch_size=group,
        num_generations=group,
        max_completion_length=max_completion,
        max_tool_calling_iterations=max_turns,
        loss_type='dapo',
        mask_truncated_completions=True,
        bf16=True,
        learning_rate=lm_lr,
        logging_steps=1,
        report_to='none',
        use_vllm=True,
        vllm_mode='colocate',
        vllm_gpu_memory_utilization=0.35,
        vllm_max_model_length=max_model_len,
        # Do NOT enable vLLM LoRA — merge/full-weight sync covers vision.
        vllm_importance_sampling_correction=True,
        chat_template_kwargs={'enable_thinking': bool(enable_thinking)},
        gradient_checkpointing=True,
        remove_unused_columns=False,
        num_train_epochs=1,
    )

    t0 = time.time()
    vram_before = _smi()
    # Opus H1: TRL env_factory path scores via PuzzleToolTRLEnv.get_reward()
    # (delta = oriented_accuracy - prefill_baseline). Do NOT also pass
    # reward_funcs — that conflicts with the env reward path on TRL 1.17.
    # Provenance is asserted after train from log_history keys.
    report['reward_source'] = 'PuzzleToolTRLEnv.get_reward (oriented_accuracy - prefill_baseline)'
    trainer = GRPOTrainer(
        model=model,
        args=args,
        train_dataset=ds,
        processing_class=processor,
        peft_config=None,  # already wrapped
        environment_factory=PuzzleToolTRLEnv,
        optimizers=(opt, None),
        callbacks=[cb],
    )
    # Qwen3.5 multimodal RoPE crashes when a GRPO group has divergent
    # completion lengths (launch10: 3189 vs 2805). Force per-sample
    # FULL-WIDTH forwards (batch_size=1). Do NOT left-trim (launch11).
    # Omit empty vision tensors (launch12: repeats.size(0)=0).
    import types as _types
    import torch as _torch
    from jigsawbench.rl.rope_safe import (
        slice_vision_for_sample as _slice_vision,
        drop_vision_if_token_feature_mismatch as _drop_vision_mismatch,
    )
    _orig_logps = trainer._get_per_token_logps_and_entropies
    # Ensure image-pad id is armed (TRL sets this for VLMs; belt-and-suspenders).
    if getattr(trainer, '_image_pad_token_id', None) is None:
        tok = getattr(processor, 'tokenizer', processor)
        for cand in ('<|image_pad|>', '<|image|>'):
            try:
                tid = tok.convert_tokens_to_ids(cand)
            except Exception:
                continue
            unk = getattr(tok, 'unk_token_id', None)
            if tid is not None and tid != unk:
                trainer._image_pad_token_id = int(tid)
                break

    def _rope_safe_logps(
        self, model, input_ids, attention_mask, logits_to_keep,
        batch_size=None, compute_entropy=False, compute_aux_loss=False,
        pixel_values=None, image_grid_thw=None, num_images=None,
        pixel_attention_mask=None, spatial_shapes=None, num_tiles=None,
        image_sizes=None, token_type_ids=None, mm_token_type_ids=None,
        image_position_ids=None, sampling_mask=None,
    ):
        """Per-sample full-width logps; never pass empty vision tensors."""
        B = input_ids.size(0)
        merge_length = 4
        try:
            merge_length = int(getattr(self.processing_class.image_processor, 'merge_size', 2)) ** 2
        except Exception:
            merge_length = 4
        image_pad_id = getattr(self, '_image_pad_token_id', None)

        def _one(ids_i, mask_i, local):
            local = _drop_vision_mismatch(
                local, ids_i, image_pad_id=image_pad_id, merge_length=merge_length,
            )
            return _orig_logps(
                model, ids_i, mask_i, logits_to_keep,
                batch_size=1, compute_entropy=compute_entropy,
                compute_aux_loss=compute_aux_loss, **local,
            )

        if B <= 1:
            from jigsawbench.rl.rope_safe import as_int_list
            local = {}
            has_vision = (
                pixel_values is not None
                and pixel_values.numel() > 0
                and (image_grid_thw is None or image_grid_thw.shape[0] > 0)
            )
            if has_vision:
                local['pixel_values'] = pixel_values
                if image_grid_thw is not None:
                    local['image_grid_thw'] = image_grid_thw
                if num_images is not None:
                    local['num_images'] = as_int_list(num_images)
                if image_sizes is not None:
                    local['image_sizes'] = image_sizes
                if image_position_ids is not None:
                    local['image_position_ids'] = image_position_ids
            if pixel_attention_mask is not None:
                local['pixel_attention_mask'] = pixel_attention_mask
            if spatial_shapes is not None:
                local['spatial_shapes'] = spatial_shapes
            if num_tiles is not None:
                local['num_tiles'] = num_tiles
            if token_type_ids is not None:
                local['token_type_ids'] = token_type_ids
            if mm_token_type_ids is not None:
                local['mm_token_type_ids'] = mm_token_type_ids
            if sampling_mask is not None:
                local['sampling_mask'] = sampling_mask
            return _one(input_ids, attention_mask, local)

        all_logps, all_ents, all_aux = [], [], []
        for i in range(B):
            ids_i = input_ids[i:i + 1]
            mask_i = attention_mask[i:i + 1]
            local = _slice_vision(
                i, i + 1,
                pixel_values=pixel_values,
                image_grid_thw=image_grid_thw,
                num_images=num_images,
                pixel_attention_mask=pixel_attention_mask,
                spatial_shapes=spatial_shapes,
                num_tiles=num_tiles,
                image_sizes=image_sizes,
                token_type_ids=token_type_ids,
                mm_token_type_ids=mm_token_type_ids,
                image_position_ids=image_position_ids,
                sampling_mask=sampling_mask,
            )
            logps_i, ent_i, aux_i = _one(ids_i, mask_i, local)
            all_logps.append(logps_i)
            if compute_entropy:
                all_ents.append(ent_i)
            if compute_aux_loss and aux_i is not None:
                all_aux.append(aux_i)
        logps = _torch.cat(all_logps, dim=0)
        ents = _torch.cat(all_ents, dim=0) if compute_entropy else None
        aux = _torch.stack(all_aux).mean() if all_aux else None
        return logps, ents, aux

    trainer._get_per_token_logps_and_entropies = _types.MethodType(_rope_safe_logps, trainer)
    report['rope_safe_logps'] = True
    report['rope_safe_logps_version'] = 'launch13_omit_empty_vision'

    train_out = trainer.train()
    step_time = (time.time() - t0) / max(1, steps)
    vram_after = _smi()
    # Prefer trainer.state.log_history (has frac_reward_zero_std / IS / KL);
    # train_out.metrics alone often omits per-step RL diagnostics.
    log_hist = []
    try:
        log_hist = list(getattr(getattr(trainer, 'state', None), 'log_history', []) or [])
    except Exception:
        log_hist = []
    merged_metrics = dict(train_out.metrics) if train_out and train_out.metrics else {}
    for row in log_hist:
        if isinstance(row, dict):
            for k, v in row.items():
                if k not in merged_metrics and k != 'step':
                    merged_metrics[k] = v
    # Last-step wins for overlapping numeric keys we care about
    care = ('frac_reward_zero_std', 'reward', 'reward_std', 'kl', 'entropy',
            'clip_ratio', 'approx_kl', 'loss', 'grad_norm',
            'importance_sampling_ratio', 'is_ratio', 'mean_is_ratio')
    for row in reversed(log_hist):
        if not isinstance(row, dict):
            continue
        for k in care:
            for kk, vv in row.items():
                if k in kk.lower() or kk.lower() in k:
                    merged_metrics[kk] = vv
        break
    report['train'] = {
        'metrics': merged_metrics,
        'log_history_tail': log_hist[-8:] if log_hist else [],
        'wall_sec': round(time.time() - t0, 2),
        'sec_per_step': round(step_time, 2),
        'vram_gb_smi_before': round(vram_before, 3),
        'vram_gb_smi_after': round(vram_after, 3),
        'peak_vram_gb_smi': round(max(vram_before, vram_after, _smi()), 3),
    }
    report['vision_deltas'] = cb.deltas
    report['vision_drifts'] = cb.drifts

    # Persist trained LoRA for held-out eval / arm comparisons (real weights, not sync nudge).
    try:
        peft_save = trainer.model
        if hasattr(peft_save, 'module'):
            peft_save = peft_save.module
        adapter_out = out / 'adapter_trained'
        adapter_out.mkdir(parents=True, exist_ok=True)
        peft_save.save_pretrained(str(adapter_out))
        try:
            processor.save_pretrained(str(adapter_out))
        except Exception:
            pass
        import hashlib
        weights = adapter_out / 'adapter_model.safetensors'
        if not weights.exists():
            weights = adapter_out / 'adapter_model.bin'
        sha = None
        if weights.exists():
            h = hashlib.sha256()
            with weights.open('rb') as f:
                for chunk in iter(lambda: f.read(1 << 20), b''):
                    h.update(chunk)
            sha = h.hexdigest()
            (adapter_out / 'ADAPTER_SHA256').write_text(sha + '\n')
        report['adapter_trained_dir'] = str(adapter_out)
        report['adapter_trained_sha256'] = sha
        vol.commit()
        print(f'Saved trained adapter → {adapter_out} sha256={sha}', flush=True)
    except Exception as exc:
        report['adapter_trained_error'] = f'{type(exc).__name__}: {exc}'
        print(f'WARN: failed to save trained adapter: {exc}', flush=True)


    # ---- If GRPO saw zero reward variance, force a tiny vision LoRA step so
    # merge→vLLM sync can still be proven (smoke must fail closed on sync,
    # not on "base model scored 0 on hard C0"). ----
    vision_delta_max_train = 0.0
    for d in (cb.deltas or []):
        for k in ('vision_all', 'vision_blocks', 'vision_merger'):
            if k in d:
                vision_delta_max_train = max(vision_delta_max_train, float(d[k]))
    report['vision_delta_max_after_train'] = vision_delta_max_train
    report['frac_reward_zero_std'] = (report.get('train', {}).get('metrics') or {}).get('frac_reward_zero_std')
    # FINDINGS_v5 H2: Phase B gate is positive Δ, not merely nonzero std.
    _tm = (report.get('train', {}).get('metrics') or {})
    # TRL may log reward mean/std; also scan log_history for rewards/*/max
    pos_delta = False
    reward_max = None
    for e in (log_hist or []):
        if not isinstance(e, dict):
            continue
        for k, v in e.items():
            if not isinstance(v, (int, float)):
                continue
            kl = k.lower()
            if 'reward' in kl and ('max' in kl or kl.endswith('/max')):
                reward_max = v if reward_max is None else max(reward_max, float(v))
                if float(v) > 0:
                    pos_delta = True
            # TRL often logs only mean `reward`; a positive mean implies some
            # completion beat the prefill baseline (Δ>0) in that group.
            if kl == 'reward' or kl.endswith('/reward'):
                if float(v) > 0:
                    pos_delta = True
                    reward_max = v if reward_max is None else max(reward_max, float(v))
    report['reward_max_logged'] = reward_max
    report['positive_delta_seen'] = pos_delta
    report['phase_b_gate'] = {
        'rule': 'at least one step with reward max>0 or mean reward>0 (positive Δ over prefill)',
        'passed': bool(pos_delta),
    }
    if (
        require_sync_proof
        and vision_delta_max_train == 0.0
        and vision_mode != 'frozen'
    ):
        # SMOKE-ONLY synthetic proof. PEFT keeps lora_B at 0, so mean(p**2)
        # AdamW steps leave merged W+BA unchanged. Bypass the optimizer and
        # inject noise into vision lora_B (and a touch of lora_A) in-place.
        print('SMOKE: zero vision delta after train (likely zero-std rewards); '
              'injecting synthetic noise into vision lora_B for sync proof '
              '(NOT a real training update; merged/ is synthetic)', flush=True)
        peft_tmp = trainer.model
        if hasattr(peft_tmp, 'module'):
            peft_tmp = peft_tmp.module
        before_nudge = snapshot_trainable_weights(peft_tmp)
        n_B = n_A = 0
        with torch.no_grad():
            for n, p in peft_tmp.named_parameters():
                if not p.requires_grad or 'visual' not in n:
                    continue
                nl = n.lower()
                if 'lora_b' in nl:
                    p.add_(0.05 * torch.randn_like(p))
                    n_B += 1
                elif 'lora_a' in nl:
                    p.add_(0.01 * torch.randn_like(p))
                    n_A += 1
        nudge_deltas = weight_delta_norms(before_nudge, peft_tmp)
        report['forced_vision_nudge'] = {
            'method': 'inplace_lora_B_noise',
            'synthetic': True,
            'n_lora_B_touched': n_B,
            'n_lora_A_touched': n_A,
            'deltas': nudge_deltas,
            'warning': 'merged/ after this nudge is SYNTHETIC; do not use as a real ckpt',
        }
        if n_B == 0:
            report['forced_vision_nudge']['error'] = 'no vision lora_B params found'
        cb.deltas.append({'step': 'forced_nudge_synthetic', **nudge_deltas})
        _write(out / 'vision_deltas.json', {'deltas': cb.deltas, 'drifts': cb.drifts})
        vol.commit()

    # ---- Merge LoRA (vision+LM) and prove HF vision embedding moved ----
    merged_dir = out / 'merged'
    # trainer.model is the peft model
    peft_m = trainer.model
    if hasattr(peft_m, 'module'):
        peft_m = peft_m.module
    post_vis_fp = hf_vision_embedding_fingerprint(peft_m, processor, sync_img['image'])
    hf_cos = cosine(base_vis_fp, post_vis_fp)
    report['hf_vision_cosine_vs_base'] = hf_cos
    report['hf_vision_changed'] = hf_cos < 0.9999


    if not require_sync_proof:
        sync_report = {
            'method': 'skipped (require_sync_proof=False; relaunch6 already proved merge→vLLM)',
            'hf_vision_cosine_vs_base': hf_cos,
            'ok': True,
            'skipped': True,
        }
        metrics_early = report['train'].get('metrics') or {}
        sync_report['trl_sampling_logp_difference_mean'] = metrics_early.get(
            'sampling/sampling_logp_difference/mean'
        )
        sync_report['trl_is_ratio_mean'] = metrics_early.get('sampling/importance_sampling_ratio/mean')
        sync_report['frac_reward_zero_std'] = metrics_early.get('frac_reward_zero_std')
        report['sync_proof'] = sync_report
        report['merged_vision_safetensors_delta'] = {'skipped': True}
        write_sync_report(out / 'sync_proof.json', sync_report)
    else:
        merge_lora_to_dir(peft_m, merged_dir, processing_class=processor)
        report['merged_dir'] = str(merged_dir)
        # Fail-closed: merged safetensors must differ from base on visual.* keys
        try:
            st_delta = vision_safetensors_l2_delta(local, merged_dir)
        except Exception as exc:
            st_delta = {'error': f'{type(exc).__name__}: {exc}'}
        report['merged_vision_safetensors_delta'] = st_delta
        (out / 'merged_SYNTHETIC_IF_NUDGED.txt').write_text(
            'If report.forced_vision_nudge.synthetic is true, this merged/ dir is '
            'NOT a real training checkpoint.\n'
        )

        # Free trainer / peft before spinning a fresh vLLM on merged weights
        del trainer, model, base, peft_m, opt
        torch.cuda.empty_cache()

        # ---- vLLM full-weight load of MERGED ckpt; vision embed + logprob proofs ----
        sync_report: dict = {
            'method': 'merge_and_unload → vLLM full weights (not LoRA hot-load)',
            'hf_vision_cosine_vs_base': hf_cos,
        }
        try:
            from vllm import LLM, SamplingParams
            from openai import OpenAI
            import urllib.request

            # In-process LLM for vision embed access
            llm = LLM(
                model=str(merged_dir),
                trust_remote_code=True,
                max_model_len=min(8192, max_model_len),
                gpu_memory_utilization=0.45,
                limit_mm_per_prompt={'image': 4},
            )
            vllm_emb = try_vllm_vision_embedding(llm, sync_img['image'], processor)
            if vllm_emb is not None:
                sync_report['vllm_vision_embedding_ok'] = True
                sync_report['embed_dims'] = {
                    'hf_base': len(base_vis_fp),
                    'hf_post': len(post_vis_fp),
                    'vllm': len(vllm_emb),
                }
                sync_report['vllm_vs_hf_post_cosine'] = cosine(vllm_emb, post_vis_fp)
                sync_report['vllm_vs_base_cosine'] = cosine(vllm_emb, base_vis_fp)
                sync_report['vllm_vision_changed_vs_base'] = sync_report['vllm_vs_base_cosine'] < 0.9999
            else:
                sync_report['vllm_vision_embedding_ok'] = False
                sync_report['vllm_vision_embedding_note'] = (
                    'Could not reach .visual inside vLLM worker; falling back to image logprob delta'
                )
            del llm
            torch.cuda.empty_cache()

            # Also: base vs merged image-conditioned logprobs via OpenAI server on merged
            port = 8771
            log_path = out / 'vllm_merged.log'
            cmd = [
                'python', '-m', 'vllm.entrypoints.openai.api_server',
                '--model', str(merged_dir), '--port', str(port),
                '--max-model-len', str(min(8192, max_model_len)),
                '--gpu-memory-utilization', '0.5',
                '--trust-remote-code',
                '--limit-mm-per-prompt', '{"image":4}',
            ]
            log_f = open(log_path, 'w')
            proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT)
            ready = False
            t1 = time.time()
            while time.time() - t1 < 600:
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2) as r:
                        if r.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(2)
            sync_report['vllm_merged_ready'] = ready
            if ready:
                client = OpenAI(base_url=f'http://127.0.0.1:{port}/v1', api_key='EMPTY')
                lp_merged = multimodal_mean_logprob_vllm(
                    client, str(merged_dir), Path(sync_img['abs_path']),
                    'Describe the puzzle board briefly.',
                )
                sync_report['merged_image_mean_logprob'] = lp_merged
            proc.terminate()
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                proc.kill()
            log_f.close()
            torch.cuda.empty_cache()

            # Base weights server for comparison
            cmd_base = [
                'python', '-m', 'vllm.entrypoints.openai.api_server',
                '--model', local, '--port', str(port),
                '--max-model-len', str(min(8192, max_model_len)),
                '--gpu-memory-utilization', '0.5',
                '--trust-remote-code',
                '--limit-mm-per-prompt', '{"image":4}',
            ]
            log_f = open(out / 'vllm_base.log', 'w')
            proc = subprocess.Popen(cmd_base, stdout=log_f, stderr=subprocess.STDOUT)
            ready = False
            t1 = time.time()
            while time.time() - t1 < 600:
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2) as r:
                        if r.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(2)
            if ready:
                client = OpenAI(base_url=f'http://127.0.0.1:{port}/v1', api_key='EMPTY')
                lp_base = multimodal_mean_logprob_vllm(
                    client, local, Path(sync_img['abs_path']),
                    'Describe the puzzle board briefly.',
                )
                sync_report['base_image_mean_logprob'] = lp_base
                if sync_report.get('merged_image_mean_logprob') is not None and lp_base is not None:
                    sync_report['image_logprob_delta'] = (
                        sync_report['merged_image_mean_logprob'] - lp_base
                    )
                    sync_report['image_logprob_changed'] = abs(sync_report['image_logprob_delta']) > 1e-4
            proc.terminate()
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                proc.kill()
            log_f.close()
        except Exception as exc:
            sync_report['error'] = f'{type(exc).__name__}: {exc}'

        # Parity: TRL logs sampling/sampling_logp_difference when IS correction on
        metrics = report['train'].get('metrics') or {}
        sync_report['trl_sampling_logp_difference_mean'] = metrics.get(
            'sampling/sampling_logp_difference/mean'
        )
        sync_report['trl_is_ratio_mean'] = metrics.get('sampling/importance_sampling_ratio/mean')
        sync_report['frac_reward_zero_std'] = metrics.get('frac_reward_zero_std')

        # Same-dim only: cross-dim HF↔vLLM cosine is meaningless (1024 vs 2048)
        dims = sync_report.get('embed_dims') or {}
        same_dim = (
            dims.get('hf_post') is not None
            and dims.get('vllm') is not None
            and dims.get('hf_post') == dims.get('vllm')
        )
        if not same_dim:
            sync_report['vllm_vision_changed_vs_base'] = False
            sync_report['vllm_vs_hf_cross_dim_ignored'] = True

        vision_delta_max = 0.0
        for d in (cb.deltas or []):
            for k in ('vision_all', 'vision_blocks', 'vision_merger'):
                if k in d:
                    vision_delta_max = max(vision_delta_max, float(d[k]))
        report['vision_delta_max'] = vision_delta_max
        if not report.get('hf_vision_changed') and vision_delta_max > 0.0:
            report['hf_vision_changed'] = True
            report['hf_vision_changed_via'] = 'weight_delta'

        gate = evaluate_sync_gate(
            vision_mode=vision_mode,
            hf_vision_changed=bool(report.get('hf_vision_changed')),
            safetensors_delta=report.get('merged_vision_safetensors_delta'),
            image_logprob_changed=sync_report.get('image_logprob_changed'),
            vllm_merged_ready=sync_report.get('vllm_merged_ready'),
            sync_error=sync_report.get('error'),
            embed_dims_match=same_dim,
            vllm_vision_changed_same_dim=(
                same_dim and bool(sync_report.get('vllm_vision_changed_vs_base'))
            ),
        )
        sync_report['gate'] = gate
        sync_report['ok'] = bool(gate.get('ok'))
        report['sync_proof'] = sync_report
        write_sync_report(out / 'sync_proof.json', sync_report)

    metrics = report.get('train', {}).get('metrics') or {}
    train_loss = metrics.get('train_loss')
    loss_ok = train_loss is None or (
        isinstance(train_loss, (int, float)) and train_loss == train_loss  # not NaN
    )
    vision_trainable_ok = (
        vision_mode == 'frozen'
        or (report['trainable']['vision_blocks'] + report['trainable']['vision_merger'] > 0)
    )
    sync_ok = bool(sync_report.get('ok')) if vision_mode != 'frozen' else True
    if not require_sync_proof:
        # Curriculum / G=8 signal smokes may skip merge→vLLM proof (already GO on relaunch6).
        sync_ok = True
        report['sync_proof_required'] = False
    # When sync proof is required, HF vision must have moved (real train or synthetic nudge).
    # When skipped, do not waive on prefill — learning-signal smokes report metrics only.
    vision_moved_ok = (
        vision_mode == 'frozen'
        or (not require_sync_proof)
        or (report.get('hf_vision_changed') is True)
    )
    report['ok'] = bool(
        report['trainable']['total_trainable'] > 0
        and vision_trainable_ok
        and vision_moved_ok
        and sync_ok
        and loss_ok
        and steps >= 1
    )
    # Learning-signal diagnostics for curriculum.
    # Meaningful ONLY after do-nothing floor proves frac_reward_zero_std==1 under
    # shared prefill + delta reward (see tests.test_curriculum_split).
    fracs = []
    rewards = []
    for row in log_hist:
        if isinstance(row, dict):
            if 'frac_reward_zero_std' in row:
                fracs.append(row['frac_reward_zero_std'])
            if 'reward' in row:
                rewards.append(row['reward'])
    report['learning_signal'] = {
        'frac_reward_zero_std_steps': fracs,
        'reward_steps': rewards,
        'any_nonzero_reward': any(isinstance(r, (int, float)) and r != 0 for r in rewards),
        'any_nonzero_group_std': any(isinstance(f, (int, float)) and f < 1.0 for f in fracs),
        'note': (
            'any_nonzero_group_std is policy signal only if do-nothing floor has '
            'frac_reward_zero_std==1 under shared-prefill delta reward'
        ),
    }
    # Opus H1 provenance: env reward key must appear when environment_factory is used.
    env_reward_keys = [
        k for row in log_hist if isinstance(row, dict)
        for k in row
        if isinstance(k, str) and 'PuzzleToolTRLEnv' in k
    ]
    report['h1_reward_provenance'] = {
        'env_reward_keys_seen': sorted(set(env_reward_keys)),
        'ok': any('PuzzleToolTRLEnv' in k for k in env_reward_keys),
        'reward_source': report.get('reward_source'),
    }
    report['finished'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    _write(out / 'report.json', report)
    vol.commit()
    return report


@app.local_entrypoint()
def main(
    model: str = 'Qwen/Qwen3.5-2B',
    steps: int = 2,
    group: int = 2,
    thinking: bool = False,
    vision_mode: str = 'lora',
    prefill: float = 0.0,
    tasks: str = '',
    require_sync: bool = True,
    adapter_dir: str = '',
    max_turns: int = 8,
    max_completion: int = 2048,
    max_model_len: int = 16384,
):
    OUT_LOCAL.mkdir(parents=True, exist_ok=True)
    task_list = [t.strip() for t in tasks.split(',') if t.strip()] or None
    # launch14: clipped_ratio=0.75 under max_turns=8 / max_completion=2048 →
    # all Δ=0. Expose limits so Phase-B pilots can use room to finish edits.
    report = smoke.remote(
        model_id=model, steps=steps, group=group,
        max_turns=max_turns, max_completion=max_completion,
        max_model_len=max_model_len,
        enable_thinking=thinking, vision_mode=vision_mode,
        prefill_fraction=prefill, smoke_task_ids=task_list,
        require_sync_proof=require_sync,
        adapter_dir=(adapter_dir or None),
    )
    dest = OUT_LOCAL / (model.replace('/', '_') + '_report.json')
    dest.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({
        'ok': report.get('ok'),
        'trainable': report.get('trainable'),
        'lora_selection': report.get('lora_selection'),
        'hf_vision_cosine_vs_base': report.get('hf_vision_cosine_vs_base'),
        'sync_proof': {
            k: (report.get('sync_proof') or {}).get(k)
            for k in (
                'ok', 'vllm_vision_changed_vs_base', 'image_logprob_changed',
                'vllm_vs_base_cosine', 'trl_sampling_logp_difference_mean',
            )
        },
        'train': report.get('train'),
        'vllm_pin': report.get('vllm_pin'),
    }, indent=2))
    print('full →', dest)
