# Opus findings — verification (executor)

| ID | Verdict | Action |
| --- | --- | --- |
| C1 | **Verified** | No GRPOTrainer in repo; wrote `scripts/c0/grpo_smoke.py` (minimal loop, not full TRL trainer yet). |
| C2 | **Verified + fixed** | `session.py:126-131` resumes board.json; `PuzzleToolEnv.open` now clears workspace before `create_session` (`env.py`). Local probe OK. Prior Modal mean 0.3438 contaminated — do not use for training go. |
| C3 | **Verified** | Split lengths: vLLM candidate 131072; TRL `max_completion_length=49152` (C0 peak ~36k). Softened gate. VRAM probe launched. |
| H1 | **Verified (open Q)** | PLAN says train OFF; config ON for eval chance. Left as Vivek decision; train sampling path separate in tasks.json. |
| H2 | **Verified + fixed** | `agent_loop` now keeps `reasoning_content` on assistant messages. |
| H3 | **Verified + fixed** | Internal history uses dict args; `_openai_messages` serializes for API wire. |
| H4 | **Verified (open Q)** | Card sampling off-policy vs trainer. Documented `trl.sampling_train` (T=1, no top-k/p/presence); smoke uses it. |
| H5 | **Verified + fixed** | `grade()` now `save_final_state()` checkpoint when no submit (align Harbor Episode). Probe: 1/6 oriented on 1-piece place. |
| H6 | **Verified + fixed** | `harbor_grade` dispatches grader3d; `rl_reward_from_grade` accepts face_accuracy/occupancy_iou. |
| H7 | **Verified (open Q)** | Fixed curriculum memorization risk — needs generator/held-out. |
| H8 | **Accepted** | LoRA smoke used CausalLM; smoke script prefers VL class. Regex targets still TODO. |
| H9 | **Accepted** | Sync still deferred; smoke checks probe logprob delta after step. |
| H10 | **Accepted** | Thin loop ≠ TRL tool loop; smoke logs same episode stats. |
| M1–M7, L1–L4 | **Accepted** | Logged in GO_NO_GO / open questions; not all fixed this cycle. |

Rejected: none of the CRITICAL/HIGH claims were false.
