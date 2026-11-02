#!/usr/bin/env python3
"""Install causal-conv1d + flash-linear-attention for Qwen3.5 GDN on Modal.

vLLM pins torch 2.14 (cuda 13.x); Dao-AILab has no matching wheel yet, so we
source-build causal-conv1d for H200 (sm_90) only and silence verbose ptxas
(Modal image builds die on ptxas log flood). Call AFTER the vLLM wheel install.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path


def patch_torch_cuda_gate() -> None:
    """No-op torch's CUDA/host-compiler version gate for the Modal image build.

    CUDA 13.0 devel + torch 2.14 still trips _check_cuda_version (nvcc/torch
    mismatch and a bogus clang++ 0.0.0 detection). We only need kernels for
    H200 sm_90; the gate is not load-bearing for that.

    Index-based rewrite (not regex): the real function body contains blank
    lines, so a "indented-lines only" regex stops mid-function.
    """
    import torch.utils.cpp_extension as ext

    path = Path(ext.__file__)
    text = path.read_text()
    marker = 'def _check_cuda_version('
    start = text.find(marker)
    if start < 0:
        raise SystemExit(f'_check_cuda_version not found in {path}')
    # Find the next top-level def after this one (column-0 "def ").
    # Walk line-by-line from start so nested indented defs are ignored.
    rest = text[start:]
    lines = rest.splitlines(True)
    end_rel = None
    for i, line in enumerate(lines):
        if i == 0:
            continue
        if line.startswith('def ') or line.startswith('class '):
            end_rel = sum(len(x) for x in lines[:i])
            break
    if end_rel is None:
        raise SystemExit(f'could not find end of _check_cuda_version in {path}')
    repl = (
        'def _check_cuda_version(*_args, **_kwargs):\n'
        '    return  # puzzler: skip nvcc/torch/clang gate for causal-conv1d\n\n'
    )
    text2 = text[:start] + repl + text[start + end_rel:]
    path.write_text(text2)
    print(f'patched {path} (_check_cuda_version -> return)')


def patch_causal_setup(setup_py: Path) -> None:
    text = setup_py.read_text()
    # Collapse multi-arch gencode list to Hopper sm_90 only.
    pat = re.compile(
        r'cc_flag\.append\("-gencode"\)\s*'
        r'cc_flag\.append\("arch=compute_75,code=sm_75"\).*?'
        r'cc_flag\.append\("arch=compute_121,code=sm_121"\)',
        re.S,
    )
    repl = (
        'cc_flag.append("-gencode")\n'
        '        cc_flag.append("arch=compute_90,code=sm_90")'
    )
    text2, n = pat.subn(repl, text, count=1)
    if n != 1:
        raise SystemExit(f'cc_flag multi-arch block not found in {setup_py}')
    text2 = text2.replace('"--ptxas-options=-v",\n', '')
    if '--ptxas-options=-v' in text2:
        text2 = text2.replace('"--ptxas-options=-v",', '')
    setup_py.write_text(text2)
    print(f'patched {setup_py} for sm_90 quiet build')


def install_causal_conv1d() -> None:
    url = (
        'https://github.com/Dao-AILab/causal-conv1d/archive/refs/tags/v1.7.0.tar.gz'
    )
    with tempfile.TemporaryDirectory() as td:
        tgz = Path(td) / 'cc1d.tgz'
        urllib.request.urlretrieve(url, tgz)
        with tarfile.open(tgz) as tf:
            tf.extractall(td)
        src = Path(td) / 'causal-conv1d-1.7.0'
        patch_causal_setup(src / 'setup.py')
        env = os.environ.copy()
        env['CAUSAL_CONV1D_FORCE_BUILD'] = 'TRUE'
        env['TORCH_CUDA_ARCH_LIST'] = '9.0'
        env['CXX'] = 'g++'
        env['CUDAHOSTCXX'] = 'g++'
        subprocess.check_call(
            [
                sys.executable,
                '-m',
                'pip',
                'install',
                '--no-cache-dir',
                '--no-build-isolation',
                '.',
            ],
            cwd=str(src),
            env=env,
        )
    subprocess.check_call(
        [
            sys.executable,
            '-c',
            'import causal_conv1d, causal_conv1d_cuda; '
            'print(causal_conv1d.__version__, "cuda_ext_ok")',
        ]
    )


def main() -> None:
    subprocess.check_call(
        [sys.executable, '-m', 'pip', 'install', '--no-cache-dir', 'ninja', 'packaging']
    )
    patch_torch_cuda_gate()
    install_causal_conv1d()
    subprocess.check_call(
        [
            sys.executable,
            '-m',
            'pip',
            'install',
            '--no-cache-dir',
            'flash-linear-attention==0.6.0',
        ]
    )
    print('GDN kernels installed')


if __name__ == '__main__':
    main()
