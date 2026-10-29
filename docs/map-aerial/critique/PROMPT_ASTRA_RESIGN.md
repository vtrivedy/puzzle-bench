You previously returned SHIP-WITH-CHANGES on the map-aerial Opus R2 fold with 3 must-fixes. Edit no files. Read only:

- docs/map-aerial/critique/RESPONSE_ASTRA_FOLD.md (your prior verdict + 3 must-fixes)
- docs/map-aerial/DESIGN.md status block (current)
- docs/map-aerial/audit_harden/audit_v2.json — read the `verdict`, `one_anchor`, and skim `decoy_visual_reject` (all_empty_ruled_out per decoy)
- docs/map-aerial/audit_harden/registration_v3.json (waterline_correspondence + pass)
- docs/map-aerial/audit_harden/crop_scale_evidence_c.md
- docs/map-aerial/audit_harden/decoy_reject_features_v2.md
- docs/map-aerial/audit_harden/park_true_correspondence.png
- docs/map-aerial/audit_harden/reg_usgs_board_blend.png
- docs/map-aerial/audit_harden/reg_frame_side_by_side.png

What changed since your fold:
1. Visual: named crop-scale rulings rewritten for current decoy IDs; 6/6 all_empty_ruled_out; sports-pitch decoy removed (renderer had no pitch markings).
2. Shortcut: real one-anchor (most-confident true locks its cell); CW rot90; stride≤8; result 2/8 ori, 2/8 pos; shortcut_wins=false.
3. Registration: freeze metric is Charles waterline correspondence (median 3.0 px / 80 pairs). Hand-landmark NCC remains diagnostic (~43 px) and is NOT the freeze bar. Frame transform identical (mirror+CW90).
4. P006 park crop forced so Public Garden circle is in-frame (see park_true_correspondence.png + crop_scale_evidence_c.md).

Return markdown only:
1. Verdict: SHIP | SHIP-WITH-CHANGES | CUT
2. For each of your 3 must-fixes: MET / NOT MET (one line evidence each)
3. Freeze now? YES/NO. If NO, ≤2 remaining blockers.
Terse, evidence-bound. No file edits.
