# Created: 2026-12-18
# Purpose: Coordinate Stage 3 native FE result conversion through Curator Sources, Filter and Sink.

"""Stage 3: convert native FE result runs with PhysicsNeMo Curator."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


_ANIM = re.compile(r"^.+A\d{3,}$")


def _status(run: Path, solver: str, allow_unverified: bool) -> dict | None:
    """Reject active or known unsuccessful/stale solver results."""
    if (run / ".simulation_running").exists():
        raise RuntimeError(f"{run}: solver lock exists; confirm the run has stopped")
    path = run / "solver_status.json"
    if not path.is_file():
        print(f"WARNING {run.name}: no solver_status.json (legacy dataset)", flush=True)
        return None
    status = json.loads(path.read_text())
    if allow_unverified:
        return None
    if status.get("solver") != solver or status.get("success") is not True:
        raise RuntimeError(f"{run.name}: solver_status.json does not record a successful {solver} run")
    for name, digest in status.get("input_hashes", {}).items():
        if Path(name).name != name or not (run / name).is_file():
            raise RuntimeError(f"{run.name}: missing recorded solver input {name}")
        if hashlib.sha256((run / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"{run.name}: input {name} changed after simulation")
    for name in status.get("result_files", []):
        if Path(name).name != name or not (run / name).is_file() or not (run / name).stat().st_size:
            raise RuntimeError(f"{run.name}: missing recorded solver result {name}")
    return status


def _convert_animations(run: Path, executable: str, status: dict | None) -> None:
    """Convert native animations atomically, keeping native results intact."""
    native = sorted(p for p in run.iterdir() if p.is_file() and _ANIM.fullmatch(p.name))
    if status:
        recorded = {name for name in status.get("result_files", []) if _ANIM.fullmatch(name)}
        if recorded:
            native = [p for p in native if p.name in recorded]
    if not native:
        if not list(run.glob("*A[0-9]*.vtk")):
            raise FileNotFoundError(f"{run}: no native animation or converted VTK files")
        return
    expected = {p.name + ".vtk" for p in native}
    stale = [p.name for p in run.glob("*A[0-9]*.vtk") if p.name not in expected]
    if stale:
        raise RuntimeError(f"{run.name}: archive stale animation VTK files before conversion: {stale}")
    resolved = shutil.which(executable)
    if not resolved:
        raise FileNotFoundError(f"anim_to_vtk executable not found: {executable}")
    resolved = str(Path(resolved).resolve())
    for src in native:
        dst = run / (src.name + ".vtk")
        print(f"{run.name}: {src.name} -> {dst.name}", flush=True)
        with tempfile.NamedTemporaryFile(dir=run, prefix=".anim-", suffix=".tmp", delete=False) as fp:
            temp = Path(fp.name)
            try:
                subprocess.run([resolved, src.name], cwd=run, stdout=fp, check=True)
                fp.flush()
            except BaseException:
                temp.unlink(missing_ok=True)
                raise
        try:
            with temp.open("rb") as fp:
                if not fp.readline().lower().startswith(b"# vtk datafile"):
                    raise RuntimeError(f"Invalid VTK output from {src}")
            os.replace(temp, dst)
        finally:
            temp.unlink(missing_ok=True)


def main() -> None:
    """Run the registered Curator Source -> Filter -> Sink pipeline."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solver", choices=["lsdyna", "optistruct", "radioss"], required=True)
    parser.add_argument("--dataset", "--input", dest="dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--format", choices=["vtp", "vtu"], default="vtp")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--only", default="", help="Comma-separated Run IDs")
    parser.add_argument("--anim-to-vtk", default=os.environ.get("RADIOSS_ANIM_TO_VTK", "anim_to_vtk_linux64_gf"))
    parser.add_argument("--optistruct-strain-mode", choices=["inplane", "zero_out_of_plane"], default="inplane")
    parser.add_argument("--allow-unverified", action="store_true", help="Allow failed/stale status for diagnostic conversion")
    args = parser.parse_args()
    dataset, output = args.dataset.expanduser().resolve(), args.output.expanduser().resolve()
    if not dataset.is_dir():
        parser.error(f"Input directory does not exist: {dataset}")
    if output == dataset or output.is_relative_to(dataset):
        parser.error("Output must be outside the raw dataset directory")
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    from physicsnemo_curator.domains.mesh import (
        CellDataToPointDataFilter, D3PlotSource, MeshVTKSink, OpenRadiossSource, OptiStructSource,
    )
    from physicsnemo_curator.run import run_pipeline

    if args.solver == "radioss":
        runs = sorted(p for p in dataset.iterdir() if p.is_dir() and (
            any(_ANIM.fullmatch(q.name) for q in p.iterdir() if q.is_file()) or list(p.glob("*A[0-9]*.vtk"))
        ))
        for run in runs:
            if only and run.name not in only:
                continue
            status = _status(run, args.solver, args.allow_unverified)
            _convert_animations(run, args.anim_to_vtk, status)
        source = OpenRadiossSource(
            input_dir=str(dataset), vtk_glob="*A[0-9]*.vtk", cell_type="mixed", mechanical_fields=True,
        )
    elif args.solver == "lsdyna":
        source = D3PlotSource(input_dir=str(dataset), read_stress=True, read_strain=True, read_kinematics=True)
    else:
        source = OptiStructSource(input_dir=str(dataset), strain_mode=args.optistruct_strain_mode)

    names = [source.run_id(i) for i in range(len(source))]
    if not names:
        raise FileNotFoundError(f"No {args.solver} results under {dataset}")
    if len(set(names)) != len(names):
        raise ValueError("Run directory names must be unique")
    if only - set(names):
        raise ValueError(f"Requested runs not found: {sorted(only - set(names))}")
    indices = [i for i, name in enumerate(names) if not only or name in only]
    for i in indices:
        run = dataset / names[i]
        if not run.is_dir():
            raise ValueError(f"Expected dataset/Run directory: {run}")
        _status(run, args.solver, args.allow_unverified)
    output.mkdir(parents=True, exist_ok=True)
    sink = MeshVTKSink(output_dir=str(output), file_format=args.format, naming_template="{run_id}")
    pipeline = source.filter(CellDataToPointDataFilter()).write(sink)
    results = run_pipeline(
        pipeline, n_jobs=args.workers, backend="process_pool" if args.workers > 1 else "sequential",
        indices=indices, use_tui=False,
    )
    if len(results) != len(indices) or any(not paths for paths in results):
        raise RuntimeError("Curator did not produce one result per selected run; inspect the conversion logs")
    expected = [output / f"{names[i]}.{args.format}" for i in indices]
    if not all(p.is_file() and p.stat().st_size for p in expected):
        raise RuntimeError("One or more expected dataset files are missing")
    features = dataset / "global_features.json"
    if features.is_file():
        tmp = output / ".global_features.json.tmp"
        shutil.copyfile(features, tmp)
        os.replace(tmp, output / features.name)
    print(f"Converted {len(indices)} runs to {output}", flush=True)


if __name__ == "__main__":
    main()
