"""Common subprocess, WSL interoperability and output verification helpers."""
from dataclasses import dataclass
from pathlib import Path
import base64
import hashlib
import os
import re
import shutil
import subprocess


@dataclass(frozen=True)
class Stage:
    name: str
    command: tuple
    cwd: Path
    scratch_dir: Path | None = None


def wslpath(path, option):
    return subprocess.check_output(["wslpath", option, str(path)], text=True).strip()


def executable_path(value):
    """Resolve a Linux executable or a Windows drive path from WSL."""
    if re.match(r"^[A-Za-z]:[\\/]", value) or value.startswith("\\\\"):
        value = wslpath(value, "-u")
    candidate = Path(value).expanduser()
    if candidate.is_absolute() or "/" in value or "\\" in value or candidate.is_file():
        path = candidate.absolute()
        if not path.is_file():
            raise FileNotFoundError(f"Solver executable not found: {path}")
    else:
        found = shutil.which(value)
        if not found:
            raise FileNotFoundError(f"Solver executable not found on PATH: {value}")
        path = Path(found).absolute()
    if not path.name.lower().endswith((".bat", ".cmd", ".exe")) and not os.access(path, os.X_OK):
        raise PermissionError(f"Solver executable is not executable: {path}")
    return path


def cmd_quote(value):
    """Reject CMD metacharacters, including expansion in CALL/delayed expansion."""
    value = str(value)
    if any(ch in value for ch in '"%!\r\n&|<>^'):
        raise ValueError(f"Unsupported character in Windows command argument: {value!r}")
    return '"' + value + '"'


def build_stage(name, executable, arguments, run_dir):
    """Run native binaries and Windows .exe directly from WSL.

    Batch launchers require Windows CMD. Invoke it from Windows PowerShell,
    not through WSL's CMD argument translation. The encoded PowerShell script
    passes the CMD command line verbatim and preserves its exit code.
    """
    if not executable.name.lower().endswith((".bat", ".cmd")):
        return Stage(name, (str(executable), *arguments), run_dir)
    if not shutil.which("wslpath"):
        raise RuntimeError("Windows batch execution requires WSL and wslpath")
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise RuntimeError("powershell.exe not found; enable WSL Windows interoperability")
    win_dir = wslpath(run_dir, "-w")
    win_exe = wslpath(executable, "-w")
    invocation = "call " + " ".join([cmd_quote(win_exe), *(cmd_quote(a) for a in arguments)])
    script = (
        f"pushd {cmd_quote(win_dir)} && "
        f"({invocation} & set \"FEA_RC=!errorlevel!\" & popd & exit /b !FEA_RC!)"
    )
    # The PowerShell script itself uses single-quoted strings, escaping apostrophes.
    cmd_arguments = ("/d /e:on /v:on /c " + script).replace("'", "''")
    ps_script = (
        "$ErrorActionPreference = 'Stop'\n"
        "try {\n"
        "  $info = New-Object System.Diagnostics.ProcessStartInfo\n"
        "  $info.FileName = $env:ComSpec\n"
        "  $info.WorkingDirectory = $env:SystemRoot\n"
        "  $info.UseShellExecute = $false\n"
        f"  $info.Arguments = '{cmd_arguments}'\n"
        "  $process = [System.Diagnostics.Process]::Start($info)\n"
        "  $process.WaitForExit()\n"
        "  exit $process.ExitCode\n"
        "} catch {\n"
        "  [Console]::Error.WriteLine($_.Exception.Message)\n"
        "  exit 1\n"
        "}\n"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    cmd_cwd = Path(wslpath("C:\\", "-u"))
    return Stage(name, (powershell, "-NoLogo", "-NoProfile", "-NonInteractive",
                        "-EncodedCommand", encoded), cmd_cwd)


def base_environment(cpus):
    env = os.environ.copy()
    env.update(OMP_NUM_THREADS=str(cpus), MKL_NUM_THREADS=str(cpus))
    return env


def run_stage(stage, run_dir, env, stream=True):
    if stage.scratch_dir is not None:
        stage.scratch_dir.mkdir(parents=True, exist_ok=False)
        print(f"[{run_dir.name}/{stage.name}] Scratch directory: {stage.scratch_dir}", flush=True)
    log_path = run_dir / f"{stage.name}.log"
    with log_path.open("w", encoding="utf-8") as log:
        if not stream:
            proc = subprocess.run(stage.command, cwd=stage.cwd, env=env,
                                  stdout=log, stderr=subprocess.STDOUT, check=False)
            return proc.returncode
        with subprocess.Popen(stage.command, cwd=stage.cwd, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace",
                              bufsize=1) as proc:
            for line in proc.stdout:
                log.write(line)
                log.flush()
                print(f"[{run_dir.name}/{stage.name}] {line}", end="", flush=True)
            return proc.wait()


def snapshot(run_dir):
    result = {}
    for p in run_dir.iterdir():
        if p.is_file():
            st = p.stat()
            result[p.name] = (st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    return result


def fresh_files(run_dir, before):
    return {name for name, sig in snapshot(run_dir).items()
            if sig[0] > 0 and before.get(name) != sig}


def has_marker(run_dir, names, pattern):
    for name in names:
        with (run_dir / name).open("r", errors="replace") as f:
            if any(re.search(pattern, line, re.I) for line in f):
                return True
    return False


def input_hashes(paths):
    hashes = {}
    for p in paths:
        digest = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
        hashes[p.name] = digest.hexdigest()
    return hashes
