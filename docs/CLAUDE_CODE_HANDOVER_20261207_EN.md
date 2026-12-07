# Claude Code handover, 7 December 2026

This note supersedes the live-state parts of `CLAUDE_CODE_HANDOVER_20261101_EN.md` (that note's tool setup,
security rules and RKA IDs still apply). Read this first, then `docs/PROGRESS.md` (latest entries at the end of the
Goal 2 section) and `docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md` from "Eighth continuation".

## 1. Where things are

- **Checkout.** The project moved on 7 December 2026 from the old Windows checkout under the OneDrive desktop
  workspace to `D:\CPS` (759 GB, 455,365 files, verified equal). Work only in `D:\CPS`.
- **Branch.** `codex/native-factory-loop` at `3c547a9`; `main` is fast-forwarded to it; both pushed to the public
  repository `infinitywings/plantarena`. Keep `main` fast-forwarded (`git push origin codex/native-factory-loop:main`).
- **Nested Site repository.** `sites/cps-observatory` at `d83fc3f`, a separate Git repository; never flatten or
  gitlink it.
- **Agent worktrees.** Twelve finished agent worktrees under `.claude/worktrees/` (all repaired to `D:\CPS`). Their
  `outputs/` hold raw run data (for example `agent-adaa649aa821c98c9/outputs/s1_m1ea_20261204/complete_v2/`,
  `agent-acd284e4cba731a7f/outputs/s1_m1ea_20261204/complete_v1*`). Keep them.
- **Sibling worktree.** `CPS-s06p` (branch `codex/s06p-plc-reconcile`, 123 MB) stayed in the old workspace on C:
  and now points at `D:\CPS\.git`.
- **Environments stay on C:.** `C:\cps-envs` (robot platform pixi env, GDN env), `C:\isaac`, the WSL distribution
  `CPS-OpenModelica-1.27.1`, the RKA runtime. `.venv` was rebuilt in `D:\CPS` with `uv sync --offline`.

## 2. First action in a new session: the compatibility junction

Tracked files hardcode the old checkout path (WSL `/mnt/c/...` FMU paths in hash-pinned configs such as
`configs/robot/native_factory_v1.json`, the WSL command in `sim/runner/adapters/plant_native.py`, several
launchers). The old folder is now empty; the previous session held it as its working directory, so it could not be
replaced. In the new session, replace the empty folder with a directory junction to `D:\CPS`. The exact path and
command are in the local Claude memory note `project-move-to-d` (not committed, because the public repository must
not carry local user paths). Check that the folder is empty before removing it; never delete anything else.
Verify afterwards that the old path resolves to `D:\CPS` from Windows and from the WSL distribution.

## 3. State of Goal 2 M1e-a

- **complete_v2 passed** (7 December): the first M1e-a run to complete its 20 declared orders to the driver's own
  endpoint (3,303.5 s simulated, 41,510 s wall, exit 0). All six declared criteria pass; every reader check is true
  except the cycle reader's declared development exception. Evidence: `docs/evidence/s1-m1ea-20261204/complete_v2/`.
- **Revision 16 (TokLeft)** fixed complete_v1's W4 identity fault (block-C gate refused the motion-token item of the
  body that had just shipped). Identical in `plc/dry_line/DryLineProgram.st.in` and `DryTwin`
  (`sim/materialflow/dry_plc.py`); plant PLC build `v4`.
- **Process changes A and B** (adopted by the PI on 6 December; declared in
  `docs/scenarios/S1_M1EA_PROCESS_20261207_EN.md`):
  - (A) Before every long Isaac run, a 2-order short closed-loop check (`setup/short_check_m1ea.ps1 -Step prepare`,
    then `-Step run`, about 2.2 h) must pass through the endpoint, `result.json` and every reader.
    **Note:** the short check script defaults to `-Build v3`; revision 16 is build `v4`. Declare the build used
    before the first short check.
  - (B) On a fault the driver writes `result_partial.json` (schema `plantarena.m1ea.partial_result.v1`,
    `complete: false`) and never `result.json`; readers judge criteria over the pre-fault span; the run still fails.
  - The PI did not adopt a lighter process for development runs: keep declare-before-apply for everything.
- **Wall-rate drift.** Frames slow from about 90 to 108 ms over a run. Ranked cause: per-frame witness and trace rows
  grow (about 8.4 ms of the 18 ms rise), capper pairs never retired. Proposal (a), a cached JSON splice with a
  byte-identity test against complete_v1's stored rows, is not declared yet.

## 4. Next work (choose and declare; do not ask the PI whether to start the next phase)

1. Declare drift revision (a) with its byte-identity test before any further long run.
2. Re-establish the remaining M1 items from `docs/scenarios/S1_PREREQUISITES_DECLARATION_20261203_EN.md`,
   `docs/scenarios/S1_F1_RELEASE_HOLD_20261204_EN.md` and the smoke doc's open items. complete_v2's agent wrote
   "W3b, as planned", but PROGRESS records W3b as merged on 4 December; check what is actually open (the F1
   release-hold reader gap is a candidate) before planning. Earlier open items: the capper fast path (needs a capper
   re-qualification or a declared successor pin, `matched_readback_v6.json`), regenerating the plant PLC for the S1
   plan, wiring the stop schedule into the native and robot-cycle drivers, a declared `dock_full` test variant.
3. Then milestones M2 to M4 toward gates G1, G2, G4, G5.

## 5. Working rules (unchanged, abbreviated)

- Per phase: declare, freeze, run, independent readers, report, PROGRESS, RKA note, commit, push, fast-forward main.
  Preserve every failure. A reader-only fault gets a declared reader revision and a re-read of the stored run.
- One Isaac instance at a time, only under `setup/runtime_lock.ps1`; never accept the Isaac EULA on your own.
  Gate C evidence and reader need about 90 GB RAM: run them alone.
- Never kill all Python or WSL processes; stop only your own. Never unload the shared LAN Qwen.
- Never print, commit or decrypt `runtime/online.dpapi`; the LLM key lives only in git-ignored `.env.local`.
- Public repository: scan for secrets and local user paths before every push.
- Keep every raw output in `outputs/` and in agent worktrees; older runs may be archived to the external drive,
  never deleted.
- `pytest` is not in `.venv`: `uv run --offline --with pytest python -m pytest ...`.
- RKA: project `prj_01M5315F5HGSWTYBAS18P17E7C`, whole-testbed mission `mis_01M5XGBV9AJH7JVK43CM7YFPW8`; latest notes
  `jrn_01M97ZX7Q882Q9Q242NZJ07YRV` (complete_v2) and `jrn_01M97C8F134K1C42VS9MKH56FX` (process changes).
- Reply to the PI in Simplified Chinese; docs, code and commits in English. Commit footer:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
