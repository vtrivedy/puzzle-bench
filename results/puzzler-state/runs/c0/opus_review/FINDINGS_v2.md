**Recommendation: NO-GO for starting the Phase B pilot tonight.** The smoke's `report.ok` can pass even when the merged vision weights are unchanged and vLLM never loaded them, so a pass doesn't show that vision training reaches rollouts.

I couldn't write `FINDINGS_v2.md` because write permission to `/workspace/puzzler-state/...` was denied, and the full document is ready to save. Permission was also denied for reading `BRIEF_v2.md`, running the unit tests and fetching the upstream TRL/transformers source. So this review is static only. Items marked **[verify]** depend on library behavior I couldn't check.

**Critical**
1. **The pass gate isn't fail-closed** (`scripts/c0/grpo_smoke.py:513-527, 539-557`). Any nonzero LoRA weight change sets `hf_vision_changed=True`, and `sync_report.ok` then includes `or vision_delta_max > 0.0`. The comment says the vLLM load "is still required below", but nothing checks it. Even if the vLLM block throws, `ok` is True.
2. **The forced vision nudge can't change the merged weights** (`:307-348`). The dummy loss is `mean(p**2)`, and PEFT starts `lora_B` at 0, so B gets zero gradient and stays 0. Only `lora_A` moves, so the merged weights are identical to base. On top of that, the default linear LR schedule has probably decayed to 0 by then **[verify]**. Either the nudge does nothing, or it moves `lora_A` and wrongly passes the gate through #1.
   - It is smoke-only today (not in `jigsawbench/rl/`). But it isn't behind a flag, and its `merged/` checkpoint isn't marked as synthetic.
3. **The HF vs vLLM fingerprint comparison is meaningless** (`jigsawbench/rl/merge_sync.py:51-64`, `grpo_smoke.py:394-396`).
   - The HF side is pre-merger and the vLLM side is post-merger, so the dims differ. Cosine on a shared prefix compares unrelated numbers.
   - `vllm_vs_base_cosine` also compares vLLM against HF. Kernel differences alone push it below 0.9999, so it always reports "changed".

**High**
4. The sync that real training uses isn't tested. Training relies on TRL's per-step weight push into the colocated vLLM; the smoke only checks a separate merged-checkpoint reload afterwards.
5. The IS-ratio, logp-difference and zero-std metrics are always `None`. `train_out.metrics` only holds aggregate numbers; per-step keys live in `trainer.state.log_history`.
6. `GRPOTrainer` is built without `reward_funcs`, and I couldn't confirm TRL ever calls `get_reward()` **[verify]**.
7. The TRL tools are a subset of the benchmark's MCP tools: no crop, cells, zoom, grid, comparison, sheet or undo. Checkpoint evals would measure a different interface than the benchmark.
8. The smoke config (G=2, `max_completion_length=2048`, `mask_truncated_completions=True`) will likely truncate most multi-turn image episodes, so most of the loss is masked. G=8 is never exercised.
9. The HF fingerprint uses the pre-merger output, so merger LoRA changes are invisible to it. It also doesn't set eval mode, so LoRA dropout makes it noisy.

**Medium**
- The `full_ft` arm enables 0 parameters: it matches pre-PEFT module names against post-PEFT parameter names. It fails closed, but the arm can't run.
- `try_vllm_vision_embedding` can't reach the model in vLLM V1's separate engine process and swallows the error.
- The image-logprob proof uses greedy tokens and a 1e-4 threshold with no null calibration, and LM-only changes also trigger it.
- The dual LR groups are split correctly, but 5e-6 / 1e-5 are full-fine-tune values on LoRA. They also decay to 0, and only group 0's (vision) LR is logged.
- `vram_probe` doesn't describe the colocate G=8 multimodal setup (text-only, batch 1, no optimizer), and it leaks the model after an OOM.
- trl, transformers, peft and torch aren't pinned.
- Both test modules import torch, which the locked VM venv doesn't have, so they should error under `unittest discover` (not run). The gate logic has no tests.

**Checks that came out OK**
- **LoRA target regexes:** correct for the documented Qwen3.5 names, including the GDN layers. On a real checkpoint, confirm whether there's a `deepstack_merger_list` (currently untrained) and assert the expected module counts.
- **`--limit-mm-per-prompt '{"image":N}'`:** the right JSON form. The colocate engine TRL builds during training doesn't get an explicit limit **[verify]**.
- **Dual LR group partitioning:** sound.
- **Exact-token design:** sound. TRL owns sampling and masks, and `agent_loop` is used for probes only. Whether the pinned TRL supports image blocks in tool responses is unverified.

**To flip to GO** (about half a day to a day, plus one H100 smoke):
- Rewrite the gate as a tested pure function that requires all of:
  - the merged safetensors show a vision diff in both the blocks and the merger;
  - vLLM-base vs vLLM-merged `prompt_logprobs` differ by more than a calibrated null;
  - HF and vLLM agree on the merged model.
  
  Any exception counts as a fail.
- Replace the nudge with a flagged perturbation of vision `lora_B`. Show that the gate catches it and rejects the unperturbed control.
- Add an in-training check that the colocated vLLM matches the HF policy, and capture `log_history`.
- Pass `reward_funcs` explicitly, and run the smoke at Phase B settings: G=8, a measured completion length, an explicit image limit.
- Either give the TRL tools parity with the MCP tools, or record a decision to train and evaluate on the reduced set.
- Pin the training stack.

If it has to start tonight, the defensible fallback is a frozen-vision LM-LoRA pilot. It takes the vision-sync problems off the critical path but still needs the metrics capture, reward wiring, config check and pins, and it should be labelled as the ablation arm, not the default.

Grant write access to `/workspace/puzzler-state/runs/c0/opus_review/` and I'll save the full `FINDINGS_v2.md`, with file:line evidence and a fix for each finding.
