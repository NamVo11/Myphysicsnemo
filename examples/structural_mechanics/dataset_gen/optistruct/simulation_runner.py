"""OptiStruct SMP simulation adapter (including Windows .bat via WSL)."""
import os
from dataclasses import replace
from pathlib import Path, PureWindowsPath
import re
import uuid
from simulation_core import executable_path, build_stage, base_environment
from simulation_core import has_marker, wslpath

DEFAULT_WINDOWS_SCRATCH = r"D:\optistruct_temp"


def configure(args):
    exe = executable_path(args.executable or os.environ.get("OPTISTRUCT_EXECUTABLE") or "optistruct")
    windows = exe.suffix.lower() in (".bat", ".cmd", ".exe")
    root = args.scratch_dir or (DEFAULT_WINDOWS_SCRATCH if windows else None)
    scratch_root = None
    if root is not None:
        if windows:
            win_root = root if re.match(r"^[A-Za-z]:[\\/]", root) else wslpath(Path(root).expanduser().resolve(), "-w")
            drive = PureWindowsPath(win_root).drive
            if not re.fullmatch(r"[A-Za-z]:", drive):
                raise ValueError("OptiStruct Windows scratch must be on a local Windows drive")
            if not Path(wslpath(drive + "\\", "-u")).is_dir():
                raise FileNotFoundError(f"Windows scratch drive is not accessible: {drive}")
            scratch_root = Path(wslpath(win_root, "-u"))
        else:
            scratch_root = Path(root).expanduser().resolve()
    return exe, base_environment(args.cpus), scratch_root, windows


def plan(run_dir, input_file, args, config):
    exe, env, scratch_root, windows = config
    arguments = (input_file.name, "-nt", str(args.cpus))
    scratch_dir = None
    if scratch_root is not None:
        # Unique per attempt, even for different datasets with identical Run IDs.
        scratch_dir = scratch_root / f"{run_dir.name}_{uuid.uuid4().hex}"
        scratch_arg = wslpath(scratch_dir, "-w") if windows else str(scratch_dir)
        arguments += ("-tmpdir", scratch_arg)
    stage = build_stage("solver", exe, arguments, run_dir)
    stage = replace(stage, scratch_dir=scratch_dir,
                    report_path=run_dir / input_file.with_suffix(".out").name)
    return [input_file], [stage], env


def assess(run_dir, input_file, fresh, returncodes):
    stem = input_file.stem.lower()
    reports = {n for n in fresh if n.lower().startswith(stem) and n.lower().endswith(".out")}
    normal = has_marker(run_dir, reports, r"\b(?:analysis\s+complete(?:d)?|normal\s+termination|job\s+completed\s+successfully)\b")
    extensions = (".h3d", ".op2", ".pch", ".res", ".disp", ".stress", ".strs", ".stat", ".mvw", ".odb", ".h5")
    results = sorted(n for n in fresh if n.lower().startswith(stem)
                     and n.lower().endswith(extensions))
    # Require a fresh report and a result artifact, not just launcher return code.
    return {"normal_termination": normal, "result_files": results,
            "success": returncodes == {"solver": 0} and normal and bool(results)}
