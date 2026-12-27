# Point versus band during coupled startup

Offline readback only. The point control is plant02, and the band case is plant03. Both native manifests and source archives are checked. No run was launched for this readback. The read stops at fixed common sample counts, including when the writer has advanced. No closed-campaign evidence or later production eligibility can be inferred.

| Coupled time | Dry scans | Observed and confirmed robot commands per case | Stationary increments | Signed point integral | Signed band integral |
|---|---:|---:|---:|---:|---:|
| 90 s | 4,500 | 10,800 | 7,248 | −7.878 mm | +9.29 × 10⁻²³ m |
| 115.6 s | 5,780 | 13,872 after recheck | 10,320 | −11.217 mm | +1.32 × 10⁻²² m |
| 150 s | 7,500 | 18,000 | 14,448 | −15.704 mm | +1.85 × 10⁻²² m |

The measured carriage displacement after frame 3,552 was zero in both cases. Both integrators agree. The point residual first exceeded 2 mm at frame 5,393. The band residual remained tiny and nonzero. By 150 s, the observed stationary period spanned 120.4 s. Actual forces began to differ at frame 232, with a maximum absolute difference of 0.010973 N. Pre-step Y readings began to differ at frame 233, with a maximum absolute difference of 7.63 µm. Commanded targets and masses matched at every frame.

All 14 compared streams had zero differences and zero unmatched rows. These include native instrument images, dry and wet PLC inputs, outputs and commands, liquid packets and endpoints, station actions, body and contents states, closure claims, robot states and handling images, and rail targets. Both physical and controller command traces cover actual startup. The observed robot dispatch records at 150 s were byte-identical. The maximum observed guard wait differed at 4.6791 ms versus 72.8771 ms, with 738 versus 794 duplicate camera clocks accepted under the existing observer checks. Neither timing count implies an additional credited step.

A000 and B000 received matching ledger grants at 36.9 and 66.4 s, left filling at 85.2 and 115.5 s with 1.006522379 and 1.005635262 kg, and matched the simulated candidate mass and marker limits. A001 and B001 grants followed at 106.5 and 136.8 s. The cap support transition preceded the reported ownership update by three 10 Hz observations on each lane. A separate read through 115.8 s confirms the transfer reservation was active until the fully-inside indication. Feed was off with negligible residual flow. Both physical closures followed at least 36 consecutive compression samples and unloading. Retainer creation occurred at 108.933 and 139.233 s, before the respective closure claims at 112.65 and 142.95 s. The raw capper witnesses matched across all 36,000 lane-frame records. A000 is the deliberately weak retainer.

At 150 s the observed supports were ACC2_A and PICK_A for A000, CAP_B and WEIGH_B for B000. Neither item lost positive support in the sampled 10 Hz records. Both were in transit. Only A000 had a weigh precheck. The physical robot remained at the startup home target with open jaws, with no pick proof or Q502 decision. The robot tool deviated by up to 8.77 µm from the first observed pose. No claim about retention under manipulation, assay, release, stop or restart follows from this prefix.

## Reproduction

Run from the repository root with the same Python 3.12 standard library. Keep the scripts together in this directory. Every output name is exclusive. Use new alphanumeric labels for another read.

```powershell
$py = 'outputs/profile_demo/user_pilot_env/Scripts/python.exe'
$dir = 'outputs/plantarena_schedule_20261222/band_pair'
foreach ($n in 900,1156,1500) {
    & $py -I -S -B "$dir/verify.py" $n rerun1
}
& $py -I -S -B "$dir/dispatch.py" 1156 rerun1 rerun1
& $py -I -S -B "$dir/dispatch.py" 1500 rerun1 rerun1
& $py -I -S -B "$dir/handoff.py" rerun1
```

The initial 115.6 s observation confirmed 11,318 commands in the live compressed log. The additional 2,554 rows were confirmed after a buffer flush. Keep `cut_1156_a.json` together with `dispatch_1156_b.json`. The initial isolated import failure is in `dispatch_import_failure.txt`. The separate 115.8 s boundary read is `handoff_a.json`. The 150 s read and its supplement are `cut_1500_a.json` and `dispatch_1500_a.json`. The command records and 10 Hz ownership checks are only guaranteed for the named prefixes. Reader completion indicates that all requested rows were readable. Consult the actual differences, command completeness and separate force and dwell verdicts before interpreting a result.
