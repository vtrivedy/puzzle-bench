"""CPU-safe helpers for the HF↔vLLM sync probe (no torch/vLLM/modal imports).

ap-Lvr5 crash: score_from after <|image_pad|> still included <|vision_end|> (248054),
and SamplingParams(prompt_logprobs=0) omitted the actual token → KeyError.
"""
from __future__ import annotations

# Vision specials that HF expands around an image. Scoring must start AFTER the whole
# block (not merely after <|image_pad|>), else we KeyError on <|vision_end|>.
PROBE_VISION_SPECIALS = (
    '<|vision_start|>', '<|vision_end|>', '<|vision_pad|>',
    '<|image_pad|>', '<|video_pad|>',
)
# vLLM prompt_logprobs=N returns top-N; actual prompt token is only guaranteed when N>0.
PROBE_PROMPT_LOGPROBS = 5


def probe_score_from(ids: list[int], tokenizer) -> int:
    """First index after the multimodal vision block (vision_start/pads/vision_end)."""
    special: set[int] = set()
    unk = getattr(tokenizer, 'unk_token_id', None)
    all_special = set(getattr(tokenizer, 'all_special_tokens', []) or [])
    for tok in PROBE_VISION_SPECIALS:
        tid = tokenizer.convert_tokens_to_ids(tok)
        if tid is None:
            continue
        if unk is not None and tid == unk and tok not in all_special:
            if tokenizer.convert_ids_to_tokens(tid) != tok:
                continue
        special.add(int(tid))
    last = -1
    for i, tid in enumerate(ids):
        if tid in special:
            last = i
    return last + 1


def mean_prompt_token_logprob(plp, token_ids: list[int], score_from: int) -> float:
    """Mean logprob of token_ids[score_from:] from a vLLM prompt_logprobs vector.

    Catches the ap-Lvr5 failure modes:
    - length/offset mismatch after image-placeholder expansion
    - actual token missing from the top-k dict (prompt_logprobs too small / ==0)
    """
    if plp is None:
        raise RuntimeError('vLLM returned prompt_logprobs=None; set SamplingParams.prompt_logprobs')
    if len(plp) != len(token_ids):
        raise RuntimeError(
            f'prompt_logprobs length {len(plp)} != token_ids length {len(token_ids)}; '
            'pass RequestOutput.prompt_token_ids (post-expansion), not HF processor ids'
        )
    vals: list[float] = []
    for t in range(score_from, len(token_ids)):
        entry = plp[t]
        if entry is None:
            continue  # position 0 is often None
        tid = int(token_ids[t])
        hit = entry.get(tid) if hasattr(entry, 'get') else (entry[tid] if tid in entry else None)
        if hit is None:
            keys = list(entry.keys())[:12]
            raise KeyError(
                f'token id {tid} missing from prompt_logprobs[{t}] (top keys {keys}); '
                f'request prompt_logprobs>=1 so the actual token is always included '
                f'(tried score_from={score_from}, n_ids={len(token_ids)})'
            )
        vals.append(float(hit.logprob if hasattr(hit, 'logprob') else hit))
    if not vals:
        raise RuntimeError(f'no scored prompt tokens (score_from={score_from}, n_ids={len(token_ids)})')
    return float(sum(vals) / len(vals))
