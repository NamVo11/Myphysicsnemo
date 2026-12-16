"""Runner regression tests using temporary decks and mocked WSL commands."""
import base64
import contextlib
import importlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from run_simulations import (parse_arguments, discover_runs, discover_input,
                             prepare_cases, run_case, successful_status, main)
from simulation_core import build_stage, snapshot, fresh_files, input_hashes


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dataset = Path(self.tmp.name)
        self.run_dir = self.dataset/"Run001"
        self.run_dir.mkdir()
        self.deck = self.run_dir/"arbitrary_model.k"
        self.deck.write_text("*KEYWORD\n*END\n")

    def args(self, *extra):
        return parse_arguments(["--solver","lsdyna","--dataset",str(self.dataset),*extra])

    def test_default_and_empty_arguments(self):
        self.assertEqual(vars(self.args()), vars(self.args(
            "--executable","","--input-file","false","--cpus","","--parallel-jobs","false",
            "--only","","--dry-run","false","--rerun","","--stream-output","")))
        self.assertTrue(self.args().stream_output)
        self.assertTrue(self.args("--stream-output","true").stream_output)
        self.assertTrue(self.args("--stream-output").stream_output)
        self.assertFalse(self.args("--stream-output","false").stream_output)
        self.assertEqual(self.args().cpus, 8)
        self.assertEqual(self.args().parallel_jobs, 1)
        self.assertTrue(self.args("--dry-run").dry_run)
        self.assertEqual(self.args("--cpus","2").cpus,2)

    def test_numeric_run_order_and_deck_discovery(self):
        for name in ["Run010","Run1000","Run002","template"]:
            (self.dataset/name).mkdir()
        self.assertEqual([p.name for p in discover_runs(self.dataset)],
                         ["Run001","Run002","Run010","Run1000"])
        self.assertEqual(discover_input(self.run_dir,".k"),self.deck)
        (self.run_dir/"include.K").touch()
        with self.assertRaisesRegex(ValueError,"found 2"):
            discover_input(self.run_dir,".k")
        self.assertEqual(discover_input(self.run_dir,".k",self.deck.name),self.deck)

    def test_windows_exe_is_launched_directly(self):
        exe = Path("/mnt/c/LSDYNA/ls-dyna.exe")
        with patch("simulation_core.wslpath") as convert, patch("simulation_core.shutil.which") as which:
            stage = build_stage("solver",exe,("i=arbitrary_model.k","ncpu=8"),self.run_dir)
            convert.assert_not_called()
            which.assert_not_called()
        self.assertEqual(stage.command,(str(exe),"i=arbitrary_model.k","ncpu=8"))
        self.assertEqual(stage.cwd,self.run_dir)

    def test_windows_batch_command_has_mapping_and_quoted_paths(self):
        exe = Path("/mnt/c/Program Files/Altair/optistruct.bat")
        with patch("simulation_core.shutil.which",side_effect=lambda n: "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe" if n=="powershell.exe" else "/usr/bin/wslpath"), \
             patch("simulation_core.wslpath",side_effect=[r"\\wsl.localhost\Ubuntu\home\user\Run001",
                                                         r"C:\Program Files\Altair\optistruct.bat","/mnt/c"]):
            stage = build_stage("solver",exe,("arbitrary model.fem","-nt","8"),self.run_dir)
        self.assertIn("-EncodedCommand",stage.command)
        script = base64.b64decode(stage.command[-1]).decode("utf-16-le")
        self.assertIn('pushd "\\\\wsl.localhost\\Ubuntu\\home\\user\\Run001"',script)
        self.assertIn('call "C:\\Program Files\\Altair\\optistruct.bat" "arbitrary model.fem"',script)
        self.assertIn("popd & exit /b !FEA_RC!",script)
        self.assertIn("exit $process.ExitCode",script)
        self.assertEqual(stage.cwd,Path("/mnt/c"))

    def test_lsdyna_memory_and_spaced_termination(self):
        adapter = importlib.import_module("lsdyna.simulation_runner")
        config = (Path("/tmp/lsdyna"),{})
        _,stages,_ = adapter.plan(self.run_dir,self.deck,self.args(),config)
        self.assertIn("memory=7m",stages[0].command)
        _,stages,_ = adapter.plan(self.run_dir,self.deck,self.args("--memory","20m"),config)
        self.assertIn("memory=20m",stages[0].command)
        (self.run_dir/"solver.log").write_text("N o r m a l   t e r m i n a t i o n\n")
        (self.run_dir/"d3plot").write_bytes(b"results")
        status = adapter.assess(self.run_dir,self.deck,{"solver.log","d3plot"},{"solver":0})
        self.assertTrue(status["success"])

    def test_radioss_matching_engine_required(self):
        adapter = importlib.import_module("radioss.simulation_runner")
        starter = self.run_dir/"other_0000.rad"
        starter.touch()
        args = self.args()
        config = (Path("/tmp/starter"),Path("/tmp/engine"),{})
        with self.assertRaisesRegex(ValueError,"matching Engine"):
            adapter.plan(self.run_dir,starter,args,config)
        engine = self.run_dir/"other_0001.rad"
        engine.touch()
        inputs,stages,_ = adapter.plan(self.run_dir,starter,args,config)
        self.assertEqual(inputs,[starter,engine])
        self.assertEqual([s.name for s in stages],["starter","engine"])
        self.assertEqual(stages[0].command,("/tmp/starter","-i",starter.name,"-nt","8"))
        self.assertEqual(stages[1].command,("/tmp/engine","-i",engine.name))

    def test_fresh_output_and_resume(self):
        adapter = importlib.import_module("lsdyna.simulation_runner")
        args = self.args()
        config = (Path("/tmp/lsdyna"),{})
        cases = prepare_cases(args,adapter,".k",config)
        def fake_stage(stage,run_dir,env,stream):
            (run_dir/"solver.log").write_text("Normal termination\n")
            (run_dir/"d3plot").write_bytes(b"new results")
            return 0
        with patch("run_simulations.run_stage",side_effect=fake_stage):
            self.assertTrue(run_case(cases[0],args,adapter))
        hashes = input_hashes([self.deck])
        self.assertTrue(successful_status(self.run_dir,"lsdyna",hashes))
        self.assertTrue(prepare_cases(args,adapter,".k",config)[0][-1])
        self.deck.write_text("*KEYWORD\n$ changed\n*END\n")
        self.assertFalse(successful_status(self.run_dir,"lsdyna",input_hashes([self.deck])))
        cases = prepare_cases(args,adapter,".k",config)
        self.assertFalse(cases[0][-1])
        # A successful exit code without fresh outputs must not reuse stale d3plot.
        with patch("run_simulations.run_stage",return_value=0):
            self.assertFalse(run_case(cases[0],args,adapter))
        self.assertFalse(json.loads((self.run_dir/"solver_status.json").read_text())["success"])

    def test_dry_run_does_not_write_or_launch_solver(self):
        adapter = importlib.import_module("lsdyna.simulation_runner")
        before = snapshot(self.run_dir)
        with patch.object(adapter,"configure",return_value=(Path("/tmp/lsdyna"),{})), \
             patch("run_simulations.run_stage") as launch, contextlib.redirect_stdout(io.StringIO()):
            main(["--solver","lsdyna","--dataset",str(self.dataset),"--dry-run"])
            launch.assert_not_called()
        self.assertEqual(fresh_files(self.run_dir,before),set())
        self.assertFalse((self.run_dir/"solver_status.json").exists())


if __name__ == "__main__":
    unittest.main()
