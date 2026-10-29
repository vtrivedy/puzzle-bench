# Burr-order — Astra H1 critique

## 1. VERDICT: CONCUR-WITH-CHANGES

**Harden burr; do not retire the family. Prefer H2b, keep assembly-from-shelves, and withhold Sol pilot approval until the certificates below exist.** The proposal correctly targets perception and the frontier ceiling, but currently allows a longer witness to substitute for harder required planning. Its CUT rules also contradict Vivek's explicit direction.

Static review at `bd9a8540523bb3114880f34537ff0e988cfa24a1`, including the untracked harden proposal. Read [DESIGN-harden](DESIGN-harden.md), [VERDICT](VERDICT.md), [ROUND2-opus](ROUND2-opus.md), [original DESIGN](DESIGN.md), the L10 [instruction](../../../jigsawbench/candidates/motion-burr6-l10/instruction.md) and [certificate](../../../jigsawbench/candidates/motion-burr6-l10/tests/motion_certificate.json). Also inspected the search/certifier source and prior Astra critiques. No trials, measurements, or certificate reruns; historical results below are source reports, thresholds are proposals. This memo alone changes; proposed amendments to DESIGN-harden are stated here.

The reported Sol/Astra successes establish real interleaving, not frontier headroom. Luna's free failure invalidates attributing its locked failure to motion planning; it does **not** establish perception as the sole cause. Packing, coordinate interpretation, interface use, and budget remain alternatives. H1 may make the frontier ceiling worse by removing work those models currently perform. H2 must survive that cleaner observation surface.

## 2. H1–H4 decisions

| Item | Decision | Required change |
| --- | --- | --- |
| H1 | Keep, rewrite attribution | Exact piece voxels are necessary but do not remove all perception or packing demands. Make target occupancy equally legible and validate the coordinate convention. |
| H2 | Rewrite; prefer **H2b > H2a > H2c** | Require unavoidable inter-piece dependencies, not merely a selected route's level sum or length. H2c is a supplementary recovery diagnostic, not a standalone substitute. |
| H3 | Keep assembly-from-shelves | Preserve the original capability and the useful packing control. Do not switch framing merely because search fails to find a higher level. |
| H4 | Keep instrumentation; drop pressure for now | Report effort without changing reward. A successful cheap probing policy is a hardening blocker, not an optional metric concern. |

**H1:** Publish normalized, sorted local voxel sets keyed by the actual public IDs, define anchor/origin and axis conventions, and show the placement equation `world_voxel = local_voxel + anchor`. Include exact **unlabeled target occupancy**, or equivalently complete legible coordinate slices, in both arms. This reveals the target already intended to be public, not its piece partition. Do not publish per-piece goal anchors, extraction order, notch provenance, meaningful IDs, or the certificate. Do not preserve assembled-coordinate offsets accidentally when converting the searcher's global piece sets into local lists.

A hash comparison must check canonical parsed coordinates and ID mapping against the served task, not just whether two generated files agree. Audit that public instructions and logs contain no private solution fields. Keeping renders is useful for understanding and audit; a server-side JSON file adds no agent information unless that information actually reaches the prompt.

Rewrite “removes the perception confound by construction” to “removes dependence on inferring piece voxels from images.” Free success is a prerequisite for interpreting locked failure; one free success and one locked failure are a diagnostic contrast, not established tier separation. Free failure with voxels does not justify diagnosing “lacks basic 3D packing” without further evidence.

**H2b first:** Multiple coupled phases could require sustained state tracking rather than one unlocking insight. But `[8,6,1,0,0]` is presently a **candidate witness**, not proof of that capability. In [opus_certify.py](scratch/opus_certify.py), `disassembly_tree` stops at the first ray-extractable state/piece found, deletes that piece, and recurses. It does not optimize the whole disassembly over extraction choices. A different first extraction—including a slightly later one—could leave a trivial remainder and a cheaper total route. Later levels are conditional on the chosen state; their sum is not a global lower bound. Search-radius restrictions and abstract deletion further narrow what is established.

Require a lower bound over all relevant extraction branches, including non-shortest first extractions that could improve the total. State the extraction predicate, whether removed pieces may return, and why the abstraction covers every legal assembly route in reverse. If it covers only permanently removed pieces, call it a restricted disassembly certificate and add a separate unrestricted argument. A timeout or unexplored boundary is UNKNOWN. Do not label either a proof of forced multi-phase assembly.

Retain total preparation depth ≥15 as a **screening target**, not a hardness theorem. To claim sustained interleaving, additionally establish that every solution must pass through at least two coupled phases in which distinct remaining pieces must move before the next separation; merely repeating a unit slide on one piece does not qualify. State the phase-boundary definition. If this cannot be certified, narrow the claim and return for review before a pilot.

**H2a second:** A certified higher first-pull lower bound is cleaner than an uncertified multi-phase sum, so evidence overrides this preference. However, ≥15 unit steps can describe one forced corridor with no choices. Report component structure, active-piece changes, and dependency reversals separately from distance. The current hill-climber ranks `(first_level, total_level)` lexicographically; that preference can discard promising multi-phase candidates. Change the selection objective before treating its failure as evidence against H2b. A first-pull maximum observed so far is not a bound on the family.

**H2c supplementary:** All legal slides are reversible. A reachable prefix cannot be an irreversible deadlock: reverse it, then follow a solution. Certify a *failed seating commitment*: name the prefix and initially settled subset, and prove that every completion moves at least two distinct members away from their goal poses. Supply a legal recovery witness. This is a lower bound on disturbed pieces, **not** on recovery length; two one-step retractions can be cheap. If claiming “no short recovery,” separately certify a defined move-cost bound. One contrived bad prefix is weak evidence; explain why a declared greedy policy reaches it and test recovery from it. Drop H2c as an alternative that alone satisfies the H2 gate.

**H4:** Record accepted unit slides, move entries, active-piece changes, rejected calls, attempted unit work, views, and wall-clock separately; split open-space transport from the coupled core. An oracle is a witness upper bound unless optimality is proved. Reject count is not reasoning difficulty: a correct plan can require zero rejects, and gratuitous invalid calls can defeat a reject-based ceiling rule. Do not impose move-budget reward until a later, separately reviewed design justifies it.

## 3. Framing: assembly-from-shelves

Keep assembly. It preserves the original question: infer an accepted packing and construct it through interdependent translations. Explicit geometry plus the matched free twin isolates the added motion burden better than changing the objective.

Disassembly starts with the correct piece partition and makes free placement onto shelves almost clerical. It would need a new capability statement and controls; it is not a fallback justified by failure to find level ≥15. It is useful as an organizer diagnostic of the same geometry.

Drop round-trip from this harden package. Under fixed orientations and reversible slides, a solver can remember the disassembly and invert it. Reassembly then measures recall and execution rather than a second planning problem. Final occupancy alone also lets do-nothing pass; adding a trusted separation checkpoint fixes that loophole but does not fix the duplicated reasoning. Different endpoints or changed geometry would be another task design.

## 4. Strongest remaining attacks

1. **Profile inflation / alternate extraction.** Optimize a convenient witness while a different order bypasses the deep remainder. Certifying only the selected BFS branch does not answer this attack.
2. **Cheap collision-oracle search.** Exact voxels simplify planning; atomic batch rejection permits speculative path tests without moving the board. Failed moves are informative. Floors from distant shelves can fail at approach while a near-core probe policy solves the actual lock cheaply. Cover both, including safe multi-step/batch probes under the public rollback semantics.
3. **A transport-based three-axis certificate.** Forbidding an axis from a shelf start can fail simply because a required anchor coordinate differs. That says nothing about three-dimensional interlocking. Axis necessity must be established in the coupled core, independent of approach and workspace walls.
4. **External subassembly and piece reuse.** Assemble elsewhere, park pieces in air, take long detours, temporarily reinsert an extracted piece, or choose another accepted filling. These are legal, not cheating. Deleting extracted pieces or tightening bounds can hide easier routes. Unique cover closes only the endpoint ambiguity.
5. **Residual observation confound or answer disclosure.** Local voxels leave the target to decode unless H1 is completed. Conversely, assembled-coordinate lists, ordering, colors, or shelf assignment can disclose the solution. Require neutral mappings and readable observations without a labeled goal partition.
6. **Ceiling hidden by bookkeeping.** More travel, extra rejections, token exhaustion, or another transport phase does not establish harder sequencing. A multi-phase instance can still be an obvious deterministic routine. The existing all-trapped lemma proves more than one active block for some piece; it does not prove deep search, a unique last-settler, or the proposed levels.

## 5. Pass/fail gates before Sol pilot

All boxes below are **pending requirements**, not results of this review. Failure blocks the candidate pilot; it does not cut burr.

- [ ] **Freeze the candidate and protocol.** Commit served assets, verifier, certifier, controls, floor policies/seeds, budgets, and intended thresholds. Pin with `.cursor/pin.sh` before each measurement. Record command, source commit, installed digest, result, n/CI or none, and log in result commits. Preserve L10's historical asset hashes when replacing the folder; never pool old and new trials under one result label.
- [ ] **Observation parity and independence.** Verify canonical local voxels and unlabeled target occupancy against the served geometry. Check origin/ID mapping, no private goal anchors or route leaks, and identical observations in both arms. Verify neutral shelf/palette/ID assignment. Free changes only the documented translation legality; fixed orientations and all other controls remain matched. Audit effective instructions and tool behavior, not merely a `path_check` diff.
- [ ] **Endpoint and reachability.** Prove unique accepted cover using the actual occupancy predicate; validate separated exterior starts and an empty fixture. Prove all-trapped for arbitrary single-piece translation paths with others fixed, using a complete finite-obstacle argument. `R≥8` alone is not such a proof. Demonstrate a legal exported shelf-to-goal oracle through public tools.
- [ ] **Meaningful hardening certificate.** Meet rewritten H2a or H2b, with explicit quantifiers, search bounds/completeness, and preparation-versus-pull accounting. No witness sum presented as a minimum; no UNKNOWN presented as false. Include the interleaving proof and retain honest oracle upper-bound labels. If H2c is claimed, certify the named commitment and recovery bound separately.
- [ ] **Intrinsic three-axis interaction.** Establish axis necessity in the core rather than shelf transport; certify or bound alternate routes, extraction choices, and exterior-subassembly shortcuts under the actual move model. Show coupled behavior survives generous exterior clearance. Radius/enlargement checks are robustness evidence, not an unbounded proof by themselves.
- [ ] **Exported runtime and verifier.** Oracle passes; blank, incomplete/overlapping/wrong occupancy fail. Teleports, turns, removals/reinsertion bypasses, and undo fail as specified. Test later-step and later-entry batch collisions for full rollback, including journal consistency. Verify `undo_available` agrees with disabled undo. Repeat collected-answer grading exactly in fresh processes; reject forged endpoint/journal mismatches and accept legal recovery after rejected attempts.
- [ ] **Floors at declared comparable budgets.** Run do-nothing, blind/random, greedy seating, and bounded local/probe policies from shelves and predeclared reachable core states, including phase transitions and H2c traps. Use new-geometry states, not untranslated L10 boards. Proposed stochastic gate: n≥40 per policy/start stratum, zero successes and two-sided Wilson95 upper ≤0.10; deterministic shortcut success blocks. Do not pool easy and hard starts. Include collision feedback and batch probes. Declare call, attempted-unit, and wall budgets; if floors cover less than model access, restrict the claim or match the pilot cap before launch.
- [ ] **Eyes-on evidence.** Inspect actual served text/images plus a replay of the oracle's coupled phases and a failed recovery attempt. Save screenshots/video linked in the PR. Confirm the visible motion matches journal/grader claims, not just the final solid.
- [ ] **Pilot ready, not launched.** Predeclare independent locked/free Sol episodes, matched 16 GiB resources, harness/tools-only restrictions, limits, invalid-run handling, exact Modal command, and cost estimate. Audit the trace analyzer on recorded/oracle traces. Require the further design critique round before launch. Generic `jigsawbench check` does not replace these schema-3 candidate gates.

The later Luna control protocol must also be fixed now: use repeated independent free and locked runs on the same version, report successes and uncertainty, and withhold planning attribution when free performance is unreliable. DESIGN-harden's “free ≥1/2,” pipeline “free ≥1,” and Opus's stronger locked-repeat requirement should not remain competing stopping rules. I recommend at least two free and three locked Luna episodes for the diagnostic screen, requiring both free successes before using locked failures as planning evidence. This is still a small-sample screen.

## 6. Cut rules endorsed — candidate rejection, not family retirement

Replace DESIGN-harden's CUT section with these rules before results arrive:

- **Validity failure:** stop this version for leaks, unsupported certificates, invalid accepted transitions, fresh-process disagreement, or an incorrect observation surface. Repair and revalidate; do not classify failures as model difficulty.
- **Shortcut success:** a reproducible simple policy at the declared budget, especially from the coupled core, rejects the claimed hardening. Diagnose how much preparation the seeded start supplied; a single near-goal success does not establish that an entire model failure was “didn't probe enough.” Redesign the exposed mechanism.
- **Ceiling:** if Sol, Astra, and Opus each solve both valid locked screen episodes, with trace review showing routine sequencing, reject “frontier-hard” and iterate. Apply this independently of Luna's free result and do not let a few extra rejects rescue it. Clean paired successes are screening evidence, not a precise population ceiling estimate.
- **No motion increment:** if repeated matched Sol free/locked traces show no substantive additional sequencing burden after transport and interface costs are separated, reject this hardening. Do not use an undefined wall-clock “≈” or reject counts alone as the trigger.
- **Control failure:** unreliable Luna free performance suppresses Luna planning-separation claims and triggers control diagnosis. It does not prove perception-only failure and does not authorize cutting burr. If all strong models fail locked despite reliable free success, hold for diagnosis rather than declaring success at making it hard.
- **Search exhaustion:** report “no certified candidate found under this method/budget,” retain the best candidates and stated limitations, and revise the generator/objective or revisit scope. Do not report “family exhausted at L10.” H5's six-piece preference is a scope choice, not an impossibility theorem.

Vivek's instruction forbids abandoning burr; it does not require shipping an invalid or saturated candidate. The previous Opus ceiling/perception concerns remain useful rejection tests for an instance. Their family-CUT consequence is superseded.

## 7. What would make this more of the same as motion-gate-02?

The [prior Astra review](ROUND1-astra.md) reports gate-02 already required order constraints, retractions, and nonmonotone progress. Those properties alone cannot establish novelty here. Reject the novelty claim if:

- z motion only carries parts from shelves into an otherwise planar lock;
- a few pieces remain effectively fixed while another routes through their pockets, recreating fixture corridors;
- “multi-phase” means independent repetitions of the same pocket/cap trick;
- extra difficulty comes from longer transport, tighter walls, or collision-feedback loops;
- the added signal disappears after geometry becomes explicit.

The desired difference is observable and certifiable: **movable pieces repeatedly change one another's feasible translations across three axes, requiring coupled offsets through multiple phases, with an empty fixture and generous staging space.** Show that interaction in certificates and replay. A larger level number or a burr-shaped rendering is insufficient.
