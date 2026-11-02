#!/usr/bin/env python3
"""Measure peak VRAM on Modal 1×H100 for vLLM @ max_model_len and TRL+LoRA forward.

Uses nvidia-smi from inside the container (torch.cuda.max_memory_allocated is 0
while vLLM runs as a subprocess). Writes JSON under /out/vram_probe/ and
downloads to /workspace/puzzler-state/runs/c0/vram_probe/.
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
OUT_LOCAL = Path('/workspace/puzzler-state/runs/c0/vram_probe')
VLLM_INDEX = 'https://wheels.vllm.ai/nightly'
VLLM_PIN = {
    'index_commit': 'c215f14835241ea86086630e010a2fbe3e3fe951',
    'version': '0.33.0rc1.dev466+gc215f1483',
    'wheel_x86_64': (
        'https://wheels.vllm.ai/c215f14835241ea86086630e010a2fbe3e3fe951/'
        'vllm-0.33.0rc1.dev466%2Bgc215f1483-cp38-abi3-manylinux_2_28_x86_64.whl'
    ),
}

app = modal.App('jigsaw-c0-vram-probe')
vol = modal.Volume.from_name('jigsaw-c0-calibration', create_if_missing=True)

image = (
    modal.Image.from_registry('nvidia/cuda:12.8.1-devel-ubuntu22.04', add_python='3.12')
    .apt_install('git', 'curl', 'build-essential', 'ffmpeg', 'libgl1', 'libglib2.0-0')
    .pip_install(
        'uv', 'huggingface_hub', 'openai', 'pillow', 'numpy', 'httpx',
        'peft', 'transformers>=5.2.0', 'accelerate', 'safetensors', 'torch',
        'trl',
    )
    .run_commands(f'pip install --no-cache-dir "{VLLM_PIN["wheel_x86_64"]}"')
    .env({
        'HF_HOME': '/root/.cache/huggingface',
        'TOKENIZERS_PARALLELISM': 'false',
        'VLLM_WORKER_MULTIPROC_METHOD': 'spawn',
        'PYTHONPATH': '/opt/jigsaw-bench',
    })
    .add_local_dir(str(REPO / 'jigsawbench'), remote_path='/opt/jigsaw-bench/jigsawbench', copy=True)
    .add_local_file(str(REPO / 'pyproject.toml'), remote_path='/opt/jigsaw-bench/pyproject.toml', copy=True)
    .add_local_dir(str(REPO / 'scripts/c0'), remote_path='/opt/jigsaw-bench/scripts/c0', copy=True)
    .run_commands('pip install mcp==2.3.0 uvicorn==0.54.0 httpx==0.28.1 pillow numpy')
)

hf_secret = modal.Secret.from_name('hf-token')


def _smi_used_gb() -> float:
    try:
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
            text=True, stderr=subprocess.DEVNULL,
        )
        vals = [float(x.strip()) for x in out.strip().splitlines() if x.strip()]
        return max(vals) / 1024.0 if vals else 0.0
    except Exception:
        return 0.0


def _smi_total_gb() -> float:
    try:
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
            text=True, stderr=subprocess.DEVNULL,
        )
        return float(out.strip().splitlines()[0]) / 1024.0
    except Exception:
        return 0.0


def _write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + '\n')


@app.function(
    image=image,
    gpu='H100',
    timeout=60 * 60,
    memory=65536,
    volumes={'/out': vol},
    secrets=[hf_secret],
)
def probe() -> dict:
    import torch
    from huggingface_hub import snapshot_download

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

    out = Path('/out/vram_probe')
    out.mkdir(parents=True, exist_ok=True)
    model_id = 'Qwen/Qwen3.5-9B'
    local = snapshot_download(model_id, local_dir_use_symlinks=False)
    total = _smi_total_gb()
    report = {
        'model': model_id,
        'vllm_pin': VLLM_PIN,
        'vision_trainable': True,
        'gpu_total_gb_smi': round(total, 3),
        'vllm': [],
        'train': [],
        'idle_gb_smi': round(_smi_used_gb(), 3),
    }

    # --- vLLM server peaks at several max_model_len candidates ---
    for max_len in (65536, 98304, 131072):
        port = 8765
        log_path = out / f'vllm_{max_len}.log'
        cmd = [
            'python', '-m', 'vllm.entrypoints.openai.api_server',
            '--model', local,
            '--port', str(port),
            '--max-model-len', str(max_len),
            '--gpu-memory-utilization', '0.85',
            '--trust-remote-code',
            '--limit-mm-per-prompt', '{"image":24}',
            '--reasoning-parser', 'qwen3',
            '--enable-auto-tool-choice',
            '--tool-call-parser', 'qwen3_coder',
        ]
        entry = {'max_model_len': max_len, 'cmd': cmd, 'ok': False}
        log_f = open(log_path, 'w')
        proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT)
        t0 = time.time()
        ready = False
        peak = 0.0
        try:
            import urllib.request
            while time.time() - t0 < 600:
                peak = max(peak, _smi_used_gb())
                if proc.poll() is not None:
                    entry['proc_exit'] = proc.returncode
                    entry['early_exit'] = True
                    # Capture last log lines for diagnosis
                    try:
                        log_f.flush()
                        tail = Path(log_path).read_text()[-2000:]
                        entry['log_tail'] = tail
                    except Exception:
                        pass
                    break
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2) as r:
                        if r.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(2)
            peak = max(peak, _smi_used_gb())
            entry['ready'] = ready
            entry['ready_sec'] = round(time.time() - t0, 2)
            entry['peak_vram_gb_smi_after_ready'] = round(peak, 3)
            if ready:
                # Short chat to force KV alloc; ignore content
                try:
                    from openai import OpenAI
                    client = OpenAI(base_url=f'http://127.0.0.1:{port}/v1', api_key='EMPTY')
                    client.chat.completions.create(
                        model=local,
                        messages=[{'role': 'user', 'content': 'Say hi in 3 words.'}],
                        max_tokens=16,
                        temperature=0.0,
                    )
                    peak = max(peak, _smi_used_gb())
                    entry['peak_vram_gb_smi_after_gen'] = round(peak, 3)
                    entry['ok'] = True
                except Exception as exc:
                    entry['gen_error'] = f'{type(exc).__name__}: {exc}'
                    entry['peak_vram_gb_smi_after_gen'] = round(peak, 3)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=90)
            except subprocess.TimeoutExpired:
                proc.kill()
            log_f.close()
            time.sleep(5)
            # free GPU
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        report['vllm'].append(entry)
        _write(out / 'report.json', report)
        vol.commit()

    # --- TRL/PEFT LoRA + grad checkpoint forward at seq lengths ---
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import LoraConfig, get_peft_model

    # Prefer VL class if available
    model_cls = AutoModelForCausalLM
    try:
        from transformers import AutoModelForImageTextToText
        model_cls = AutoModelForImageTextToText
    except Exception:
        pass
    try:
        from transformers import Qwen3_5ForConditionalGeneration  # type: ignore
        model_cls = Qwen3_5ForConditionalGeneration
    except Exception:
        pass

    tok = AutoTokenizer.from_pretrained(local, trust_remote_code=True)
    for seq_len in (8192, 16384, 32768, 49152):
        entry = {'seq_len': seq_len, 'ok': False}
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.reset_peak_memory_stats()
            before = _smi_used_gb()
            model = model_cls.from_pretrained(
                local, torch_dtype=torch.bfloat16, device_map='cuda', trust_remote_code=True,
            )
            from jigsawbench.rl.lora_targets import select_lora_targets, build_peft_lora_config, trainable_param_report
            sel = select_lora_targets(model, vision_trainable=True, vision_mode='lora')
            lora = build_peft_lora_config(sel['lora_target_modules'], r=16, lora_alpha=32)
            model = get_peft_model(model, lora)
            model.gradient_checkpointing_enable()
            model.train()
            # Vision TRAINABLE (default LoRA on ViT blocks+merger); frozen = E6 ablation only.
            entry['lora_counts'] = sel['counts']
            entry['trainable_report'] = trainable_param_report(model)
            ids = torch.randint(0, min(1000, getattr(tok, 'vocab_size', 1000)), (1, seq_len), device='cuda')
            after_load = _smi_used_gb()
            with torch.cuda.amp.autocast(dtype=torch.bfloat16):
                out_m = model(input_ids=ids, labels=ids)
                loss = out_m.loss
                loss.backward()
            peak_torch = torch.cuda.max_memory_allocated() / 1e9 if torch.cuda.is_available() else 0.0
            peak_smi = _smi_used_gb()
            entry.update({
                'ok': True,
                'before_gb_smi': round(before, 3),
                'after_load_gb_smi': round(after_load, 3),
                'peak_gb_smi': round(peak_smi, 3),
                'peak_gb_torch': round(peak_torch, 3),
                'loss': float(loss.detach().cpu()),
                'trainable_params': sum(p.numel() for p in model.parameters() if p.requires_grad),
            })
            del model, out_m, loss, ids
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception as exc:
            entry['error'] = f'{type(exc).__name__}: {exc}'
            entry['peak_gb_smi'] = round(_smi_used_gb(), 3)
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        report['train'].append(entry)
        _write(out / 'report.json', report)
        vol.commit()

    # Recommendation
    vllm_ok = [e['max_model_len'] for e in report['vllm'] if e.get('ok')]
    train_ok = [e['seq_len'] for e in report['train'] if e.get('ok')]
    report['recommendation'] = {
        'vllm_max_model_len': max(vllm_ok) if vllm_ok else None,
        'train_max_seq_len': max(train_ok) if train_ok else None,
        'note': (
            'Vision LoRA trainable (blocks+merger). '
            'If train max << vLLM max: use truncate-and-mask on long-tail episodes, '
            'or smaller GRPO group / separate vLLM GPU; do not silently trim images.'
        ),
        'vision_mode': 'lora',
        'alt_full_ft_note': (
            'Alt arm (not measured here): full-FT vision+merger + LoRA on LM — '
            'expect higher VRAM/step-time; compare when running grpo_smoke --vision-mode full_ft.'
        ),
    }
    _write(out / 'report.json', report)
    vol.commit()
    return report


@app.local_entrypoint()
def main():
    OUT_LOCAL.mkdir(parents=True, exist_ok=True)
    report = probe.remote()
    (OUT_LOCAL / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report.get('recommendation'), indent=2))
    print('full →', OUT_LOCAL / 'report.json')
