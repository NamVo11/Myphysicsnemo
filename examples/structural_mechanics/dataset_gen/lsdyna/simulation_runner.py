"""LS-DYNA SMP simulation adapter."""
import os
from simulation_core import executable_path, build_stage, base_environment
from simulation_core import has_marker


def configure(args):
    exe = executable_path(args.executable or os.environ.get("LSDYNA_EXECUTABLE") or "lsdyna")
    return exe, base_environment(args.cpus)


def plan(run_dir, input_file, args, config):
    exe, env = config
    stage = build_stage("solver", exe,
                        (f"i={input_file.name}", f"ncpu={args.cpus}", "o=d3hsp", f"memory={args.memory or '7m'}"), run_dir)
    return [input_file], [stage], env


def assess(run_dir, input_file, fresh, returncodes):
    normal = has_marker(run_dir, fresh & {"d3hsp", "messag", "solver.log"},
                        r"n\s*o\s*r\s*m\s*a\s*l\s+t\s*e\s*r\s*m\s*i\s*n\s*a\s*t\s*i\s*o\s*n")
    results = sorted(n for n in fresh if n.lower().startswith("d3plot"))
    return {"normal_termination": normal, "result_files": results,
            "success": returncodes == {"solver": 0} and normal and bool(results)}
