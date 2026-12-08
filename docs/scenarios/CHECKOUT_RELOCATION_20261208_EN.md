# Checkout relocation: leaving the old C: checkout path (declared 8 December 2026)

## 1. Goal

The project moved to `D:\CPS` on 7 December 2026. The old checkout path on drive C: is now a directory junction to
`D:\CPS`, kept so that hard-coded paths keep working (handover of 7 December, first action). The PI's goal is to remove
or move that old folder. This document declares the changes that remove the project's dependence on the old path,
and the checks that show the junction can go. It changes no model, plan, PLC, reader criterion or pinned configuration.

The old path appears below only as a pattern: `<old>` is `C:\Users\<user>\OneDrive\Desktop\workspace\CPS`, and in WSL
`/mnt/c/Users/<user>/OneDrive/Desktop/workspace/CPS`.

## 2. Already applied before this declaration (operational, no source change)

**2a. Line endings.** In `D:\CPS`, Git took `core.autocrlf=true` from the system gitconfig. With the repository's
`* text=auto`, checkouts after the move wrote CRLF working copies over LF blobs (364 files in the main checkout, 1,171
in this session's worktree, 448 in the `CPS-s06p` worktree). That changes the bytes that run manifests hash (found in
the short_v1 prepare, M1e-a smoke doc, tenth continuation). Set in the repository config (shared by every worktree):
`core.autocrlf=false` and `core.eol=lf`, so that `text=auto` files are checked out as their LF blobs. For each listed
file, removing CR from the working copy gave exactly the blob bytes (no content difference in any file); only then was
the working copy rewritten with the blob bytes and re-staged. Afterwards each of the three checkouts has no CRLF-over-LF
file, a clean status and no staged difference from HEAD. The nested Site repository (`sites/cps-observatory`) is a
separate repository and was not touched.

**2b. The `CPS-s06p` worktree.** The `codex/s06p-plc-reconcile` worktree (branch at 3fe6c07, merged into
`codex/native-factory-loop`) lived next to the old checkout on C:. `git worktree move` cannot cross drives, so it was
copied to `D:\CPS-s06p` with robocopy. Four entries in it were junctions into the old path (`external` and three
`outputs/` folders); robocopy followed them, so those copies were removed and replaced by junctions to the same folders
under `D:\CPS`. The 2,948 files outside those junctions compared equal by SHA-256 to the source. `git worktree repair`
registered the new location; the worktree's status is clean. The source on C: was then removed (its junctions first,
with `rmdir` without `/s`, so nothing under `D:\CPS` was reached).

## 3. Inventory of the remaining dependence

* **Live code with the old path written in it:** `sim/runner/adapters/plant_native.py` (the `--cd` and `PYTHONPATH` of
  the WSL episode command, inherited by `plant_fault.py`), `setup/run_q1_faults.py`, `setup/run_q2_comparison.py`,
  `setup/probe_wsl_stdio_relay.py`.
* **Code that opens a path stored in a pinned file or a stored output:** `sim/native_factory/process_worker.py` and
  `sim/processnet/worker.py` (`fmu_linux` from `configs/robot/*.json`), `setup/make_design_drawings.py`
  (`source_build` from `models/wetplant/geometry_*.json`), `setup/analyze_radau_trial_failure.py` and
  `setup/audit_wet_transient_errors.py` (stored FMU paths, mapped from `/mnt/c/` to `C:/`).
* **Current work (M1e-a):** the launcher, the short-check wrapper, the driver and their inputs derive every path from
  the checkout root; none of their input files holds an absolute path. The compiled native line carries compile-time
  source file names in its log and `_info.json`; it never opens them.
* **Outside the repository:** no scheduled task, no WSL configuration or `.pth` file (only compiled-model metadata in
  `/opt/cps-modelica/build`, inert as above), no project or environment junction other than the old path itself. The
  Codex app keeps a trusted-project entry keyed by the old path in its own configuration; that is the PI's setting and
  is not changed here (opening `D:\CPS` in Codex asks for trust once).
* **Not live:** the dated launchers of completed phases (`setup/launch_c1/c2/c3_20261117.ps1`, `launch_gc_20261118.ps1`,
  `launch_q1_v1.ps1`, `launch_q2_v1/v2.ps1`, `launch_r1c_20261109.ps1`, `launch_r2d/r3_20261110.ps1`,
  `launch_r4_20261116.ps1`, `launch_gc0_rq2v3.sh`), evidence files, handover notes and the lock-file comments in
  `configs/modelica/`.

## 4. Declared change

1. New `sim/repo_paths.py`: `REPO_ROOT`, `wsl_path(path)` (Windows path to its `/mnt/<drive>/...` form) and
   `relocate(path)`. `relocate` maps a path under the old checkout root, in Windows or WSL form, to the same relative
   path under the current checkout root (WSL form when the input was in WSL form or when running on Linux) and returns
   every other path unchanged. The old root is matched by a pattern with any user name (`(/mnt/c|c:)/Users/<any>/
   OneDrive/Desktop/workspace/CPS`, case-insensitive, either separator), so no user name enters the code.
2. `process_worker.py` and `processnet/worker.py` open `relocate(config['fmu_linux'])`. The pinned configurations keep
   their bytes.
3. `plant_native.py`, `run_q1_faults.py`, `run_q2_comparison.py` and `probe_wsl_stdio_relay.py` build the WSL `--cd` and
   `PYTHONPATH` from `wsl_path(REPO_ROOT)`.
4. `make_design_drawings.py`, `analyze_radau_trial_failure.py` and `audit_wet_transient_errors.py` open stored paths
   through `relocate` (the latter two keep their existing fallback order: the stored path if it exists, else the mapped one).
5. Current-instruction documents name `D:\CPS` or a repository-relative path: `docs/CLAUDE_CODE_START_PROMPT.txt`,
   `sim/detectors/gdn/README.md`, `sim/isaac/conveyor_demo/README.md`.

Not changed: the dated launchers of completed phases (records of what ran; re-running one is a new phase with its own
declaration and a root-derived launcher), every pinned configuration, model geometry file and evidence file.

**Consequence, declared:** `plant_native.py` is one of the sources that `PlantNativeAdapter` hashes into its
`backend_id` and into each episode's cache identity (`plant_fault_plc` inherits it). After this change both adapters have
new backend ids, so episodes cached by the earlier Q1/Q2 studies are not reused by a new study; they remain on disk
unchanged. No other hashed source set includes a changed file: the M1e-a driver's source snapshot does not include any of
them.

## 5. Acceptance

1. Unit tests for `sim/repo_paths.py`: Windows and WSL forms of the old root (either separator and case, with and
   without a sub-path) map to the current root; paths elsewhere, relative paths and a path that only shares a prefix
   (`.../CPS-s06p/...`) are unchanged.
2. Full test suite: no failure beyond the three known before this change (M1e-a smoke doc, ninth continuation).
3. With the old-path junction temporarily removed (`cmd /c rmdir`, no `/s`; recreated afterwards with
   `mklink /J` to `D:\CPS`), and nothing else running:
   a. the full test suite, with the same result as 2;
   b. the M1e-a probe step (build v4, 2 orders, stub isaacsim) into a fresh folder: exit 97 and a manifest equal to
      `manifest_probe_v4_o2`'s except for fields that name the output folder or the time;
   c. inside WSL, `relocate` of each `fmu_linux` in `configs/robot/*.json` names an existing file;
   d. the plant adapter's WSL command starts in the checkout (`pwd` through the same `--cd`);
   e. a stored-run reader re-read: `audit_dose_coupling.py` on short_v1's final attempt into a fresh folder gives output
      equal to the stored `dose_readback.json`.
4. A search of `sim/`, `setup/` (except the dated launchers above) and `tests/` for the old root finds only the
   pattern in `sim/repo_paths.py`.

If all pass, the junction may be removed by the PI's decision (removing it with `rmdir` without `/s` deletes only the
link). Stored outputs of older runs that record absolute old paths are not rewritten; a reader that opens one uses
`relocate`, which this change adds where such reads exist today.

## 6. Amendment before any code change (8 December 2026)

Reading the files to change showed two further pins, so the declared change is narrowed and its consequence widened:

* `setup/run_q1_faults.py` and `setup/run_q2_comparison.py` refuse to resume a frozen design when their own bytes differ
  from the design's `suite_sha256`. They are **not changed** (item 3 now covers `plant_native.py` and
  `probe_wsl_stdio_relay.py` only); like the dated launchers they are records of the completed Q1/Q2 studies, and a
  future run of either suite is a new suite version.
* `sim/runner/engine.source_manifest()` hashes every `.py` under `sim/runner/` and `sim/processnet/`, and runner-based
  study designs pin it. Changing `plant_native.py` and `sim/processnet/worker.py` therefore also changes the runner source
  manifest: a frozen runner design (the completed Q1/Q2 and factory studies) would refuse to resume under the new
  sources, and a new study pins the new manifest. `sim/repo_paths.py` sits outside the hashed folders. No runner study
  is open.

## 7. Correction to 2a, found during acceptance (8 December 2026)

Section 2a was wrong about the cause and its remedy was wrong for the main checkout. The CRLF files were not written by
checkouts after the move: the old checkout was already mixed, and its CRLF files came to `D:\CPS` byte for byte. Frozen
builds hashed some of them as CRLF: `outputs/rq_hfix_20261130/dual_build_v1/manifest.json` records
`models/materialflow/CPSWetThermal.mo` as `5ae93936…`, the hash of its CRLF bytes. `s1_campaign.source_matches` accepts
a CRLF checkout against an LF build, not the reverse, so after the 2a rewrite to LF `check_build_sources` refused that
build. The full suite in the main checkout showed it as a fourth failure
(`test_s1_w3a_runner.py::HorizonOnlyRebuild::test_stored_campaign_build_is_admitted`), and the M1e-a driver calls the same
check (`native_robot_cycle.py`), so the next M1e-a run would have refused to start.

Remedy: the 364 files in the main checkout and the 448 in `D:\CPS-s06p` were restored to their previous bytes. Git had
reported each as `w/crlf` (every line ending CRLF) over a blob without CR, so the previous bytes are exactly the blob
with LF replaced by CRLF; that was written only where the file still equalled its blob. Afterwards
`CPSWetThermal.mo` hashes to `5ae93936…` again, both checkouts are clean with nothing staged, and
`tests/test_s1_w3a_runner.py` passes (26). The three PLC sources restored to LF before short_v1 keep their LF bytes, the
bytes complete_v2 recorded. This session's worktree keeps LF: its CRLF copies were written by its own checkout, and no
run reads from it.

What the setting does now: `core.autocrlf=false` and `core.eol=lf` make Git write LF whenever it writes a file (checkout,
merge, restore); a file Git does not touch keeps its bytes, whichever ending it has. Git still sees no change in a
CRLF working copy of a `text=auto` file. So pins of untouched files hold; a file that Git rewrites gets LF bytes. Under
the old setting it got CRLF bytes, which broke the LF pins (the three PLC sources); under the new one it would break a
CRLF pin. A durable remedy is to make the source-hash comparisons accept either ending in both directions; that is a
reader and driver revision, not part of this change.

The first acceptance round (`run_acceptance.log`) ran while the files were LF: its suite result counts that fourth
failure, and its probe step aborted at once because the script set `$ErrorActionPreference='Stop'`, under which
PowerShell 5.1 turns native stderr into a terminating error (its probe folder is empty). Both are kept. A second round
(`run_acceptance_r2.ps1`, fresh output names, `Continue`) repeats acceptance 3 on the restored bytes.

## 8. Results (8 December 2026): accepted

Evidence: `docs/evidence/checkout-relocation-20261208/` (`acceptance_r2.json`, both rounds' scripts and logs, local
paths replaced by placeholders); raw outputs in `outputs/checkout_relocation_20261208/`.

1. **Unit tests:** `tests/test_repo_paths.py`, 17 passed.
2. **Full suite** (this worktree, junction present): 3 failed, 771 passed, 15 skipped, 1 collection error; the same three
   failures and the same collection error (`imageio_ffmpeg` missing) as before the change.
3. **Junction removed** (round 2, under the runtime lock; the junction was recreated to `D:\CPS` afterwards, in both rounds):
   a. full suite in the main checkout: 3 failed, 783 passed, 3 skipped, 1 collection error, the same three failures
      (the main checkout has the stored outputs, so fewer tests skip);
   b. the M1e-a probe (build v4, 2 orders, short-check arguments): exit 97; its manifest equals
      `manifest_probe_v4_o2`'s in all 1,236 leaves (the manifest records no output folder or time);
   c. in WSL, all four `fmu_linux` values in `configs/robot/` are under the old root and relocate to existing files under
      `/mnt/d/CPS/outputs/`;
   d. the plant adapter's WSL root is `/mnt/d/CPS`; the WSL check ran with that `--cd`;
   e. `audit_dose_coupling.py` re-read of short_v1's attempt 1 is byte-equal to the stored `dose_readback.json`.
4. **Search** of `sim/`, `setup/` (except the declared dated launchers and the Q1/Q2 suites) and `tests/`: the old root
   appears only in `sim/repo_paths.py` (its pattern and docstring) and in `tests/test_repo_paths.py` fixtures, which use
   a placeholder user name.

Round 1 is kept as a failure record (section 7): its suite had the fourth failure caused by the 2a rewrite, and its
probe step aborted under `$ErrorActionPreference='Stop'`.

**State for the PI's decision.** Nothing in the current work, the repository's live code or the environments needs the
old path. The junction can be removed with `cmd /c rmdir "<old>"` (no `/s`: it deletes only the link). What still names
the old path, and is not needed: the dated launchers and the Q1/Q2 suites (records), evidence files, and the Codex app's
trusted-project entry. The old `workspace` folder on C: also holds unrelated projects; they are untouched.

**Next:** back to the remaining M1 items. Follow-up recorded, not started: make the source-hash comparisons accept
either line ending in both directions (section 7), as a declared driver and reader revision.

## 9. Junction removed (8 December 2026, the PI's decision)

The PI asked for the junction to be removed, as a step towards dropping the old C: folder entirely. Before removal:
no running process had the old path in its command line or executable path; no runtime lock was held; no scheduled
task, user environment variable, startup shortcut, project venv `.pth`/`direct_url.json`, WSL shell profile,
`/etc/fstab`, `/etc/wsl.conf`, systemd unit, crontab or `/opt` environment named it; `git worktree list` showed no
worktree under it. Two application records are keyed by the old path and were left alone: Claude Code's per-project
entry in its user state file, and the Codex app's trusted-project entry (the PI's setting).

`cmd /c rmdir "<old>"` (no `/s`) exited 0; the old path no longer exists; `D:\CPS` has the same 30 top-level entries
and the same Git status. All 51 links in `D:\CPS`, `D:\CPS-s06p` and the agent worktrees (top level and `outputs/`)
resolve, none to the old path. After removal: `tests/test_repo_paths.py` 17 passed; the WSL check (`wsl_check.py`,
from the `D:\CPS` checkout) passed, all four pinned `fmu_linux` paths existing; `D:\CPS-s06p` is clean at its commit.

What still names the old path is a record, not a dependency (section 8). The C: `workspace` folder now holds only
the unrelated projects and two archives, one of them an October CPS deployment package
(`CPS-package-20261014-1934.zip`, from `setup/make_package.ps1`); it was not moved.
