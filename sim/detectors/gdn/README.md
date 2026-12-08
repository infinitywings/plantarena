# GDN detector (port of d-ailin/GDN to torch 2.x / PyG 2.x)

GDN (Graph Deviation Network) comes from Deng & Hooi, *Graph Neural Network-Based Anomaly Detection in
Multivariate Time Series*, AAAI 2021. It is the first detector of the CPS anomaly-detection benchmark.

- Upstream: https://github.com/d-ailin/GDN, commit `9853899da860682669a134e4af315d036aab4eca`
  (2021-11-21). MIT licence, see `LICENSE` and `NOTICE`.
- Upstream pins Python 3.6, torch 1.5.1, CUDA 10.2 and PyG 1.5.0. CUDA 10.2 cannot run on Ampere
  (RTX 3090, sm_86), so this copy is ported to **Python 3.12.13, torch 2.14.1+cu130, torch-geometric 2.8.1**
  on Windows 11. Model, hyperparameters, training loop, scoring and metrics are unchanged. Every edit is
  marked `[port]` in the code and listed under [Port changes](#port-changes).
- Added for the benchmark: `adapter.py` (DataFrame API), `cli.py` (dataset-dir CLI), `run.py` (replaces
  `run.sh`), `msl_sweep.py` (seed/device sweep).

## Environment

The env and data live outside OneDrive. The torch wheels are about 3 GB.

```powershell
# uv on this machine must not use uv-managed Pythons (astral-sh/uv#19622)
$env:UV_PYTHON_PREFERENCE='only-system'; $env:UV_PYTHON_DOWNLOADS='never'

# upstream clone (MSL demo data stays here: C:\cps-envs\src\GDN\data\msl)
git clone https://github.com/d-ailin/GDN C:\cps-envs\src\GDN
git -C C:\cps-envs\src\GDN checkout 9853899da860682669a134e4af315d036aab4eca

# env: torch from the CUDA 13.0 index, everything else from PyPI (pure-Python PyG; no torch_scatter etc.)
uv venv C:\cps-envs\gdn --python C:\isaac\python312\python.exe
uv pip install --python C:\cps-envs\gdn\Scripts\python.exe torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
uv pip install --python C:\cps-envs\gdn\Scripts\python.exe torch-geometric==2.8.1 numpy==2.5.4 pandas==3.0.6 scikit-learn==1.9.1 scipy==1.18.1 matplotlib==3.11.2 pytz==2026.5

# check: expect "2.14.1+cu130 True NVIDIA GeForce RTX 3090 2.8.1"
C:\cps-envs\gdn\Scripts\python.exe -W ignore -c "import torch, torch_geometric; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0), torch_geometric.__version__)"
```

These commands were re-run into a throwaway env on 2026-10-15 and gave an identical freeze.
`requirements.txt` lists the direct pins and `requirements-lock.txt` the full freeze. The NVIDIA driver was
616.92 (CUDA 13).

Importing torch_geometric 2.8.1 prints a harmless `FutureWarning: torch.jit.script is deprecated`.

## Run the MSL demo (upstream `run.sh` equivalent)

```powershell
$py = 'C:\cps-envs\gdn\Scripts\python.exe'
$gdn = 'D:\CPS\sim\detectors\gdn'   # <checkout>\sim\detectors\gdn
& $py $gdn\run.py 0   msl --data-dir C:\cps-envs\src\GDN\data\msl      # GPU 0 (sets CUDA_VISIBLE_DEVICES)
& $py $gdn\run.py cpu msl --data-dir C:\cps-envs\src\GDN\data\msl      # CPU
& $py $gdn\run.py 0   msl --data-dir C:\cps-envs\src\GDN\data\msl -deterministic   # bitwise-repeatable
```

`run.py` uses run.sh's defaults: seed 5, batch 32, slide_win 5, slide_stride 1, dim 64, out_layer_num 1,
out_layer_inter_dim 128, topk 5, val_ratio 0.2, decay 0, 30 epochs, report best. Extra flags pass through to
`main.py` and override the defaults, e.g. `-epoch 5`. You can also set `$env:GDN_DATA_ROOT` instead of
`--data-dir`.

Outputs go to `pretrained/<dataset>/best_<date>.pt` and `results/<dataset>/<date>.json` in this folder. Both
are gitignored. The JSON holds both metric variants, epochs, times, peak GPU memory and the config.

## Custom datasets (benchmark use)

The layout is upstream's: one folder with `list.txt` (one feature name per line, which also sets the node
order), `train.csv` (normal data) and `test.csv`. The first CSV column is the index (timestamp). `test.csv`
needs an `attack` column (0/1) to compute metrics. Extra columns are ignored.

```powershell
# train on train.csv, score test.csv -> model.pt, scores.csv, metrics.json
& $py $gdn\cli.py fit-eval --data-dir D:\data\twotank_v1 --out C:\cps-envs\runs\gdn\twotank_v1 --scale minmax --device cuda --deterministic
# score any CSV with a saved model (adds metrics if it has 'attack')
& $py $gdn\cli.py score --model C:\cps-envs\runs\gdn\twotank_v1\model.pt --csv D:\data\twotank_v1\attack3.csv --out C:\cps-envs\runs\gdn\attack3_scores.csv --normalize val
```

The hyperparameter flags have the same names as in main.py (`--epoch --batch --slide-win --topk --dim --seed ...`)
and default to run.sh. Other options:

- `--per-feature` adds the per-sensor error scores, GDN's localisation signal.
- `--normalize upstream|val` sets how the errors are normalised (see below).

`scores.csv` has `gdn_score`, `gdn_alarm` (score > validation threshold) and `attack`. The first
`slide_win` rows have no forecast and are left empty.

Python API (`adapter.py`; the folder must be importable, e.g. `sys.path.insert(0, <this folder>)`):

```python
import adapter as gdn
train_df, test_df, features = gdn.load_dataset_dir(r'C:\cps-envs\src\GDN\data\msl')
det = gdn.fit(train_df, features, device='cuda', deterministic=True)   # hparams = run.sh defaults
s = gdn.score(det, test_df)                  # pd.Series per timestep (NaN for the first slide_win rows)
e = gdn.score_per_feature(det, test_df)      # DataFrame, one column per sensor
y = gdn.predict(det, test_df)                # 0/1, threshold = det.threshold (max validation score)
m = gdn.evaluate(det, test_df)               # upstream 'best' and 'val' P/R/F1/AUC + trivial baseline
gdn.save(det, 'model.pt'); det = gdn.load('model.pt', device='cpu')
```

- **Scaling.** Upstream expects pre-scaled data. Its SWaT/WADI scripts min-max scale with train
  statistics, and raw units give NaN losses (upstream issue #8). MSL is already scaled. For raw-unit
  telemetry such as the two-tank station, pass `scale='minmax'` / `--scale minmax`. The scaler is stored in
  the model file.
- **Normalisation.** Upstream (`normalize='upstream'`, the default) normalises each sensor's error with the
  median and IQR of the data being scored. That is transductive: the score at time t depends on the whole
  test file. `normalize='val'` uses the validation split's median and IQR instead, so scores are causal. Use
  it for online and attacker-in-the-loop work. The threshold is upstream's in both modes: the max smoothed
  validation score.
- **Reproducibility.** With the same seed and `deterministic=True`, `fit` reproduces `main.py -deterministic`
  exactly (same losses and metrics to the last digit, checked on MSL).

## Results: MSL demo

The MSL "demo" in the upstream repo is a toy: 27 channels, 1565 train steps and 2049 test steps. The
upstream author says it only checks that the environment runs and is not an official MSL evaluation
(issues #15, #82). **78.3 % of the scored test steps are labelled attack**, so predicting "all anomalous"
already scores F1 = 0.878. The upstream "best" F1 searches the threshold on the test labels and lands
exactly there. The paper reports SWaT and WADI only, and the repo has no MSL numbers. The only upstream
reference is issue #15: a user on the original stack got "F1 about 0.88-0.90 after multiple runs", and the
same with random data.

Upstream defaults (`run.py`, seed 5, upstream non-deterministic mode), RTX 3090 and CPU:

| run | epochs | train time | peak GPU mem¹ | best F1 / P / R | val-thr F1 / P / R | AUC |
|---|---|---|---|---|---|---|
| GPU, run 1 | 30/30 | 15.6 s (17.8 s total) | 31.0 MB | 0.878 / 0.784 / 0.998 | 0.308 / 1.000 / 0.182 | 0.631 |
| GPU, run 2 (same seed) | 30/30 | 15.4 s | 31.0 MB | 0.881 / 0.790 / 0.994 | 0.309 / 0.990 / 0.183 | 0.567 |
| CPU, run 1 | 30/30 | 11.5 s | – | 0.882 / 0.796 / 0.988 | 0.265 / 1.000 / 0.153 | 0.651 |
| CPU, run 2 (same seed) | 30/30 | 11.6 s | – | 0.879 / 0.791 / 0.986 | 0.254 / 1.000 / 0.146 | 0.643 |
| GPU `-deterministic` | 30/30 | 23.3 s | 85.9 MB | 0.878 / 0.784 / 0.999 | 0.208 / 1.000 / 0.116 | 0.568 |

¹ `torch.cuda.max_memory_allocated`. The CUDA context adds a few hundred MB per process.

Seeds 0-5, `deterministic=True`, via `msl_sweep.py`. Values are mean ± std over 6 seeds:

| device | best F1 (P / R) | val-thr F1 (P / R) | AUC | val-thr F1, `normalize='val'` (P / R) | AUC, `'val'` | train time |
|---|---|---|---|---|---|---|
| RTX 3090 | 0.885 ± 0.005 (0.798 / 0.992) | 0.244 ± 0.026 (0.999 / 0.140) | 0.595 ± 0.045 | 0.802 ± 0.063 (0.933 / 0.727) | 0.870 ± 0.015 | 22.6 s |
| CPU | 0.881 ± 0.003 (0.790 / 0.996) | 0.277 ± 0.042 (0.980 / 0.162) | 0.600 ± 0.043 | 0.840 ± 0.027 (0.886 / 0.819) | 0.855 ± 0.052 | 12.3 s |

Early stopping (15 epochs without a val-loss gain) fired once per device (seed 3). Every other run used
all 30 epochs.

**Parity.**

- One trained model scored on CPU and on CUDA gives per-sensor scores within 2.6e-4 and identical
  P/R/F1/AUC.
- Training on CPU and on GPU from the same seed is not bitwise equal, because dropout draws from different
  RNG streams on each device. The two seed distributions agree within their spread.
- In the default mode, GPU scatter atomics and multi-threaded CPU reductions make repeated runs differ.
  `-deterministic` and single-thread CPU runs repeat bitwise.

**Reading it.**

- The port matches the only upstream reference: best F1 0.878-0.891 against "0.88-0.90" in issue #15.
- On this toy split the best-F1 number is meaningless (trivial baseline 0.878). The val-threshold F1 under
  upstream normalisation is low (about 0.25) because the test set is mostly anomalous: normalising errors
  by the test file's own median and IQR hides them.
- With validation statistics (`normalize='val'`), AUC rises to about 0.86 and val-threshold F1 to about
  0.80.
- The GPU is slower than the CPU here. The model is tiny (27 nodes, batch 32), so time goes to kernel
  launches. Time scales with the number of batches: about 13 ms per training step on the 3090, so 30
  epochs over one day of 1 Hz data (about 2.7k steps per epoch) take about 15-20 min.

## Port changes

Every change is marked `[port]` in the code. Model math and hyperparameters are untouched.

`models/graph_layer.py`
1. `MessagePassing.__init__` gets `node_dim=0` via `kwargs.setdefault`. PyG 1.5 defaulted to 0 and PyG 2.x
   to -2, which would aggregate the `[E, heads, C]` messages over the heads axis.
2. `message()` gains `index, ptr` and calls `softmax(alpha, index, ptr, size_i)`. The PyG 2.x signature is
   `softmax(src, index, ptr, num_nodes)`. Upstream passed `size_i` as the 3rd positional argument (once
   `num_nodes`, now `ptr`), which crashes: `AttributeError: 'int' object has no attribute 'dim'` (upstream
   issue #10). `index` is `edge_index_i`, and `ptr` is None for a dense `edge_index`. The PyG 2.x softmax
   matches PyG 1.5 numerically: max-shift, exp, then divide by the sum + 1e-16.
3. `Parameter(torch.Tensor(...))` became `Parameter(torch.empty(...))`. Both are uninitialised and then
   filled by `glorot`/`zeros`.

`models/GDN.py`
4. Dropped `.T` on a 1-D `torch.arange`. It was a no-op and is deprecated.

`main.py`
5. New `-data_dir` option. CSVs and `list.txt` are read from it, default `./data/<dataset>`.
6. `run()` uses `self.train_config`. It used to read the module-global `train_config`, which only exists
   when main.py runs as a script.
7. `torch.load(..., map_location=device, weights_only=True)`. torch 2.6 and later default to
   `weights_only=True`.
8. Checkpoint timestamp `'%m|%d-%H:%M:%S'` became `'%m-%d_%H-%M-%S'`, because `|` and `:` are illegal in
   Windows file names.
9. The unused `results/.../<date>.csv` path became `<date>.json` and now gets a run summary.
10. Prints both the `best` and the `val` variant (P/R/F1, plus AUC and threshold), epochs run, train and
    total time, and peak GPU memory. `get_score`/`run` return them. The `-report`-selected print is kept.
11. Opt-in `-deterministic` flag: `torch.use_deterministic_algorithms(True)` plus
    `CUBLAS_WORKSPACE_CONFIG=:4096:8`. Off by default, which is upstream behaviour.

`util/net_struct.py`
12. `get_feature_map` / `get_fc_graph_struc` / `get_prior_graph_struc` take an optional `data_dir`, and
    files open with `with`.

Repo housekeeping
13. `run.sh` became `run.py`, a Python entry point with the same defaults. `install.sh` became the
    Environment section above.
14. `.gitignore` adds `data/` and `*.pt`.
15. Upstream `README.md` was renamed `UPSTREAM_README.md`.
16. `data/` is not vendored; it stays in `C:\cps-envs\src\GDN\data`.
17. Line endings are LF, per the repo's `.gitattributes`.
18. Trailing whitespace was trimmed on edited lines.

Unchanged: `train.py`, `test.py`, `evaluate.py`, `datasets/TimeDataset.py`, `util/{data,env,iostream,preprocess,time}.py`,
`scripts/`. `torch_scatter` / `torch_sparse` are not needed with PyG 2.x.

## Known limitations

- **No real-data validation.** The MSL demo shows the port runs and behaves like upstream, not that GDN
  detects well. SWaT and WADI, the paper's datasets, must be requested from iTrust. An A/B run against the
  original torch 1.5.1 stack was not done. It would need a Python 3.6-3.8 CPU env (CUDA 10.2 does not run
  on this GPU), and uv-managed Pythons are broken on this machine.
- **Run-to-run spread is large** even at a fixed seed: val-threshold F1 ±0.03-0.06 across seeds. Report
  several seeds and use `deterministic=True` for benchmark numbers.
- **Upstream scoring is transductive** (`normalize='upstream'`), and the max-over-validation threshold
  reacts to single spikes. On a synthetic raw-unit test, boolean channels such as pump enable produced large
  forecast errors at every switch, which pushed the threshold above every attack. For the two-tank data,
  plan for discrete channels: drop them from scoring or treat them separately. Any such choice departs from
  upstream and should be labelled.
- Training windows cross the boundaries of concatenated episodes. Upstream assumes one continuous series.
  Expect about `slide_win` contaminated windows per boundary.
- The upstream code uses flat top-level module names (`util`, `models`, `datasets`, `train`, `test`).
  `adapter.py` puts this folder first on `sys.path` and refuses to load if another package already owns
  those names, such as HF `datasets` or stdlib `test` imported earlier in the same process. The device
  lives in a module global (`util/env.py`), so the adapter is not thread-safe. `deterministic=True` turns
  on a process-wide torch flag.
- `test.py` (used by main.py) grows its result tensor with repeated `torch.cat`, which is O(n²). The
  adapter concatenates once. `TimeDataset` builds windows through Python lists, which is fine for days of
  1 Hz data but slow for millions of steps.
- `topk` (the number of graph neighbours) must be smaller than the number of features.
- sklearn prints `UndefinedMetricWarning` when the validation threshold raises no alarm at all (precision is
  then reported as 0).
