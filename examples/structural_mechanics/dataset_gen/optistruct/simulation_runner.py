"""OptiStruct SMP simulation adapter (including Windows .bat via WSL)."""
import os
from simulation_core import executable_path, build_stage, base_environment
from simulation_core import has_marker


def configure(args):
    exe = executable_path(args.executable or os.environ.get("OPTISTRUCT_EXECUTABLE") or "optistruct")
    return exe, base_environment(args.cpus)


def plan(run_dir, input_file, args, config):
    exe, env = config
    stage = build_stage("solver", exe, (input_file.name, "-nt", str(args.cpus)), run_dir)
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
