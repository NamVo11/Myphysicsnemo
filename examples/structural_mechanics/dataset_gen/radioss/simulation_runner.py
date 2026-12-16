"""Native OpenRadioss/OpenCourant Starter -> Engine simulation adapter."""
import os
from pathlib import Path
import re

from simulation_core import executable_path, build_stage, base_environment, has_marker


def configure(args):
    root_value = args.radioss_root or os.environ.get("OPENRADIOSS_ROOT") or os.environ.get("OPENRADIOSS_PATH")
    root = Path(root_value).expanduser().resolve() if root_value else None
    if root is not None and not root.is_dir():
        raise FileNotFoundError(f"OpenRadioss root not found: {root}")
    starter_value = args.starter_executable or args.executable
    engine_value = args.engine_executable
    if not args.radioss_root:
        starter_value = starter_value or os.environ.get("RADIOSS_STARTER_EXECUTABLE")
        engine_value = engine_value or os.environ.get("RADIOSS_ENGINE_EXECUTABLE")
    starter = executable_path(starter_value or (str(root/"exec/starter_linux64_gf") if root else "starter_linux64_gf"))
    engine = executable_path(engine_value or (str(root/"exec/engine_linux64_gf") if root else str(starter.parent/"engine_linux64_gf")))
    root = root or starter.parent.parent
    env = base_environment(args.cpus)
    env.update(OPENRADIOSS_PATH=str(root), RAD_CFG_PATH=str(root/"hm_cfg_files"),
               RAD_H3D_PATH=str(root/"extlib/h3d/lib/linux64"))
    env.setdefault("OMP_STACKSIZE", "400m")
    libs = [str(root/"extlib/hm_reader/linux64"), str(root/"extlib/h3d/lib/linux64")]
    env["LD_LIBRARY_PATH"] = os.pathsep.join(libs + ([env["LD_LIBRARY_PATH"]] if env.get("LD_LIBRARY_PATH") else []))
    return starter, engine, env


def plan(run_dir, input_file, args, config):
    starter, engine, env = config
    base = input_file.name[:-len("_0000.rad")]
    expected = (base + "_0001.rad").lower()
    matches = [p for p in run_dir.iterdir() if p.is_file() and p.name.lower() == expected]
    if len(matches) != 1:
        raise ValueError(f"{run_dir}: expected matching Engine input {base}_0001.rad")
    engine_file = matches[0]
    stages = [
        build_stage("starter", starter, ("-i", input_file.name, "-nt", str(args.cpus)), run_dir),
        build_stage("engine", engine, ("-i", engine_file.name), run_dir),
    ]
    return [input_file, engine_file], stages, env


def assess(run_dir, input_file, fresh, returncodes):
    base = input_file.name[:-len("_0000.rad")]
    reports = {n for n in fresh if n.lower() == (base+"_0001.out").lower()}
    normal = has_marker(run_dir, reports, r"\bnormal\s+termination\b")
    results = sorted(n for n in fresh if re.fullmatch(re.escape(base)+r"(?:A\d+|T\d+|.*\.h3d|.*\.th|.*\.sta)", n, re.I))
    return {"normal_termination": normal, "result_files": results,
            "success": returncodes == {"starter": 0, "engine": 0} and normal and bool(results)}
