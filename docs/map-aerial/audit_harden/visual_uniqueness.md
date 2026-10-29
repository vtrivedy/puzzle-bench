# Crop-window / rotation-specific visual evidence (Astra resign2 fix)

Decoy competitive all-rot rulings (freeze bar): **6/6** (competitive = score >= max(0.12, 3rd-best empty); each: all 4 aerial rots contradicted).
Decoy all-8-empty all-rot (diagnostic): **3/6**.
Inland discriminative uniqueness: **MET** (inland trues vs inland empties [(0, 0), (2, 0), (2, 3), (3, 2), (3, 3)]).
NCC rank-1 diagnostic: **3/8** (not freeze bar).
visual_blocker_cleared: **True**

## Inland trues — discriminative vs inland empties
### P001 — all_disc=True signature=True
Claim: inland urban fabric ink=0.23 bld=0.23 pad=0.08 fine=0.98; no water; no park ring
Construction window@[154, 89]: ink=0.23 bld=0.23 pad=0.08 fine=0.98 diag=0.23 water=0.00
Panel: `inland_disc_P001.png`
- empty [0, 0] [DISC] ncc=0.099 win@[48, 168]: empty large_pad=0.21 >> true 0.08; true fine_parcel=0.98 > empty 0.69; empty bld=0.30 > true 0.23
- empty [2, 0] [DISC] ncc=0.131 win@[104, 152]: empty large_pad=0.25 >> true 0.08; true fine_parcel=0.98 > empty 0.61; true diag_energy=0.23 > empty 0.17; empty bld=0.34 > true 0.23; true ink=0.23 > empty 0.17; true construction window has arterial corridor; empty does not
- empty [2, 3] [DISC] ncc=0.087 win@[104, 64]: true ink=0.23 > empty 0.15; empty large_pad=0.21 >> true 0.08; true fine_parcel=0.98 > empty 0.66; true diag_energy=0.23 > empty 0.15; empty bld=0.30 > true 0.23; true construction window has arterial corridor; empty does not
- empty [3, 2] [DISC] ncc=0.104 win@[96, 56]: true ink=0.23 > empty 0.15; empty large_pad=0.28 >> true 0.08; true fine_parcel=0.98 > empty 0.52; true diag_energy=0.23 > empty 0.15; empty bld=0.35 > true 0.23
- empty [3, 3] [DISC] ncc=0.096 win@[96, 80]: true ink=0.23 > empty 0.11; empty large_pad=0.38 >> true 0.08; true fine_parcel=0.98 > empty 0.16; true diag_energy=0.23 > empty 0.11; empty bld=0.42 > true 0.23; true construction window has arterial corridor; empty does not

### P003 — all_disc=True signature=True
Claim: inland urban fabric ink=0.22 bld=0.42 pad=0.36 fine=0.27; no water; no park ring
Construction window@[95, 96]: ink=0.22 bld=0.42 pad=0.36 fine=0.27 diag=0.23 water=0.00
Panel: `inland_disc_P003.png`
- empty [0, 0] [DISC] ncc=0.129 win@[144, 48]: true construction window has arterial corridor; empty does not
- empty [2, 0] [DISC] ncc=0.099 win@[32, 32]: true bld=0.42 > empty 0.35; fine_parcel true=0.27 vs empty=0.51
- empty [2, 3] [DISC] ncc=0.135 win@[112, 24]: true bld=0.42 > empty 0.31; true ink=0.22 > empty 0.13; true large_pad=0.36 > empty 0.20; true diag_energy=0.23 > empty 0.13; fine_parcel true=0.27 vs empty=0.67; true construction window has arterial corridor; empty does not
- empty [3, 2] [DISC] ncc=0.101 win@[112, 96]: true ink=0.22 > empty 0.15; true diag_energy=0.23 > empty 0.15
- empty [3, 3] [DISC] ncc=0.126 win@[72, 88]: true ink=0.22 > empty 0.11; true fine_parcel=0.27 > empty 0.11; true diag_energy=0.23 > empty 0.11; true construction window has arterial corridor; empty does not

### P004 — all_disc=True signature=True
Claim: inland urban fabric ink=0.21 bld=0.20 pad=0.10 fine=0.92; no water; no park ring
Construction window@[117, 131]: ink=0.21 bld=0.20 pad=0.10 fine=0.92 diag=0.21 water=0.02
Panel: `inland_disc_P004.png`
- empty [0, 0] [DISC] ncc=0.105 win@[40, 64]: empty large_pad=0.28 >> true 0.10; true fine_parcel=0.92 > empty 0.46; empty bld=0.37 > true 0.20
- empty [2, 0] [DISC] ncc=0.102 win@[24, 56]: empty large_pad=0.31 >> true 0.10; true fine_parcel=0.92 > empty 0.43; empty bld=0.35 > true 0.20
- empty [2, 3] [DISC] ncc=0.119 win@[72, 80]: true ink=0.21 > empty 0.14; true fine_parcel=0.92 > empty 0.75; true diag_energy=0.21 > empty 0.14; empty bld=0.28 > true 0.20; true construction window has arterial corridor; empty does not
- empty [3, 2] [DISC] ncc=0.116 win@[56, 80]: true ink=0.21 > empty 0.13; empty large_pad=0.22 >> true 0.10; true fine_parcel=0.92 > empty 0.61; true diag_energy=0.21 > empty 0.13; empty bld=0.30 > true 0.20; true construction window has arterial corridor; empty does not
- empty [3, 3] [DISC] ncc=0.105 win@[88, 160]: true ink=0.21 > empty 0.14; empty large_pad=0.32 >> true 0.10; true fine_parcel=0.92 > empty 0.27; true diag_energy=0.21 > empty 0.14; empty bld=0.39 > true 0.20; true construction window has arterial corridor; empty does not

### P005 — all_disc=True signature=True
Claim: inland urban fabric ink=0.19 bld=0.35 pad=0.25 fine=0.54; no water; no park ring
Construction window@[93, 100]: ink=0.19 bld=0.35 pad=0.25 fine=0.54 diag=0.19 water=0.00
Panel: `inland_disc_P005.png`
- empty [0, 0] [DISC] ncc=0.089 win@[56, 56]: true fine_parcel=0.54 > empty 0.45
- empty [2, 0] [DISC] ncc=0.108 win@[128, 40]: fine_parcel true=0.54 vs empty=0.65; true construction window has arterial corridor; empty does not
- empty [2, 3] [DISC] ncc=0.114 win@[120, 104]: true large_pad=0.25 > empty 0.14; true diag_energy=0.19 > empty 0.15; true bld=0.35 > empty 0.27; fine_parcel true=0.54 vs empty=0.82; true construction window has arterial corridor; empty does not
- empty [3, 2] [DISC] ncc=0.115 win@[128, 120]: empty large_pad=0.37 >> true 0.25; true fine_parcel=0.54 > empty 0.27; true diag_energy=0.19 > empty 0.15; empty bld=0.42 > true 0.35
- empty [3, 3] [DISC] ncc=0.106 win@[96, 32]: true fine_parcel=0.54 > empty 0.32; true diag_energy=0.19 > empty 0.14; true ink=0.19 > empty 0.14; true construction window has arterial corridor; empty does not

### P014 — all_disc=True signature=True
Claim: inland urban fabric ink=0.15 bld=0.26 pad=0.25 fine=0.15; no water; no park ring
Construction window@[32, 104]: ink=0.15 bld=0.26 pad=0.25 fine=0.15 diag=0.15 water=0.00
Panel: `inland_disc_P014.png`
- empty [0, 0] [DISC] ncc=0.130 win@[56, 136]: empty bld=0.36 > true 0.26; empty ink=0.23 > true 0.15; fine_parcel true=0.15 vs empty=0.52; diag_energy true=0.15 vs empty=0.23; empty window has arterial corridor; true construction window does not
- empty [2, 0] [DISC] ncc=0.120 win@[120, 168]: empty bld=0.31 > true 0.26; fine_parcel true=0.15 vs empty=0.78; diag_energy true=0.15 vs empty=0.18
- empty [2, 3] [DISC] ncc=0.137 win@[96, 24]: fine_parcel true=0.15 vs empty=0.65
- empty [3, 2] [DISC] ncc=0.131 win@[24, 168]: true diag_energy=0.15 > empty 0.09; empty bld=0.35 > true 0.26; true ink=0.15 > empty 0.09; fine_parcel true=0.15 vs empty=0.43
- empty [3, 3] [DISC] ncc=0.148 win@[128, 168]: empty bld=0.37 > true 0.26; fine_parcel true=0.15 vs empty=0.40

## Decoys — all-rotation concrete rulings
### P006 — competitive_ruled=True all_windows_ruled=True thresh=0.1643748816557425
Geometry claim: None
- empty [0, 0] [OK] window@[144, 104] best_rot=270° s=0.115 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[144, 104] dense urban (ink=0.19, bld=0.47) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)
- empty [1, 2] [OK] window@[136, 72] best_rot=180° s=0.185 per_rot_n_reasons=[2, 2, 2, 2] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[136, 72] shows H arterial corridor | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 0] [OK] window@[168, 168] best_rot=180° s=0.142 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[168, 168] dense urban (ink=0.18, bld=0.28) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 1] [OK] window@[40, 72] best_rot=180° s=0.164 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[40, 72] shows V arterial corridor | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 3] [OK] window@[136, 48] best_rot=90° s=0.118 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[136, 48] dense urban (ink=0.15, bld=0.29) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=90°)
- empty [3, 1] [OK] window@[144, 32] best_rot=0° s=0.126 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/shore with land fabric (green=0.17); window@[144, 32] is open-water-dominant (water=0.51, bld=0.00) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=0°)
- empty [3, 2] [OK] window@[48, 152] best_rot=180° s=0.134 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[48, 152] dense urban (ink=0.10, bld=0.36) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [3, 3] [OK] window@[72, 168] best_rot=90° s=0.162 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[72, 168] dense urban (ink=0.14, bld=0.38) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=90°)

### P007 — competitive_ruled=True all_windows_ruled=False thresh=0.12
Geometry claim: fine residential lots (small parcel rhythm; no water; no multi-lane corridor)
- empty [0, 0] [FAIL] window@[24, 56] best_rot=90° s=0.103 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=90° reasons_at_best=[]
- empty [1, 2] [OK] window@[144, 144] best_rot=180° s=0.136 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: window@[144, 144] on map(1,2) has rendered water (frac=0.11); aerial is clearly dry urban (waterish=0.001, green=0.05) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 0] [FAIL] window@[40, 168] best_rot=0° s=0.093 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=0° reasons_at_best=[]
- empty [2, 1] [OK] window@[80, 168] best_rot=180° s=0.112 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: window@[80, 168] on map(2,1) has rendered water (frac=0.15); aerial is clearly dry urban (waterish=0.001, green=0.05) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 3] [FAIL] window@[48, 152] best_rot=90° s=0.106 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=90° reasons_at_best=[]
- empty [3, 1] [OK] window@[104, 32] best_rot=270° s=0.119 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: window@[104, 32] on map(3,1) has rendered water (frac=0.41); aerial is clearly dry urban (waterish=0.001, green=0.05) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)
- empty [3, 2] [FAIL] window@[80, 144] best_rot=270° s=0.110 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=270° reasons_at_best=[]
- empty [3, 3] [FAIL] window@[88, 24] best_rot=90° s=0.116 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=90° reasons_at_best=[]

### P009 — competitive_ruled=True all_windows_ruled=True thresh=0.14438844236080414
Geometry claim: curved boulevard + large commercial roofs (median geometry; bright roofs)
- empty [0, 0] [OK] window@[24, 120] best_rot=180° s=0.106 per_rot_n_reasons=[2, 2, 2, 2] failing=[]: aerial has water body (waterish=0.053); window@[24, 120] on map(0,0) has no rendered water (frac=0.00) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [1, 2] [OK] window@[144, 160] best_rot=180° s=0.144 per_rot_n_reasons=[2, 2, 2, 2] failing=[]: aerial waterfront urban fabric (waterish=0.053, edge=31.4); window@[144, 160] is water-dominant/low-bld (bld=0.00, ink=0.14, water=0.13) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 0] [OK] window@[112, 152] best_rot=90° s=0.116 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial has water body (waterish=0.053); window@[112, 152] on map(2,0) has no rendered water (frac=0.00) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=90°)
- empty [2, 1] [OK] window@[32, 160] best_rot=180° s=0.151 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial waterfront urban fabric (waterish=0.053, edge=31.4); window@[32, 160] is water-dominant/low-bld (bld=0.08, ink=0.13, water=0.17) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 3] [OK] window@[72, 32] best_rot=90° s=0.137 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial has water body (waterish=0.053); window@[72, 32] on map(2,3) has no rendered water (frac=0.00) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=90°)
- empty [3, 1] [OK] window@[56, 64] best_rot=270° s=0.117 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial waterfront urban fabric (waterish=0.053, edge=31.4); window@[56, 64] is water-dominant/low-bld (bld=0.00, ink=0.00, water=0.45) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)
- empty [3, 2] [OK] window@[24, 120] best_rot=270° s=0.123 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial has water body (waterish=0.053); window@[24, 120] on map(3,2) has no rendered water (frac=0.00) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)
- empty [3, 3] [OK] window@[48, 120] best_rot=90° s=0.108 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial has water body (waterish=0.053); window@[48, 120] on map(3,3) has no rendered water (frac=0.00) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=90°)

### P010 — competitive_ruled=True all_windows_ruled=False thresh=0.12
Geometry claim: residential + continuous highway-edge corridor (thick dark linear fabric)
- empty [0, 0] [FAIL] window@[152, 48] best_rot=90° s=0.085 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=90° reasons_at_best=[]
- empty [1, 2] [OK] window@[136, 40] best_rot=270° s=0.095 per_rot_n_reasons=[3, 3, 3, 3] failing=[]: window@[136, 40] on map(1,2) has rendered water (frac=0.06); aerial is clearly dry urban (waterish=0.003, green=0.03) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)
- empty [2, 0] [FAIL] window@[152, 56] best_rot=0° s=0.085 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=0° reasons_at_best=[]
- empty [2, 1] [OK] window@[160, 56] best_rot=0° s=0.111 per_rot_n_reasons=[2, 2, 2, 2] failing=[]: window@[160, 56] on map(2,1) has rendered water (frac=0.13); aerial is clearly dry urban (waterish=0.003, green=0.03) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=0°)
- empty [2, 3] [FAIL] window@[160, 144] best_rot=0° s=0.087 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=0° reasons_at_best=[]
- empty [3, 1] [OK] window@[152, 128] best_rot=180° s=0.100 per_rot_n_reasons=[2, 2, 2, 2] failing=[]: window@[152, 128] on map(3,1) has rendered water (frac=0.92); aerial is clearly dry urban (waterish=0.003, green=0.03) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [3, 2] [FAIL] window@[40, 112] best_rot=0° s=0.102 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=0° reasons_at_best=[]
- empty [3, 3] [FAIL] window@[96, 80] best_rot=90° s=0.093 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=90° reasons_at_best=[]

### P011 — competitive_ruled=True all_windows_ruled=False thresh=0.15514822146659077
Geometry claim: None
- empty [0, 0] [FAIL] window@[144, 128] best_rot=270° s=0.135 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=270° reasons_at_best=[]
- empty [1, 2] [OK] window@[152, 152] best_rot=180° s=0.172 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: window@[152, 152] on map(1,2) has rendered water (frac=0.13); aerial is clearly dry urban (waterish=0.002, green=0.08) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 0] [FAIL] window@[152, 128] best_rot=0° s=0.112 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=0° reasons_at_best=[]
- empty [2, 1] [OK] window@[96, 40] best_rot=180° s=0.154 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: window@[96, 40] on map(2,1) has rendered water (frac=0.20); aerial is clearly dry urban (waterish=0.002, green=0.08) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [2, 3] [FAIL] window@[96, 72] best_rot=0° s=0.104 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=0° reasons_at_best=[]
- empty [3, 1] [OK] window@[136, 112] best_rot=270° s=0.155 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: window@[136, 112] on map(3,1) has rendered water (frac=0.87); aerial is clearly dry urban (waterish=0.002, green=0.08) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)
- empty [3, 2] [FAIL] window@[128, 56] best_rot=90° s=0.099 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=90° reasons_at_best=[]
- empty [3, 3] [FAIL] window@[128, 152] best_rot=90° s=0.146 per_rot_n_reasons=[0, 0, 0, 0] failing=[0, 90, 180, 270]: NOT ruled — rotations without concrete contradiction: [0, 90, 180, 270]; best_auto_rot=90° reasons_at_best=[]

### P013 — competitive_ruled=True all_windows_ruled=True thresh=0.2833915941305871
Geometry claim: None
- empty [0, 0] [OK] window@[152, 48] best_rot=90° s=0.156 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[152, 48] dense urban (ink=0.19, bld=0.46) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=90°)
- empty [1, 2] [OK] window@[168, 128] best_rot=0° s=0.286 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[168, 128] shows H arterial corridor | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=0°)
- empty [2, 0] [OK] window@[80, 32] best_rot=0° s=0.211 per_rot_n_reasons=[2, 2, 2, 2] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[80, 32] shows V arterial corridor | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=0°)
- empty [2, 1] [OK] window@[40, 160] best_rot=0° s=0.283 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/shore with land fabric (green=0.17); window@[40, 160] is open-water-dominant (water=0.17, bld=0.06) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=0°)
- empty [2, 3] [OK] window@[96, 24] best_rot=270° s=0.168 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[96, 24] dense urban (ink=0.13, bld=0.30) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)
- empty [3, 1] [OK] window@[168, 168] best_rot=180° s=0.239 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/shore with land fabric (green=0.17); window@[168, 168] is open-water-dominant (water=0.86, bld=0.00) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=180°)
- empty [3, 2] [OK] window@[128, 168] best_rot=0° s=0.149 per_rot_n_reasons=[2, 2, 2, 2] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[128, 168] shows V arterial corridor | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=0°)
- empty [3, 3] [OK] window@[88, 88] best_rot=270° s=0.198 per_rot_n_reasons=[1, 1, 1, 1] failing=[]: aerial park/lawn/shore-park (green=0.17); window@[88, 88] dense urban (ink=0.11, bld=0.44) | checked rots {0,90,180,270}: ALL contradicted (best_auto_rot=270°)

