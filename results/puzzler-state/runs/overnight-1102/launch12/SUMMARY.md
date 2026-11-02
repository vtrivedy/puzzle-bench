# Launch12 summary

- App: `ap-00lGXkruq9XSfjweeqHFxT`
- Pin: `949f95917`
- Recipe: Qwen3.5-2B, G=2, steps=4, prefill=0.5, adapter=/out/c0/e1_sft/adapter (e1f)
- Step1: loss=0, reward=0, frac_reward_zero_std=1, tools/call≈3.5 (same as launch10 step1)
- Step2: **FAILED** `RuntimeError: repeats must have the same size as input along dim, but got repeats.size(0) = 0 and input.size(0) = 1`
  in `transformers.vision_utils.get_vision_interpolation_indices_and_weights`
- Root cause: RoPE-safe per-sample slice for a `num_images=0` sample still passed **empty** `pixel_values` / `image_grid_thw` into Qwen3.5 vision. Empty tensors are poison; must omit kwargs entirely.
- Fix: `d1bc06e80` (`jigsawbench.rl.rope_safe` + unit tests) → launch13.
