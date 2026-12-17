#!/usr/bin/env python3
"""Stop one solver family and its dataset runner, including orphan processes.

Run from WSL. Targets belong to the current user; Windows jobs are identified
by executable name, Linux jobs by /proc executable/argv. No output files are
deleted. --dry-run lists targets without sending signals.
"""
import argparse
import base64
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parent
LINUX_NAMES = {
    "radioss": re.compile(r"(?:starter|engine)_linux64(?:[_.-][a-z0-9_.-]+)?", re.I),
    "lsdyna": re.compile(r"ls[-_]?dyna(?:[_.-][a-z0-9_.-]+)?", re.I),
    "optistruct": re.compile(r"optistruct(?:[_.-][a-z0-9_.-]+)?", re.I),
}
MPI_NAMES = {"mpirun", "mpiexec", "orterun", "prterun", "prted", "orted"}


def proc_info(pid):
    folder = Path("/proc") / str(pid)
    try:
        if folder.stat().st_uid != os.getuid():
            return None
        fields = (folder / "stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        argv = [os.fsdecode(x) for x in (folder / "cmdline").read_bytes().split(b"\0") if x]
        try:
            exe = os.readlink(folder / "exe")
        except OSError:
            exe = ""
        return (int(fields[1]), fields[19], argv, exe)
    except (OSError, ValueError, IndexError):
        return None


def processes():
    return {pid: info for p in Path("/proc").iterdir() if p.name.isdigit()
            and (pid := int(p.name)) != os.getpid()
            and (info := proc_info(pid)) is not None}


def runner_matches(pid, info, solver):
    _, _, argv, _ = info
    if len(argv) < 2 or not Path(argv[0]).name.startswith("python"):
        return False
    for i, arg in enumerate(argv[1:], 1):
        if Path(arg).name != "run_simulations.py":
            continue
        try:
            script = (Path(os.readlink(f"/proc/{pid}/cwd")) / arg).resolve()
        except OSError:
            return False
        if script != ROOT / "run_simulations.py":
            return False
        options = argv[i+1:]
        return (f"--solver={solver}" in options or
                any(a == "--solver" and b == solver for a, b in zip(options, options[1:])))
    return False


def solver_matches(info, solver):
    _, _, argv, exe = info
    names = [Path(exe).name]
    if argv:
        names.append(Path(argv[0]).name)
    if any(LINUX_NAMES[solver].fullmatch(name) for name in names):
        return True
    # Include only MPI launchers explicitly launching this solver family.
    return (any(name in MPI_NAMES for name in names) and
            any(LINUX_NAMES[solver].fullmatch(Path(arg).name) for arg in argv[1:]))


def descendants(table, roots):
    found = set(roots)
    while True:
        children = {pid for pid, info in table.items() if info[0] in found}
        if children <= found:
            return found
        found.update(children)


def send(pid, info, sig, dry_run):
    current = proc_info(pid)
    if current is None or current[1] != info[1]:
        return
    argv = current[2]
    print(f"{sig.name}: PID {pid} {' '.join(argv[:5])}", flush=True)
    if not dry_run:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass


WINDOWS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$family = '__FAMILY__'
$preview = __PREVIEW__
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$pattern = if ($family -eq 'lsdyna') {
    '^ls[-_]?dyna(?:[_.-].+)?\.exe$'
} else {
    '^optistruct(?:[_.-].+)?\.exe$'
}
function Get-Targets {
    foreach ($p in Get-CimInstance Win32_Process) {
        $match = $p.Name -match $pattern
        # Only the dedicated batch bridge created by simulation_core.py.
        if ($family -eq 'optistruct' -and $p.Name -eq 'cmd.exe' -and
            $p.CommandLine -match 'FEA_RC' -and
            $p.CommandLine -match 'optistruct[^"]*\.bat') {
            $match = $true
        }
        if (-not $match) { continue }
        try {
            $owner = Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid
            if ($owner.ReturnValue -eq 0 -and $owner.Sid -eq $sid) { $p }
            elseif ($owner.ReturnValue -ne 0 -and (Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue)) {
                throw "Cannot verify owner of PID $($p.ProcessId); not terminated."
            }
        } catch {
            if (Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue) { throw }
        }
    }
}
$targets = @(Get-Targets)
if ($targets.Count -eq 0) { Write-Output "No matching Windows solver processes." }
foreach ($p in $targets) {
    Write-Output "Windows target: PID $($p.ProcessId) $($p.Name)"
    if (-not $preview) {
        # Recheck PID identity before requesting termination of the process tree.
        $current = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ProcessId)"
        if ($null -eq $current -or $current.CreationDate -ne $p.CreationDate) { continue }
        & "$env:SystemRoot\System32\taskkill.exe" /PID $p.ProcessId /T /F
    }
}
if (-not $preview) {
    Start-Sleep -Milliseconds 500
    $remaining = @(Get-Targets)
    if ($remaining.Count -gt 0) {
        foreach ($p in $remaining) { [Console]::Error.WriteLine("Still running: PID $($p.ProcessId) $($p.Name)") }
        exit 1
    }
}
exit 0
"""


def windows_kill(solver, dry_run):
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise RuntimeError("powershell.exe not found; cannot inspect Windows solver processes")
    code = WINDOWS_SCRIPT.replace("__FAMILY__", solver).replace(
        "__PREVIEW__", "$true" if dry_run else "$false")
    encoded = base64.b64encode(code.encode("utf-16-le")).decode("ascii")
    subprocess.run([powershell, "-NoLogo", "-NoProfile", "-NonInteractive",
                    "-EncodedCommand", encoded], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solver", required=True, choices=sorted(LINUX_NAMES))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    table = processes()
    runners = {pid for pid, info in table.items() if runner_matches(pid, info, args.solver)}
    print(f"Stopping {args.solver}: current user, all matching solver jobs; "
          "dataset files are preserved.", flush=True)
    # Freeze the Python runner before killing solvers so it cannot start another Run.
    original_runners = {pid: table[pid] for pid in runners}
    frozen = {}
    errors = []
    try:
        for pid, info in original_runners.items():
            send(pid, info, signal.SIGSTOP, args.dry_run)
            frozen[pid] = info
        if not args.dry_run:
            time.sleep(0.1)
        table = processes()
        roots = {pid for pid, info in frozen.items()
                 if pid in table and table[pid][1] == info[1]}
        roots.update(pid for pid, info in table.items() if solver_matches(info, args.solver))
        targets = descendants(table, roots)
        if args.solver in ("lsdyna", "optistruct"):
            try:
                windows_kill(args.solver, args.dry_run)
            except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
                errors.append(str(exc))
        for pid in sorted(targets - runners):
            if pid in table:
                send(pid, table[pid], signal.SIGKILL, args.dry_run)
    finally:
        # Do not leave frozen runner processes behind even if Windows fails.
        for pid, info in frozen.items():
            send(pid, info, signal.SIGKILL, args.dry_run)
    if not args.dry_run:
        time.sleep(0.5)
        remaining = [pid for pid, info in processes().items()
                     if solver_matches(info, args.solver) or runner_matches(pid, info, args.solver)]
        if remaining:
            errors.append(f"Matching WSL processes still running: {remaining}")
        print("Interrupted runs may retain .simulation_running and incomplete results. "
              "Remove a stale lock only after confirming the solver has stopped.", flush=True)
    if errors:
        raise SystemExit("\n".join(errors))
    print("Preview complete." if args.dry_run else "No matching solver processes remain in the checked scope.",
          flush=True)


if __name__ == "__main__":
    main()
