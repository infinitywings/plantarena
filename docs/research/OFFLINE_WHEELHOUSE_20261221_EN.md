# PlantArena Local dev6 offline installation on Windows x64

**Result on 2026-12-21.** Two fresh installations passed the package dependency check and `doctor` on Windows x64 with CPython 3.12.13, uv 0.11.15 and Node 24.22.1. The existing dev6 ZIP and wheel were unchanged. The new installer is a separate companion in [distribution/plantarena-local/offline](../../distribution/plantarena-local/offline/). The installer inside the dev6 ZIP still expects a populated uv cache.

Each installation used 25 local files and an empty scratch cache. The install command disabled indexes, dependency discovery, source builds and network access in uv. Every uv command used `--offline --no-cache --no-config --no-python-downloads`. The temporary cache directory started and ended empty. These are application-level controls. The trials did not test an OS firewall. No native simulation ran.

## Use the local files

Keep a trusted copy of the companion scripts and [wheel inventory](../../distribution/plantarena-local/offline/wheels-win-py312.json), the original extracted dev6 release, the 24 original dependency wheels, and the notice records. Python, uv and Node are separate prerequisites. Use a base installation of CPython 3.12 x64 and a trusted uv on PATH. Doctor requires Node 22 or newer. The release directory, wheel directory and destination should be separate local paths. Use a fresh destination with a writable parent and enough temporary space. The first installed environment occupied about 286 MB before further use.

The following PowerShell example uses this workstation’s local paths. For an existing wheel directory, start here. No network access or shared uv cache is needed.

~~~powershell
$python = 'C:/isaac/python312/python.exe'
$tools = 'D:/CPS/distribution/plantarena-local/offline'
$release = 'D:/CPS/outputs/plantarena_dev6_20261221/build02/release'
$local = 'D:/CPS/outputs/plantarena_offline_20261221'
$envDir = "$local/new environment"
& $python -I -B "$tools/install_offline.py" --release $release --wheels "$local/wheels" --venv $envDir
if ($LASTEXITCODE) { throw 'Installation failed' }
& "$envDir/Scripts/python.exe" -I -B -m plantarena_local doctor
~~~

Set `PLANTARENA_NODE` to the absolute path of a supported node.exe if needed. Use writable TEMP and TMP locations for testing. The WNTR warning about pkg_resources on stderr was expected. Keep the pinned setuptools release.

The installer validates the exact app, lock and all dependency names, sizes and hashes before creating the environment. Each local file URI is pinned again for uv with `--require-hashes`. It then runs `uv pip check`, compares all installed names and versions with the 25 expected entries and checks the base interpreter. The installer rejects an existing target. Its JSON report includes paths, hashes, commands and installed versions.

## One-time acquisition and notices

Only the person preparing the local wheel directory needs this step. The 24 dependency wheels total **90,753,067 bytes**. Ten are CPython 3.12 win_amd64 builds and fourteen are universal. The local pip cache yielded no matching complete files. Existing uv metadata supplied filenames, sizes and SHA-256 digests before any download. We exported these with the following command, selecting the native Windows fonttools wheel when uv also listed a pure-Python alternative.

~~~powershell
uv pip compile --offline --no-config --python $python --generate-hashes --only-binary :all: --python-platform windows --python-version 3.12 "$release/requirements-win-py312.lock" --output-file "$local/pylock.toml"
~~~

The inventory is already included, so the metadata export is optional. On a connected preparation machine the following separate command downloads only the pinned files from files.pythonhosted.org over HTTPS. It rejects redirects, verifies each file before writing it and rechecks existing files. Use an empty dedicated directory or resume a partial set of exact wheels. No installed package or extracted uv archive was repacked.

~~~powershell
& $python -I -B "$tools/fetch.py" "$local/wheels"
if ($LASTEXITCODE) { throw 'Wheel acquisition failed' }
& $python -I -B "$tools/notices.py" --release $release --wheels "$local/wheels" --output "$local/new notices"
~~~

The second command reads the wheels locally. It indexes and preserves license, copyright, notice and author files identified by filename and top-level metadata. The successful inventory contains 54 records across all 24 wheels. The original archives retain their embedded files. The combined text includes vendored notices from setuptools and native-library notices from NumPy and SciPy. WNTR's LICENSE.md includes its Revised BSD notice and EPANET terms referring to an external author list. The Windows WNTR wheel lacks a separate EPANET AUTHORS file. The inventory is a record of the supplied texts. Redistribution and any missing upstream notices need separate review. The trial kept all binaries and notice material private in ignored outputs. No private files were uploaded.

## Trusted digests

Compare these SHA-256 values with a trusted release record. The inventory digest uses UTF-8 JSON with sorted keys, compact separators and no final newline. Individual upstream URLs, byte sizes and SHA-256 values are in the inventory.

| Input | SHA-256 |
| --- | --- |
| PlantArena-Local-dev6.zip | `bcdd69e4241c8bbb5dc07282b0d71af15968a5c75172a41655d020d2ab7ca23a` |
| plantarena_local-0.1.0.dev6-py3-none-any.whl | `775bb1ea6260be398618a63300b799c7beef85ae3f1e8719567a9e899b970ffd` |
| requirements-win-py312.lock | `c37ed8660f864a0c6d8ddedb49dfe103c6422300a2ab5994fcef29d0f7772cf5` |
| Canonical inventory | `146447110d7bbbc972143711c30c00071caf415bf6afb3d5c6a31ac27a2307f1` |
| WNTR 1.3.2 Windows wheel | `37e398fbf46d07c1e0e032fb29e37d6020bd9ccb7fc36fd6b086f627cf1eae99` |
| EPANET engine reported by doctor | `87fd7456a0b3ada99938e3e581b487248d9312f87a0e00eef56575169159e01d` |

## Verification

Run the [tests](../../tests/test_offline_deps.py) from the checkout root. With the three variables below, they cover the fresh local-only installation, the refusal to replace an existing environment, doctor, notice discovery, inventory tampering, missing, extra or altered wheels and the offline flags. Without the variables the Windows integration case is skipped.

~~~powershell
$env:PLANTARENA_OFFLINE_RELEASE = $release
$env:PLANTARENA_OFFLINE_WHEELS = "$local/wheels"
$env:PLANTARENA_OFFLINE_TEST = "$local/new test"
& $python -I -B tests/test_offline_deps.py -v
~~~

All six tests passed. Evidence under `outputs/plantarena_offline_20261221` includes `pylock.toml`, `fetch.stdout`, `trial 01/install.json`, `trial 01/doctor.json`, the repeated test in `trial 02`, and `test.stderr`. The completed notice index and text are in `notices-02`. The earlier partial notice scan stopped on nested setuptools metadata and was retained separately. Doctor reported dev6, 39 package assets and the pinned engine. Installation and inventory checks provide no physical validation of the water model.
