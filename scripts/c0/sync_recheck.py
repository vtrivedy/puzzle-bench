#!/usr/bin/env python3
"""Fresh-container sync recheck for an already-merged GRPO smoke checkpoint.

Loads /out/grpo_smoke/<model>/merged into vLLM on a clean H100 and compares
image-conditioned mean logprob vs the base HF weights. Writes sync_recheck.json
next to the merged dir and updates gate fields. Does NOT modify adapter_trained.
"""
from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

import modal

_HERE = Path(__file__).resolve()
REPO = Path('/opt/jigsaw-bench') if Path('/opt/jigsaw-bench/jigsawbench').is_dir() else _HERE.parents[2]

VLLM_PIN = {
    'wheel_x86_64': (
        'https://wheels.vllm.ai/c215f14835241ea86086630e010a2fbe3e3fe951/'
        'vllm-0.33.0rc1.dev466%2Bgc215f1483-cp38-abi3-manylinux_2_28_x86_64.whl'
    ),
}

app = modal.App('jigsaw-c0-sync-recheck')
vol = modal.Volume.from_name('jigsaw-c0-calibration', create_if_missing=True)

image = (
    modal.Image.from_registry('nvidia/cuda:12.8.1-devel-ubuntu22.04', add_python='3.12')
    .apt_install('git', 'curl', 'build-essential', 'ffmpeg', 'libgl1', 'libglib2.0-0')
    .pip_install(
        'uv', 'huggingface_hub', 'openai', 'pillow', 'numpy', 'httpx',
        'peft', 'accelerate', 'safetensors', 'torch',
        'transformers>=5.2.0',
    )
    .run_commands(f'pip install --no-cache-dir "{VLLM_PIN["wheel_x86_64"]}"')
    .env({
        'HF_HOME': '/root/.cache/huggingface',
        'TOKENIZERS_PARALLELISM': 'false',
        'VLLM_WORKER_MULTIPROC_METHOD': 'spawn',
        'PYTHONPATH': '/opt/jigsaw-bench',
        'JIGSAW_TASKS_ROOT': '/opt/jigsaw-bench/jigsawbench/tasks',
    })
    .add_local_dir(str(REPO / 'jigsawbench'), remote_path='/opt/jigsaw-bench/jigsawbench', copy=True)
    .add_local_file(str(REPO / 'pyproject.toml'), remote_path='/opt/jigsaw-bench/pyproject.toml', copy=True)
    .add_local_dir(str(REPO / 'scripts/c0'), remote_path='/opt/jigsaw-bench/scripts/c0', copy=True)
)

hf_secret = modal.Secret.from_name('hf-token')


def _write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + '\n')


@app.function(
    image=image,
    gpu='H100',
    timeout=90 * 60,
    memory=65536,
    volumes={'/out': vol},
    secrets=[hf_secret],
)
def recheck(model_id: str = 'Qwen/Qwen3.5-9B', max_model_len: int = 8192) -> dict:
    import torch
    from huggingface_hub import snapshot_download
    from openai import OpenAI
    from jigsawbench.rl.merge_sync import (
        evaluate_sync_gate, measured_gpu_utilization, verify_merge_link,
        multimodal_mean_logprob_vllm,
        vision_safetensors_l2_delta,
        write_sync_report,
    )
    from jigsawbench.rl.vision_probe import load_probe_images

    out = Path('/out/grpo_smoke') / model_id.replace('/', '_')
    merged = out / 'merged'
    if not merged.is_dir():
        raise FileNotFoundError(f'missing merged dir: {merged}')

    # Refuse synthetic nudge checkpoints
    report_path = out / 'report.json'
    if report_path.exists():
        prev = json.loads(report_path.read_text())
        nudge = prev.get('forced_vision_nudge') or {}
        if nudge.get('synthetic'):
            raise RuntimeError('refusing sync_recheck on SYNTHETIC nudged merged/')

    merge_link = verify_merge_link(out / 'adapter_trained', merged)
    local = snapshot_download(model_id)
    probes = load_probe_images()
    sync_img = next(p for p in probes if p['view'] == 'board')
    port = 8777

    def _serve(model_path: str, log_name: str, gpu_util: float = 0.55):
        log_path = out / log_name
        cmd = [
            'python', '-m', 'vllm.entrypoints.openai.api_server',
            '--model', model_path, '--port', str(port),
            '--max-model-len', str(max_model_len),
            '--gpu-memory-utilization', str(measured_gpu_utilization(target=gpu_util)),
            '--trust-remote-code',
            '--limit-mm-per-prompt', '{"image":4}',
        ]
        log_f = open(log_path, 'w')
        proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT)
        ready = False
        t0 = time.time()
        while time.time() - t0 < 600:
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(2)
        return proc, log_f, ready

    def _stop(proc, log_f):
        proc.terminate()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_f.close()
        torch.cuda.empty_cache()

    sync_report: dict = {
        'method': 'fresh-container sync_recheck: merged/ → vLLM vs base',
        'model_id': model_id,
        'merged_dir': str(merged),
        'fresh_container': True,
        **merge_link,
    }

    try:
        st_delta = vision_safetensors_l2_delta(local, merged)
    except Exception as exc:
        st_delta = {'error': f'{type(exc).__name__}: {exc}'}
    sync_report['merged_vision_safetensors_delta'] = st_delta
    safetensors_ok = bool(st_delta.get('n_visual_keys_changed', 0)) and 'error' not in st_delta

    # merged logprob
    proc, log_f, ready = _serve(str(merged), 'vllm_merged_recheck.log')
    sync_report['vllm_merged_ready'] = ready
    lp_merged = None
    if ready:
        client = OpenAI(base_url=f'http://127.0.0.1:{port}/v1', api_key='EMPTY')
        lp_merged = multimodal_mean_logprob_vllm(
            client, str(merged), Path(sync_img['abs_path']),
            'Describe the puzzle board briefly.',
        )
        sync_report['merged_image_mean_logprob'] = lp_merged
    else:
        sync_report['error'] = 'vLLM merged server failed to become ready'
    _stop(proc, log_f)

    # base logprob
    proc, log_f, ready_b = _serve(local, 'vllm_base_recheck.log')
    lp_base = None
    if ready_b:
        client = OpenAI(base_url=f'http://127.0.0.1:{port}/v1', api_key='EMPTY')
        lp_base = multimodal_mean_logprob_vllm(
            client, local, Path(sync_img['abs_path']),
            'Describe the puzzle board briefly.',
        )
        sync_report['base_image_mean_logprob'] = lp_base
    _stop(proc, log_f)

    if lp_merged is not None and lp_base is not None:
        sync_report['image_logprob_delta'] = lp_merged - lp_base
        sync_report['image_logprob_changed'] = abs(sync_report['image_logprob_delta']) > 1e-4

    # Fail-closed gate (same signature as grpo_smoke). Fresh container has no
    # HF fingerprint; safetensors_delta + image logprob prove the merge.
    gate = evaluate_sync_gate(
        vision_mode='lora',
        hf_vision_changed=safetensors_ok,  # proxy: files on disk changed
        safetensors_delta=st_delta if isinstance(st_delta, dict) else None,
        image_logprob_changed=sync_report.get('image_logprob_changed'),
        vllm_merged_ready=sync_report.get('vllm_merged_ready'),
        sync_error=sync_report.get('error'),
    )
    sync_report['gate'] = gate
    sync_report['ok'] = bool(gate.get('ok'))

    write_sync_report(out / 'sync_recheck.json', sync_report)
    # Also refresh sync_proof.json only if ok (do not clobber failed proof with another failure silently)
    if sync_report['ok']:
        write_sync_report(out / 'sync_proof.json', sync_report)
        if report_path.exists():
            prev = json.loads(report_path.read_text())
            prev.update(merge_link)
            prev['sync_proof'] = sync_report
            prev['sync_recheck'] = {'ok': True, 'fresh_container': True}
            # ok becomes true only if prior phase_b passed
            if (prev.get('phase_b_gate') or {}).get('passed'):
                prev['ok'] = True
            _write(report_path, prev)
    else:
        _write(out / 'sync_recheck.json', sync_report)

    vol.commit()
    print(json.dumps({'ok': sync_report['ok'], 'gate': gate, 'delta': sync_report.get('image_logprob_delta')}, indent=2), flush=True)
    if not sync_report['ok']:
        raise RuntimeError(f'sync recheck failed: {sync_report}')
    return sync_report


@app.local_entrypoint()
def main(model: str = 'Qwen/Qwen3.5-9B', max_model_len: int = 8192):
    print(f'sync_recheck model={model}', flush=True)
    report = recheck.remote(model_id=model, max_model_len=max_model_len)
    out = Path('/workspace/puzzler-state/runs/overnight-1102/launch18')
    out.mkdir(parents=True, exist_ok=True)
    (out / 'sync_recheck.json').write_text(json.dumps(report, indent=2) + '\n')
    print('local copy →', out / 'sync_recheck.json', 'ok=', report.get('ok'))
