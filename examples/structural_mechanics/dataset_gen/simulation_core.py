"""Common subprocess, WSL interoperability and output verification helpers."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import sys


@dataclass(frozen=True)
class Stage:
    name: str
    command: tuple
    cwd: Path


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
    """Windows binaries need a Windows working directory, not a Linux cwd.

    pushd maps a WSL UNC path to a temporary drive; popd removes that mapping.
    CMD CALL is required for batch launchers. The original exit code is saved.
    """
    if executable.name.lower().endswith(".exe"):
        return Stage(name, (str(executable), *arguments), run_dir)
    if executable.name.lower().endswith((".bat", ".cmd")):
        if not shutil.which("wslpath"):
            raise RuntimeError("Windows solver execution requires WSL and wslpath")
        cmd = shutil.which("cmd.exe")
        if not cmd:
            raise RuntimeError("cmd.exe not found; enable WSL Windows interoperability")
        win_dir = wslpath(run_dir, "-w")
        win_exe = wslpath(executable, "-w")
        invocation = " ".join([cmd_quote(win_exe), *(cmd_quote(a) for a in arguments)])
        if executable.name.lower().endswith((".bat", ".cmd")):
            invocation = "call " + invocation
        script = (
            f"pushd {cmd_quote(win_dir)} && "
            f"({invocation} & set \"FEA_RC=!errorlevel!\" & popd & exit /b !FEA_RC!)"
        )
        # Launch CMD from a Windows-mounted directory, not a UNC directory.
        cmd_cwd = Path(wslpath("C:\\", "-u"))
        return Stage(name, (cmd, "/d", "/e:on", "/v:on", "/s", "/c", script), cmd_cwd)
    return Stage(name, (str(executable), *arguments), run_dir)


def base_environment(cpus):
    env = os.environ.copy()
    env.update(OMP_NUM_THREADS=str(cpus), MKL_NUM_THREADS=str(cpus))
    return env


def run_stage(stage, run_dir, env, stream=False):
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
