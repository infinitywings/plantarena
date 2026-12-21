"""Build pinned official OpenPLC + the plant IEC program (phase C1: dry line + wet line, two Modbus plugins); execute inside CPS WSL.

Same pinned runtime/compiler and link steps as setup/build_native_plc.py, for plc/robot_cell.

The application library and I/O adapter are written to a separate run directory.
The official runtime source is never patched. Fetches are separate, explicit.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PIN = "8d69d935a7915bef9b67bbea46cf87c68d112246"
PYTHON = Path("/opt/cps-modelica/python/cpython-3.13.13-linux-x86_64-gnu")

def run(*args, env=None):
    subprocess.run([str(x) for x in args], check=True, cwd=ROOT, env=env)

def build(out: Path, source_dir: str = "plc/plant"):
    upstream = ROOT / "external/openplc-runtime"
    actual = subprocess.check_output(["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True).strip()
    if actual != PIN:
        raise RuntimeError(f"OpenPLC revision mismatch: {actual}")
    # Windows checks this checkout out with CRLF; compare through the same
    # normalization in WSL, without changing either Git configuration.
    if subprocess.check_output(["git", "-c", "core.autocrlf=true", "-C", str(upstream), "diff", "--name-only"], text=True).strip():
        raise RuntimeError("Official runtime has local source modifications")
    compiler_root = ROOT / "external/strucpp"
    env = os.environ | {"PKG_CONFIG_PATH": str(PYTHON / "lib/pkgconfig"), "LIBRARY_PATH": str(PYTHON / "lib")}
    if not (upstream / "build/plc_main").exists():
        run("cmake", "-S", upstream, "-B", upstream / "build", "-DCMAKE_EXE_LINKER_FLAGS=", env=env)
        run("cmake", "--build", upstream / "build", "-j", "4", env=env)
    out.mkdir(parents=True, exist_ok=True)
    gen, binaries = out / "generated", out / "build"
    gen.mkdir(exist_ok=True); binaries.mkdir(exist_ok=True)
    source = ROOT / source_dir / "PlantControl.st"  # C2: plc/plant_c2
    compilation = json.loads((gen / "compile_receipt.json").read_text())
    if compilation['source_sha256'] != hashlib.sha256(source.read_bytes()).hexdigest():
        raise RuntimeError('Generated ST code is stale; run setup/compile_plant_plc.mjs first')
    retain = []
    if source_dir == "plc/plant_c3":
        # C3: the official build's retain capability probe (-fsyntax-only); the shim's retain exports only if it passes.
        run("g++", "-fsyntax-only", "-std=c++17", "-I", gen, "-I", compiler_root / "src/runtime/include",
            upstream / "core/strucpp_runtime/retain_probe.cpp")
        retain = ["-DSTRUCPP_SHIM_HAS_RETAIN"]
    run("g++", "-shared", "-Wl,--no-undefined", "-fPIC", "-std=c++17", "-O1", "-DSTRUCPP_THREADED", *retain, "-fno-gnu-unique",
        "-I", gen, "-I", compiler_root / "src/runtime/include",
        *sorted(gen.glob("*.cpp")), upstream / "core/strucpp_runtime/runtime_v4_entry.cpp",
        "-lpthread", "-lrt", "-o", binaries / "libplc_plant.so")
    common = ["-shared", "-fPIC", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread", "-I", upstream / "core/src/drivers"]
    # S1 W5: N_IW 574 -> 576, N_QW 366 -> 372 (appended planned-stop words IW574..575, QW366..371)
    dry = {"N_IW": 576, "N_IL": 132, "N_QW": 372, "N_QL": 162, "IW_OFF": 0, "IL_OFF": 0, "QW_OFF": 0, "QL_OFF": 0,
           "PORT_DEFAULT": 15205, "PORT_ENV": '"CPS_PLC_PORT"', "IO_TAG": '"CPS_DRY_IO"'}
    # W3b: N_QW 112 -> 118, N_QL 19 -> 21 (appended release-hold words QW511..517, QL219..220; earlier offsets unchanged)
    # S1 W5: N_QW 118 -> 122 (appended planned-stop words QW518..521)
    wet = {"N_IW": 16, "N_IL": 23, "N_QW": 122, "N_QL": 21, "IW_OFF": 600, "IL_OFF": 200, "QW_OFF": 400, "QL_OFF": 200,
           "QW_BASE": 256, "QL_BASE": 512, "PORT_DEFAULT": 15206, "PORT_ENV": '"CPS_WET_PORT"', "IO_TAG": '"CPS_WET_IO"'}
    for name, macros in (("cps_modbus.so", dry), ("cps_wet.so", wet)):
        run("gcc", *common, *[f"-D{k}={v}" for k, v in macros.items()], ROOT / "plc/plant/modbus_io.c", "-o", binaries / name)
    (out / "plugins.conf").write_text("cps_modbus,./build/cps_modbus.so,1,1,./io.conf,\ncps_wet,./build/cps_wet.so,1,1,./io.conf,\n")
    extra = [ROOT / "setup/gen_plant_c2_plc.py"] if source_dir != "plc/plant" else []
    if source_dir == "plc/plant_c3":  # C3: the C2 program with its variables retained
        extra.append(ROOT / "setup/gen_plant_c3_plc.py")
    if Path(source_dir).name == "plant_gc":  # also the isolated Gate C source in a campaign directory
        extra += [ROOT / "setup/gen_plant_gc_plc.py", ROOT / "configs/design/robot_packaging_native_line_dual_v1.json",
                  ROOT / "sim/materialflow/release_hold.py"]
    files = [*extra, source, ROOT / "plc/plant/modbus_io.c", upstream / "build/plc_main",
             binaries / "libplc_plant.so", binaries / "cps_modbus.so", binaries / "cps_wet.so", gen / 'compile_receipt.json', ROOT / source_dir / 'plan_constants.json', ROOT / 'plc/wet_line/WetLineControl.st', ROOT / 'setup/gen_plant_plc.py',
             ROOT / 'plc/robot_cell/RobotCellControl.st.in', ROOT / 'plc/dry_line/Stations.st.in', ROOT / 'plc/dry_line/Transport.st.in',
             ROOT / 'plc/dry_line/Outbound.st.in', ROOT / 'plc/dry_line/DryLineProgram.st.in', ROOT / 'setup/gen_dry_plc.py',
             ROOT / 'setup/gen_cell_plc.py', ROOT / 'sim/materialflow/cell_plc.py', ROOT / 'sim/materialflow/dry_io.py',
             ROOT / 'sim/materialflow/planned_stop.py']  # S1 W5: imported by the generators
    receipt = {"runtime_revision": PIN, "compiler_version": "0.7.0", "compiler_revision": compilation['compiler_revision'], "retain_shim": bool(retain), "files": [
        {"path": str(p.relative_to(ROOT)), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
        for p in files]}
    (out / "build_receipt.json").write_text(json.dumps(receipt, indent=2))
    print(json.dumps({"built": str(out), "runtime": str(upstream / "build/plc_main")}))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-dir", default="plc/plant", help="plc/plant (C1), plc/plant_c2 (C2), plc/plant_c3 (C3 record) or plc/plant_gc (gate C)")
    a = parser.parse_args()
    build(a.output.resolve(), a.source_dir)
