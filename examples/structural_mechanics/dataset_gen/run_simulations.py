#!/usr/bin/env python3
"""Run generated FE cases with a common CLI and solver-specific adapters."""
import argparse
import concurrent.futures
import importlib
import json
from pathlib import Path
import re
import shlex
import shutil
import time

from generate_dataset import optional_value, boolean_value, write_atomic, json_bytes
from simulation_core import snapshot, fresh_files, input_hashes, run_stage

ROOT = Path(__file__).resolve().parent


def positive_int(value, default, name):
    value = optional_value(value)
    if value is None:
        return default
    try:
        result = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if result < 1:
        raise ValueError(f"{name} must be a positive integer")
    return result


def parse_arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    solvers = sorted(d.name for d in ROOT.iterdir() if d.is_dir()
                     and (d/"simulation_runner.py").is_file()
                     and (d/"keyword_parser.py").is_file())
    p.add_argument("--solver", required=True, choices=solvers)
    p.add_argument("--dataset", required=True, help="Directory containing Run folders")
    for name in ("executable", "input-file", "cpus", "parallel-jobs", "only",
                 "radioss-root", "starter-executable", "engine-executable", "memory", "scratch-dir"):
        p.add_argument("--"+name, nargs="?", const="")
    for name in ("dry-run", "rerun"):
        p.add_argument("--"+name, nargs="?", const=True, default=False, type=boolean_value)
    p.add_argument("--stream-output", nargs="?", const=True, default=True,
                   type=lambda value: True if not value.strip() else boolean_value(value))
    args = p.parse_args(argv)
    if optional_value(args.dataset) is None:
        p.error("--dataset must be a nonempty path")
    args.dataset = Path(args.dataset).expanduser().resolve()
    if not args.dataset.is_dir():
        p.error(f"Dataset directory not found: {args.dataset}")
    for name in ("executable", "input_file", "only", "radioss_root",
                 "starter_executable", "engine_executable", "memory", "scratch_dir"):
        setattr(args, name, optional_value(getattr(args, name)))
    args.cpus = positive_int(args.cpus, 8, "--cpus")
    args.parallel_jobs = positive_int(args.parallel_jobs, 1, "--parallel-jobs")
    if args.scratch_dir is not None and args.solver != "optistruct":
        p.error("--scratch-dir is only supported for OptiStruct")
    if args.memory is not None:
        if args.solver != "lsdyna":
            p.error("--memory is only supported for LS-DYNA")
        if not re.fullmatch(r"[1-9]\d*[kKmMgG]?", args.memory):
            p.error("--memory must be a positive LS-DYNA memory value, e.g. 7m")
    if args.solver != "radioss" and any((args.radioss_root, args.starter_executable, args.engine_executable)):
        p.error("Radioss-specific executable options require --solver radioss")
    if args.input_file and (Path(args.input_file).name != args.input_file
                            or "\\" in args.input_file):
        p.error("--input-file must be a filename inside each Run folder")
    return args


def discover_runs(dataset, only=None):
    runs = [p for p in dataset.iterdir() if p.is_dir() and not p.is_symlink()
            and re.fullmatch(r"Run\d+", p.name, re.I)]
    runs.sort(key=lambda p: (int(p.name[3:]), p.name))
    if only:
        runs = [p for p in runs if p.name.lower() == only.lower()]
    if not runs:
        raise ValueError(f"No matching Run folders in {dataset} (only={only})")
    if len({p.name.lower() for p in runs}) != len(runs):
        raise ValueError("Ambiguous Run folder names")
    return runs


def discover_input(run_dir, suffix, explicit=None):
    if explicit:
        path = run_dir / explicit
        if not path.is_file() or not path.name.lower().endswith(suffix.lower()):
            raise ValueError(f"Invalid input file for solver: {path} (expected *{suffix})")
        return path
    matches = sorted(p for p in run_dir.iterdir()
                     if p.is_file() and p.name.lower().endswith(suffix.lower()))
    if len(matches) != 1:
        raise ValueError(f"{run_dir}: expected one *{suffix} input, found "
                         f"{len(matches)}: {[p.name for p in matches]}; use --input-file")
    return matches[0]


def successful_status(run_dir, solver, hashes):
    path = run_dir/"solver_status.json"
    if not path.is_file():
        return False
    try:
        status = json.loads(path.read_text())
        results = status.get("result_files") or []
        return (status.get("success") is True and status.get("solver") == solver
                and status.get("input_hashes") == hashes and bool(results)
                and all(isinstance(n,str) and Path(n).name == n
                        and (run_dir/n).is_file() and (run_dir/n).stat().st_size > 0
                        for n in results))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def prepare_cases(args, adapter, suffix, config):
    """Validate every selected case before launching any simulation."""
    cases = []
    for run_dir in discover_runs(args.dataset, args.only):
        input_file = discover_input(run_dir, suffix, args.input_file)
        inputs, stages, env = adapter.plan(run_dir, input_file, args, config)
        hashes = input_hashes(inputs)
        skip = not args.rerun and successful_status(run_dir, args.solver, hashes)
        cases.append((run_dir, input_file, inputs, stages, env, hashes, skip))
    return cases


def run_case(case, args, adapter):
    run_dir, input_file, inputs, stages, env, hashes, skip = case
    if skip:
        print("SKIP", run_dir.name, flush=True)
        return True
    status_path = run_dir/"solver_status.json"
    lock = run_dir/".simulation_running"
    try:
        with lock.open("x") as f:
            f.write("Simulation in progress\n")
    except FileExistsError:
        print(f"FAILED {run_dir.name}: another run or stale lock: {lock}", flush=True)
        return False
    start = time.monotonic()
    codes = {}
    status = {"run_id":run_dir.name, "solver":args.solver,
              "input_file":input_file.name, "input_hashes":hashes,
              "commands":{s.name:list(s.command) for s in stages},
              "cpus":args.cpus, "success":False}
    try:
        # Invalidate a previous success record before starting a new attempt.
        write_atomic(status_path,json_bytes(dict(status,state="running")))
        if input_hashes(inputs) != hashes:
            raise ValueError("Inputs changed after preflight")
        before = snapshot(run_dir)
        for stage in stages:
            print(f"[{run_dir.name}/{stage.name}] {shlex.join(stage.command)}", flush=True)
            codes[stage.name] = run_stage(stage,run_dir,env,args.stream_output)
            if codes[stage.name] != 0:
                break
        fresh = fresh_files(run_dir,before)
        status.update(adapter.assess(run_dir,input_file,fresh,codes))
        if input_hashes(inputs) != hashes:
            status["success"] = False
            status["error"] = "Solver changed an input file"
        if status["success"]:
            for stage in stages:
                if stage.scratch_dir is not None:
                    try:
                        shutil.rmtree(stage.scratch_dir)
                    except OSError as exc:
                        print(f"WARNING {run_dir.name}: scratch cleanup failed: {exc}", flush=True)
    except Exception as exc:
        status["success"] = False
        status["error"] = str(exc)
        print(f"FAILED {run_dir.name}: {exc}", flush=True)
    finally:
        status.update(state="finished", returncodes=codes,
                      returncode=next((c for c in codes.values() if c != 0),
                                      list(codes.values())[-1] if codes else None),
                      elapsed_seconds=round(time.monotonic()-start,3))
        status.setdefault("normal_termination",False)
        status.setdefault("result_files",[])
        try:
            write_atomic(status_path,json_bytes(status))
        finally:
            lock.unlink(missing_ok=True)
    print("OK" if status["success"] else "FAILED",run_dir.name,flush=True)
    return status["success"]


def main(argv=None):
    args = parse_arguments(argv)
    adapter = importlib.import_module(f"{args.solver}.simulation_runner")
    parser = importlib.import_module(f"{args.solver}.keyword_parser")
    config = adapter.configure(args)
    cases = prepare_cases(args,adapter,parser.TEMPLATE_SUFFIX,config)
    print(f"Solver: {args.solver}; dataset: {args.dataset}")
    print(f"Cases: {len(cases)}; cpus/job: {args.cpus}; parallel jobs: {args.parallel_jobs}")
    print(f"Dry-run: {args.dry_run}; rerun: {args.rerun}")
    if args.dry_run:
        for run_dir, _, _, stages, _, _, skip in cases:
            print(f"{run_dir.name} ({'SKIP existing success' if skip else 'RUN'})")
            for stage in stages:
                print(f"  {stage.name}: {shlex.join(stage.command)}; cwd={stage.cwd}")
        print("Dry run successful; no solver launched or files written.")
        return
    failures = []
    if args.parallel_jobs == 1:
        for case in cases:
            if not run_case(case,args,adapter):
                failures.append(case[0].name)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel_jobs) as pool:
            futures = {pool.submit(run_case,case,args,adapter):case[0].name for case in cases}
            for future in concurrent.futures.as_completed(futures):
                try:
                    if not future.result():
                        failures.append(futures[future])
                except Exception as exc:
                    failures.append(futures[future])
                    print(f"FAILED {futures[future]}: {exc}",flush=True)
    if failures:
        raise SystemExit("Failed: "+", ".join(sorted(failures)))
    print(f"Completed/verified {len(cases)} cases.")


if __name__ == "__main__":
    main()
