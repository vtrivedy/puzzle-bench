# Hostile review: harness-shapes-behavior DESIGN

## 1. Verdict — major revise

Keep the research question, but reject the current design as a test of whether restricting code teaches better spatial skill. The proposed comparison can establish dependence on computational affordances; it cannot, by itself, distinguish learned spatial competence from interface familiarity, external memory, or access to search. The draft recognizes the NativeAgent/Codex confound and partly fixes it in Phase 1, but its arm definitions remain inconsistent and its existing configs are not matched comparisons. C−pix is not an adequate pixel-processing ablation as written, while the 3D predictions underestimate how much symbolic geometry can be recovered through legal image tools. The falsification rules confuse failure to detect an effect, evidence of equivalence, and failure to obtain a learning signal. The closed-model pilot is useful for engineering and mechanism discovery, but neither its sample nor its score-gap gate can decide whether open-model RL is scientifically worthwhile. Replace the primary contrast with a shared-runtime affordance experiment, then test learning through preregistered transfer effects on fresh, family-held-out tasks.

**Scope:** Read-only review of the required research `DESIGN.md`, `LIT.md`, reviewer brief, audit, worktree at `f2db63d53af955d46c3a9e67983b3130bce7ee42`, and local `pr-34` ref at `08e46efe9dea6f75c592b9385e6cf1e59ac393b7`. The initially mentioned `/workspace/puzzler-state/harness-shapes-behavior/DESIGN.md` does not exist; I reviewed `/workspace/puzzler-state/research/harness-shapes-behavior/DESIGN.md`. No files were written and no evaluations or training were run. Literature disagreements below address the supplied notes’ summaries, not independently verified paper results.

## 2. Fatal or severe flaws, ranked

### 1. The proposed evidence does not identify “better spatial skill”

**Evidence:** DESIGN §§0–2, §6.5, §9; particularly lines 13, 19, 37, and 262.

The draft treats code-trained → tool-only collapse as a primary success metric for “taught the wrong skill.” That inference is invalid. Removing a tool that a policy learned to use creates a distribution shift and removes computation. A competent policy can fail because it continues calling a missing tool, cannot express its existing plan through the new schema, or loses its external state. None establishes inferior spatial representations.

The opposite direction is structurally easier: C includes T’s actions. T→C preservation can simply mean that the model ignores the extra tool. This asymmetric action-space relationship makes asymmetric transfer unsurprising even without different internal skills.

Likewise, authorized template matching is not inherently reward hacking. If the declared task is to reconstruct an image, matching image content is a legitimate algorithm. It becomes a construct shortcut only relative to an explicitly stated aim such as *unaided visual correspondence*.

**Required revision:** Separate three claims:

- **Affordance dependence:** performance depends on access to computation.
- **Policy specialization:** training changes tool selection and strategy.
- **Transferable competence:** training changes performance under a common evaluation interface on unseen problems.

Only the third supports the headline learning claim. Define the intended competence before labeling a successful algorithm the “wrong skill.”

### 2. T and C are not consistently defined against the implementation

**Evidence:** DESIGN §3.1, §3.2, §8, §9; `jigsawbench/harness/loop.py:97`, `:155`; `installed.py:106`; the three configs below.

The existing configs differ materially:

| Config | Runtime | Model | Reasoning | CLI version |
|---|---|---|---|---|
| `mcp-openai.json` | NativeAgent | gpt-6-luna | medium | N/A |
| `mcp-codex.json` | Codex, MCP-only | gpt-6-astra | high | 0.163.0 |
| `code-codex.json` | Codex, code enabled | gpt-6-luna | high | 0.160.1 |

These files establish available tracks, not a controlled contrast.

NativeAgent also ends the episode when a model response contains no tool calls. Its provider layer manages image expiration and provider-specific compaction. Those are consequential behavioral interventions, independent of code access.

The draft deserves credit: §8 and Phase 1 explicitly propose matched Codex arms and keep NativeAgent separate. Thus the NativeAgent/Codex confound is **fatal if those tracks are pooled, but repairable and partly acknowledged**, not an unavoidable flaw.

PR #34 addresses another distinction. At the pinned main commit, MCP-only disables execution features while some tools remain advertised and fail closed; SETUP explicitly documents this. The local PR changes model-catalog entries to remove those tools. “Unavailable,” “advertised but rejected,” and “absent from the catalog” are different treatments.

**Required revision:** Define `T_native`, `T_codex`, and the eventual shared-loop T separately. Pin the actual advertised tool catalog, runtime, model, prompt, image retention, stopping policy, and reasoning settings. Use the shared loop for the primary comparison from the beginning; retain production Codex runs as external-validity checks.

### 3. C−pix confounds perception with computation; T+S is unspecified

**Evidence:** DESIGN §3.3, lines 89–95.

“`view` returns metadata only” appears to remove images from the model as well as from Python. That compares code plus severely reduced observations against code plus vision. It does not isolate automated pixel processing.

If the intended behavior is to preserve model-visible images while denying code-readable bytes, say so and implement separate channels. Arbitrary shell access cannot provide that boundary merely by stripping one tool result: images may remain available through logs, caches, files, or direct MCP requests.

Even a correctly isolated interpreter can operate on geometry the model manually transcribes. That is useful and should be allowed; the estimand is **direct programmatic image access**, not “absence of visual computation.”

T+S likewise needs a contract. Does it provide persistent storage, retrieval after compaction, structured hypothesis tracking, or merely another place to write text? Those are different interventions. A dummy scratchpad tool is not a memory control.

**Required revision:** Define a model-visible image channel and a separately sandboxed interpreter. Give all primary arms the same explicit memory facility. Delete C−board, whose current definition contradicts itself.

### 4. Token matching neither equalizes compute nor rules out a token explanation

**Evidence:** DESIGN §3.4, §6.1; `loop.py:109`; `session.py:228`; `session3d.py:58`.

There are four problems:

- **Equal caps are not equal consumption.** Early termination can make actual usage very different.
- **Summed input/output tokens are not a sufficient compute measure.** Repeated context, image tokens, caching, hidden reasoning, and compaction affect both accounting and effective information.
- **Interpreter work is unmetered by model tokens.** A short Python program can perform extensive search.
- **Edit-call counts do not equal placement counts.** The 2D implementation accepts a batch up to the piece count; 3D accepts batches of up to 64 placements. One call can represent an entire solution or one speculative move.

The existing NativeAgent loop records usage but does not implement the proposed cumulative episode token cap. That cap is new engineering, not a property already supplied by the configs.

**Required revision:** State whether the experiment estimates performance under equal model budgets or equal total resources. Use budget curves, identical accounting, bounded interpreter CPU/memory/output, and separate counts for model calls, observations, elementary edits, rejected actions, and simulation work. Do not post-select episodes to match realized token usage: usage is affected by the treatment.

“Tokens, mostly” should remain a competing explanation to investigate, not something one shared cap automatically excludes.

### 5. H1’s falsification and funding gates are logically wrong

**Evidence:** DESIGN §1, lines 23–26; §9, lines 256 and 262.

A nonsignificant difference is not a “statistical tie.” Equivalence requires a predefined meaningful margin and enough precision to exclude larger differences.

Equal untrained evaluation scores also do not falsify training effects. Two interfaces may permit equal initial success through different strategies and subsequently induce different learning. Conversely, a large frontier-model score gap does not establish that a smaller trainable model can exploit either interface.

Zero reward makes the particular training protocol uninformative about representation learning. It is nevertheless a negative feasibility result for that protocol. Repeatedly escalating model size or changing curriculum until the desired result appears is not a clean falsification scheme.

Finally, “code practice induced better vision” is not the only explanation if C improves no-tool probes. Code-assisted practice might teach decomposition, coordinate transformations, or better observation selection.

**Required revision:** Preregister a primary transfer endpoint, minimum effect, equivalence margin, seed plan, and bounded feasibility escalation. Treat positive, equivalent, opposite-direction, and inconclusive outcomes distinctly. Remove the rule that no initial score gap means no RL.

### 6. The cluster predictions mischaracterize the information channels

**Evidence:** DESIGN §4; `session3d.py:35`, `:304`, `:513`; `render3d.py:56`; `benchmark/build.py:342`; `tasks/map-aerial-boston-16/instruction.md`.

**Assembly, matching, and map should not be grouped under one trivialization claim.** Assembly has direct image correspondence. Matching uses transformed references; `drawing()` changes texture and color while preserving layout, so structural matching is plausible but raw MSE is not an established solution. Map asks aerial-to-map correspondence with inset crops, membership selection, and orientation. Its instructions explicitly emphasize layout rather than color or texture. Code may help substantially, but the draft has not demonstrated trivialization.

**3D images are often machine-readable geometry.** The tool exposes exact labelled lattice slices and binary orthographic projections. `slice_image()` draws occupied cells on a coordinate grid. A program can potentially recover occupancy from legal images and then solve a symbolic constraint problem. Consequently, “pixel processing” and “geometric search” are often successive stages of the same solution, not competing explanations.

**Blind restrictions apply to the reference only.** `session3d.py:513` blocks reference cuts, slices, and projections. Piece inspection retains those operations, and the reference still permits camera orbits. Code can potentially reconstruct pieces, accumulate exterior evidence, and search globally. Lack of a reference cutaway does not justify predicting a near-zero C−T gap.

**Status is an active constraint sensor.** It returns collision pairs, workspace violations, dimensions, counts, and poses. Repeated placements plus status can support search without internal geometric simulation. Therefore tool-only success does not establish that the model internally performed the spatial work.

**Restore is a meaningful exception.** Status deliberately suppresses specimen contacts, while images show overlaps in red. Pooling Restore with ordinary collision-assisted packing conceals an important observation difference.

**Twins require spatially arranged surface evidence.** Global color histograms need not distinguish arrangements with the same color distribution. A paint-matching claim must specify face location and orientation.

**Required revision:** Organize predictions around direct correspondence, geometric observability, feedback availability, and search complexity. Test legal image-to-geometry extraction before deciding which clusters are “low pixel.”

### 7. The RL experiment is not specified enough to interpret a failure—or a success

**Evidence:** DESIGN §§6.1–6.4 and Phase 2; `tasks/assembly-t06/solution/solve.sh`.

A 7B/8B starting model is not demonstrably too weak, but the design provides no feasibility evidence on the intended tool trajectories. Hardware convenience is not evidence of nonzero success probability.

With binary rewards, GRPO needs reward variation within rollout groups. If every sampled trajectory fails, the outcome reward provides no preference between those failures. A single nonzero reward somewhere is therefore an inadequate feasibility gate.

The cold-start proposal is particularly weak. The shipped assembly oracle reads `/solution/answer.json`, emits placements, and submits. That proves the tool/grader route works; it does not produce a grounded demonstration of inspection or planning. Training on such traces can teach answer emission without teaching how observations determine the answer.

“Matched total tokens **or** matched gradient steps × batch” also leaves the resource comparison undefined. Sequence lengths and successful-example frequencies may differ substantially.

**Required revision:**

- Test the chosen trainable model on small, audited tasks before the main RL comparison.
- Measure valid-action rate, solve probability, rollout-group reward diversity, and effective training examples.
- Specify a common cold-start dataset and checkpoint before branching into T/C training.
- Generate demonstrations through public observations; distinguish procedural instruction traces from privileged answer trajectories.
- Fix curriculum, trainable modules, optimizer exposure, checkpoint selection, and fallback rules.
- Keep dense-reward experiments separate unless their objective is specified and audited.

Sparse GRPO is not doomed in principle. It is unjustified at the proposed starting difficulty.

### 8. The transfer matrix is formally complete but mechanistically incomplete

**Evidence:** DESIGN §6.1 and §6.5.

The displayed train `{T,C}` × eval `{T,C}` matrix already contains all four cells. There is no missing corner.

What is missing is an explicit matrix containing the **base and SFT-only checkpoints under every evaluation interface**, plus corrected C−pix evaluation. Without the latter, loss of direct image processing cannot be separated from loss of all computation.

“Code-disabled transfer” is also not a third independent endpoint if it simply means eval T.

A common-interface evaluation should additionally test whether a small amount of balanced interface familiarization restores C→T performance. Recovery would weaken the interpretation that the model lacked spatial knowledge, although it would still show deployment dependence.

### 9. The probes and trace metrics overstate what they can reveal

**Evidence:** DESIGN §§5.2–5.3 and §6.5.

External spatial suites are useful secondary transfer measures, but a null result may reflect domain gap, floor effects, answer-format unfamiliarity, or insufficient sensitivity. Improvement may reflect general instruction adaptation rather than specifically spatial learning.

Single-view probes cannot faithfully test properties that require hidden geometry or multiple views. “Is this placement colliding?” can be unanswerable from a particular image. Such labels need observability checks.

The vision-tower probe also needs the training configuration. If training freezes the tower, probing that tower on identical inputs cannot reveal changes confined to the language model or projector. Even when representations change, linear decodability does not establish causal use.

Several behavioral metrics are mislabeled:

- A long edit sequence before another view may be guessing or execution of a known solution, not planning depth.
- Tool-call entropy is not a competence measure.
- Viewing a region again does not establish hypothesis testing.
- Final poses differing from code output can reflect a legitimate correction, not “code theater.”
- Importing a matching library does not establish that its output influenced the action.

The scrambled-reference test is especially weak. It changes task information and can destroy solvability. Continued success could come from reconstructing piece adjacencies or exploiting remaining constraints, rather than leaking answers.

**Required revision:** Make observability-checked PuzzleBench transfer probes primary. Use external suites secondarily. Treat traces as descriptive unless supported by controlled interventions on tool outputs or information access. Use task-preserving appearance transformations instead of an indiscriminate reference scramble.

### 10. Phase 1 has neither a defensible decision sample nor a clean held-out boundary

**Evidence:** DESIGN §§6.3, 6.6, 9; audit §4; `jigsawbench/viz/report.py:74`.

Two or three tasks per cluster with three repeats can expose implementation failures and large effects. It cannot support a precise claim about a broad task family. Rollout repeats estimate stochastic variability on those tasks; they do not create new independent objects or images. Several clusters do not even contain three existing tasks.

The draft postpones primary-metric preregistration until Phase 3, after selecting tasks and proceeding based on an H1-compatible Phase 2 result. That creates substantial selection flexibility.

The current 36 tasks also become development data once Phase 0 and Phase 1 use them to choose mechanisms, curricula, and phase gates. “Never in RL prompts” is necessary but insufficient for a clean final test. Different fractures or seeds of the same object can still share geometry and appearance.

Finally, the existing reporting pipeline retains runs using outcome-dependent infrastructure eligibility and replaces earlier eligible runs. The draft cites the audit but never explicitly excludes this recorder from the science protocol.

**Required revision:** Use fresh source-family-held-out test instances; group plain/twin/blind versions of the same object together. Preregister before development results determine the main comparison. Publish every attempt and use outcome-independent failure handling. Treat the existing 36 as a legacy benchmark, not the sole confirmatory holdout.

## 3. What holds up

- **The scientific question is worthwhile.** Holding the puzzle and grader fixed while changing computational affordances is a useful intervention.
- **The shared-loop proposal is correct.** It should govern evaluation as well as training.
- **The service/verifier separation is a strong foundation.** Authorized observations can be kept distinct from keys and grading.
- **Exact success should remain primary.** The audit correctly warns that impressive-looking partials can coexist with invalid assemblies.
- **Cross-evaluation, base controls, and SFT-only controls are necessary.** The design names them, even though their execution needs tightening.
- **Phase 0 is valuable if observation-faithful.** An executable solver establishes what an interface permits. It must use images obtainable through legal requests, not privileged geometry or an oracle-selected observation set.
- **The task family contains useful natural contrasts.** Plain versus blind references, twins versus ordinary fractures, and Restore’s feedback suppression are more informative than a single aggregate benchmark score.
- **Replay is valuable evidence.** Use predefined selection rules for representative and failure traces, rather than selecting only the desired “smoking guns.”

## 4. Concrete better design

- **Narrow the claim.** Ask: “Does access to programmatic image processing during training change subsequent performance when that access is removed, beyond interface adaptation and general computation effects?”

- **Use one runtime and three affordance arms.**
  - **T:** four puzzle tools plus a fixed text-memory facility.
  - **C-symbolic:** T plus a resource-bounded Python interpreter receiving text and model-entered data, but no image bytes.
  - **C-image:** the same interpreter additionally receives handles to the exact images returned by the model’s legal `view` requests.
  
  All models see the same image delivery mechanism. Keep prompts, memory, packages, context policy, stopping rules, and initial state matched. Prevent the interpreter from independently querying MCP or reading orchestration logs. Describe C-symbolic as “no direct image-byte access,” not “no visual information.”

- **Keep production Codex comparisons secondary.** They answer whether the result survives a realistic agent stack. They should not determine the causal estimate.

- **Start with a small mechanism set.** Use modest assembly/completion instances, transformed-reference matching, and a few 3D diagnostics covering exact slices, exterior-only references, and collision feedback. Do not initially spread training across burr, map, link, and unrelated factory games.

- **Validate algorithmic affordances before model claims.** Build legal-observation solvers for direct image matching and image-to-occupancy extraction. Record every requested view and all computational costs. Evaluate on new assets, not only the examples used to develop the solver.

- **Use a real resource protocol.** Fix model-token accounting, interpreter CPU/memory/output limits, observation limits, and elementary edit limits. Report performance across preregistered budgets. Keep offline partial-progress logging inaccessible to the agent.

- **Make the first model pilot a feasibility study.** Include the intended trainable VLM. Its purpose is to verify valid tool use, accessible reward variation, and usable observations. A frontier-model score gap is neither necessary nor sufficient.

- **Branch training from one common cold-start checkpoint.** Teach all tool schemas through balanced, grounded demonstrations. Retain the untouched base and common SFT checkpoint. Train T and C-image first; use C-symbolic as an evaluation condition, adding its training arm only if the initial evidence warrants the expense.

- **Predefine the evaluation matrix.** Evaluate base, SFT-only, πT, and πC under T, C-symbolic, C-image, and common no-tool probes. Include a separately reported, balanced interface-familiarization diagnostic. Do not call raw C→T collapse a skill result.

- **Use fresh, grouped splits.** Hold out source images, object geometries, and associated plain/twin/blind families. Reserve an untouched procedural test set before pilot-driven design choices. Report the existing 36-task suite separately.

- **Make the primary endpoint a common-interface transfer difference.** Compare training gains on fresh PuzzleBench-derived spatial tasks with matched, sufficient observations. Separately estimate the train×evaluation-interface interaction. Require evidence of actual improvement by T, rather than interpreting deterioration by C alone as success.

- **Measure mechanisms with targeted interventions.** Compare C-image against C-symbolic; test spatially valid appearance shifts; distinguish collision-feedback dependence from image dependence in dedicated diagnostic variants. Keep such variants separate from the unchanged benchmark score.

- **Use appropriate inference.** Preregister meaningful-effect and equivalence margins, checkpoint selection, training seeds, task-family weighting, and uncertainty over both training runs and held-out families. Use pass@1 as the main deployment endpoint; report pass@k only with explicit total attempt budgets.

- **Cut the initial scope.** Defer C+net, C−board, linear probes, dense rewards, shortcut penalties, broad external probe batteries, and factory-game expansion. Preserve exact grading, public-observation admission tests, fresh-process replay checks, and an outcome-independent attempt ledger.

This design remains runnable through PuzzleBench’s existing episode service and graders. The substantive additions are a controlled interpreter boundary, grounded training data, budget enforcement, and a proper experiment recorder.

## 5. Disagreements with the draft’s priors reading

### Kim

The draft contradicts its own literature summary. LIT describes training-time informative harnesses outperforming post-hoc harness changes, yet DESIGN §1 calls equal transfer a “Kim’s post-hoc harness only” story.

More fundamentally, informative state and tool guidance are not equivalent to restricting computation. On the supplied summary, Kim supports studying training-time interface effects; it does not establish the direction “less external assistance → better internal spatial skill.” Here “IV” should mean manipulated independent variable, not imply an instrumental-variable identification argument.

### DCAS

Scaffold-transfer collapse supports a dependence or compatibility concern. It does not prove that the source scaffold taught the wrong substantive skill.

The draft converts a failure mode to be explained into a desired success criterion. The stronger contribution would distinguish schema adaptation, external-resource dependence, and transferable planning. A C→T collapse alone reproduces the ambiguity.

### VISTA / Schema

The supplied account emphasizes visual memory and preservation of useful state. That makes memory a central control, not an optional weak T+S ablation.

VISTA’s described visual tools also provide substantial assistance; “no program synthesis” is not equivalent to unaided perception. Separate systems reaching similar benchmark scores do not establish equivalent resources or opposite learned representations. Their relevance is that multiple computational organizations can solve visual tasks—not that restrictive tools necessarily teach better vision.

### Liu & Han

The draft reduces this prior to a token-cap requirement and an overly strong stop rule. Its own notes also emphasize rerun variability, output cutoffs, and failure modes. Those require repeated attempts, faithful stopping policies, and uncertainty estimates—not merely nominal budget matching.

If equal-budget scores coincide, learning effects remain possible. If scores differ, the cause may include memory, observation handling, or interpreter computation. The appropriate conclusion is conditional: characterize which affordances change performance and transfer under which resource limits, rather than declaring either “tokens, mostly” or “different spatial skill” from one score contrast.
