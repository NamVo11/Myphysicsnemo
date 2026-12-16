"""Runner regression tests using temporary decks and mocked WSL commands."""
import base64
import contextlib
import importlib
import io
import json
from pathlib import Path
import tempfile
import sys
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

    def test_optistruct_windows_scratch_default_and_override(self):
        adapter = importlib.import_module("optistruct.simulation_runner")
        def args(*extra):
            return parse_arguments(["--solver","optistruct","--dataset",str(self.dataset),*extra])
        def convert(path, option):
            path = str(path)
            if option == "-u":
                if path == "D:\\":
                    return str(self.dataset)
                if path == r"D:\optistruct_temp":
                    return str(self.dataset/"optistruct_temp")
                if path == r"D:\custom":
                    return str(self.dataset/"custom")
            if option == "-w":
                return "D:\\" + str(Path(path).relative_to(self.dataset)).replace("/", "\\")
            raise AssertionError((path, option))
        exe = Path("/mnt/c/Altair/optistruct.bat")
        from simulation_core import Stage
        def stage(name, executable, arguments, run_dir):
            return Stage(name,(str(executable),*arguments),run_dir)
        deck = self.run_dir/"model.fem"
        deck.touch()
        with patch.object(adapter,"executable_path",return_value=exe), \
             patch.object(adapter,"wslpath",side_effect=convert), \
             patch.object(adapter,"build_stage",side_effect=stage):
            config = adapter.configure(args())
            self.assertEqual(config[2],self.dataset/"optistruct_temp")
            _,first,_ = adapter.plan(self.run_dir,deck,args(),config)
            _,second,_ = adapter.plan(self.run_dir,deck,args(),config)
            scratch = first[0].scratch_dir
            self.assertEqual(scratch.parent,config[2])
            self.assertEqual(first[0].report_path,deck.with_suffix(".out"))
            self.assertNotEqual(scratch,second[0].scratch_dir)
            self.assertFalse(scratch.exists())
            self.assertEqual(first[0].command[-2:],("-tmpdir",convert(scratch,"-w")))
            self.assertEqual(adapter.configure(args("--scratch-dir",r"D:\custom"))[2],
                             self.dataset/"custom")

    def test_optistruct_report_stream(self):
        from simulation_core import Stage, run_stage
        report = self.run_dir/"model.out"
        report.write_text("OLD REPORT\n")
        code = (
            "from pathlib import Path; "
            "Path('model.out').write_text('ITERATION 0\\nANALYSIS COMPLETED.'); "
            "print('launcher output')"
        )
        stage = Stage("solver",(sys.executable,"-c",code),self.run_dir,
                      report_path=report)
        terminal = io.StringIO()
        with contextlib.redirect_stdout(terminal):
            self.assertEqual(run_stage(stage,self.run_dir,{},True),0)
        output = terminal.getvalue()
        self.assertIn("[Run001/model.out] ITERATION 0",output)
        self.assertIn("[Run001/model.out] ANALYSIS COMPLETED.",output)
        self.assertIn("[Run001/solver] launcher output",output)
        self.assertNotIn("OLD REPORT",output)
        self.assertEqual((self.run_dir/"solver.log").read_text(),"launcher output\n")
        unchanged = Stage("solver",(sys.executable,"-c","print('unchanged')"),
                          self.run_dir,report_path=report)
        terminal = io.StringIO()
        with contextlib.redirect_stdout(terminal):
            self.assertEqual(run_stage(unchanged,self.run_dir,{},True),0)
        self.assertNotIn("[Run001/model.out] ANALYSIS COMPLETED.",terminal.getvalue())
        terminal = io.StringIO()
        with contextlib.redirect_stdout(terminal):
            self.assertEqual(run_stage(stage,self.run_dir,{},False),0)
        self.assertEqual(terminal.getvalue(),"")

    def test_scratch_creation_and_success_cleanup(self):
        from simulation_core import Stage, run_stage
        scratch = self.dataset/"scratch"/"Run001_unique"
        stage = Stage("solver",("/tmp/mock_solver",),self.run_dir,scratch)
        with patch("simulation_core.subprocess.run") as proc:
            proc.return_value.returncode = 0
            self.assertEqual(run_stage(stage,self.run_dir,{},False),0)
        self.assertTrue(scratch.is_dir())
        adapter = importlib.import_module("optistruct.simulation_runner")
        deck = self.run_dir/"model.fem"
        deck.touch()
        args = parse_arguments(["--solver","optistruct","--dataset",str(self.dataset)])
        case = (self.run_dir,deck,[deck],[stage],{},input_hashes([deck]),False)
        def fake_stage(stage,run_dir,env,stream):
            (run_dir/"model.out").write_text("ANALYSIS COMPLETED.\n")
            (run_dir/"model.h3d").write_bytes(b"results")
            return 0
        with patch("run_simulations.run_stage",side_effect=fake_stage):
            self.assertTrue(run_case(case,args,adapter))
        self.assertFalse(scratch.exists())
        scratch.mkdir()
        with patch("run_simulations.run_stage",return_value=1):
            self.assertFalse(run_case(case,args,adapter))
        self.assertTrue(scratch.exists())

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
