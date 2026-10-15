"""Compare selected Qwen visual and decoder tensors in two HF snapshots.

Reads local safetensors in bounded chunks. Does not download weights or load a
model. A weight change is not proof of useful learning or sampler synchronization.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct

import numpy as np


TARGETS = {
    "patch_stem": ["model.visual.patch_embed.proj.weight"],
    "vision_blocks": [
        "model.visual.blocks.0.attn.qkv.weight",
        "model.visual.blocks.26.attn.qkv.weight",
    ],
    "connector": [
        "model.visual.merger.linear_fc1.weight",
        "model.visual.merger.linear_fc2.weight",
    ],
    "decoder": [
        "model.language_model.layers.0.linear_attn.in_proj_qkv.weight",
        "model.language_model.layers.3.self_attn.q_proj.weight",
    ],
}
DTYPES = {"F32": np.dtype("<f4"), "F16": np.dtype("<f2"), "BF16": np.dtype("<u2")}


def _headers(root: Path):
    """Index tensor locations from standard JSON headers, never pickle."""
    result = {}
    files = sorted(root.glob("*.safetensors"))
    if not files:
        raise ValueError(f"No safetensors files in {root}")
    for path in files:
        # Hugging Face cache snapshots use symlinks to trusted local blob files.
        path = path.resolve(strict=True)
        if not path.is_file():
            raise ValueError("Snapshot tensor must resolve to a regular file")
        size = path.stat().st_size
        with path.open("rb") as handle:
            prefix = handle.read(8)
            if len(prefix) != 8:
                raise ValueError("Truncated safetensors prefix")
            length = struct.unpack("<Q", prefix)[0]
            if not 2 <= length <= min(100_000_000, size - 8):
                raise ValueError("Invalid safetensors header length")
            header = json.loads(handle.read(length))
        for name, meta in header.items():
            if name == "__metadata__":
                continue
            if name in result:
                raise ValueError(f"Duplicate tensor: {name}")
            start, end = meta["data_offsets"]
            if not (type(start) is int and type(end) is int and 0 <= start <= end <= size - 8 - length):
                raise ValueError(f"Invalid tensor offsets: {name}")
            result[name] = (path, 8 + length + start, end - start, meta)
    return result


def _values(raw: bytes, dtype: str):
    values = np.frombuffer(raw, dtype=DTYPES[dtype])
    if dtype == "BF16":
        values = (values.astype(np.uint32) << 16).view(np.float32)
    return values.astype(np.float64)


def _bf16_values(values):
    """Round FP32 to BF16, ties to even, then decode for comparison."""
    bits = np.asarray(values, dtype="<f4").view("<u4")
    rounded = bits + np.uint32(0x7fff) + ((bits >> 16) & np.uint32(1))
    values = (rounded & np.uint32(0xffff0000)).view("<f4").astype(np.float64)
    if not np.isfinite(values).all():
        raise ValueError("Non-finite weights after BF16 conversion")
    return values


def _compare_tensor(left, right, chunk_elements):
    lpath, loffset, lbytes, lmeta = left
    rpath, roffset, rbytes, rmeta = right
    if lmeta["shape"] != rmeta["shape"]:
        raise ValueError("Tensor shape changed between snapshots")
    for meta, size in ((lmeta, lbytes), (rmeta, rbytes)):
        dtype = meta["dtype"]
        if dtype not in DTYPES:
            raise ValueError(f"Unsupported weight dtype: {dtype}")
        if any(type(n) is not int or n < 0 for n in meta["shape"]):
            raise ValueError("Invalid tensor shape")
        expected = int(np.prod(meta["shape"], dtype=object)) * DTYPES[dtype].itemsize
        if size != expected:
            raise ValueError("Tensor byte count does not match shape")
    count = changed = 0
    bf16_changed = 0
    bf16_delta_squared = bf16_maximum = 0.0
    delta_squared = base_squared = maximum = 0.0
    remaining = lbytes // DTYPES[lmeta["dtype"]].itemsize
    with lpath.open("rb") as a, rpath.open("rb") as b:
        a.seek(loffset)
        b.seek(roffset)
        while remaining:
            take = min(chunk_elements, remaining)
            xraw = a.read(take * DTYPES[lmeta["dtype"]].itemsize)
            yraw = b.read(take * DTYPES[rmeta["dtype"]].itemsize)
            x, y = _values(xraw, lmeta["dtype"]), _values(yraw, rmeta["dtype"])
            if len(x) != take or len(y) != take:
                raise ValueError("Snapshot changed or was truncated during comparison")
            if not (np.isfinite(x).all() and np.isfinite(y).all()):
                raise ValueError("Non-finite model weights")
            delta = y - x
            changed += int(np.count_nonzero(delta))
            count += take
            delta_squared += float(np.dot(delta, delta))
            base_squared += float(np.dot(x, x))
            maximum = max(maximum, float(np.max(np.abs(delta))))
            bf16_delta = _bf16_values(y) - _bf16_values(x)
            bf16_changed += int(np.count_nonzero(bf16_delta))
            bf16_delta_squared += float(np.dot(bf16_delta, bf16_delta))
            bf16_maximum = max(bf16_maximum, float(np.max(np.abs(bf16_delta))))
            remaining -= take
    return {
        "elements": count, "changed_elements": changed,
        "changed_fraction": changed / count if count else 0.0,
        "max_absolute_change": maximum,
        "delta_l2": delta_squared ** 0.5,
        "relative_l2": (delta_squared / base_squared) ** 0.5 if base_squared else None,
        "before_dtype": lmeta["dtype"], "after_dtype": rmeta["dtype"],
        "bf16": {
            "changed_elements": bf16_changed,
            "changed_fraction": bf16_changed / count if count else 0.0,
            "delta_l2": bf16_delta_squared ** 0.5,
            "max_absolute_change": bf16_maximum,
        },
    }


def compare(before, after, *, targets=None, chunk_elements=1_000_000):
    if type(chunk_elements) is not int or chunk_elements < 1:
        raise ValueError("chunk_elements must be a positive integer")
    targets = TARGETS if targets is None else targets
    a, b = _headers(Path(before)), _headers(Path(after))
    groups = {}
    for group, names in targets.items():
        missing = [name for name in names if name not in a or name not in b]
        tensors = {name: _compare_tensor(a[name], b[name], chunk_elements)
                   for name in names if name not in missing}
        groups[group] = {
            "missing": missing, "tensors": tensors,
            "all_selected_tensors_changed": bool(names) and not missing
            and all(t["changed_elements"] > 0 for t in tensors.values()),
            "all_selected_tensors_changed_in_bf16": bool(names) and not missing
            and all(t["bf16"]["changed_elements"] > 0 for t in tensors.values()),
        }
    return {
        "scope": "Selected tensors only; not a complete parameter or gradient audit",
        "limitations": "Weight decay can change weights. BF16 comparison checks rounding only. Neither check proves image gradients, better visual reasoning, or sampler reload.",
        "groups": groups,
        "all_groups_changed": bool(groups) and all(g["all_selected_tensors_changed"] for g in groups.values()),
        "all_groups_changed_in_bf16": bool(groups) and all(g["all_selected_tensors_changed_in_bf16"] for g in groups.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-bf16-change", action="store_true",
                        help="Fail if a selected tensor has no change after BF16 rounding")
    args = parser.parse_args()
    result = compare(args.before, args.after)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"all_groups_changed": result["all_groups_changed"],
                      "all_groups_changed_in_bf16": result["all_groups_changed_in_bf16"],
                      "report": str(args.output)}))
    passed = result["all_groups_changed"] and (
        not args.require_bf16_change or result["all_groups_changed_in_bf16"])
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
