"""Small regression cases for the common generator and solver adapters."""
import importlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest

from generate_dataset import generate_cases, generate_model, validate_design_variables, check_existing, parse_arguments, resolve_arguments

ROOT = Path(__file__).resolve().parent


def load(solver, source):
    schema = json.loads((ROOT/solver/"keyword_schema.json").read_text())
    return importlib.import_module(f"{solver}.keyword_parser").Parser(source,schema)


def fixed(values, widths):
    return "".join(str(v).rjust(w) for v,w in zip(values,widths))+"\n"


class GeneratorTests(unittest.TestCase):
    def test_sampling_order(self):
        variables = [{"name":"a","values":[1,2]},{"name":"b","values":[3,4]}]
        self.assertEqual(list(generate_cases(variables)),
                         [{"a":1,"b":3},{"a":1,"b":4},{"a":2,"b":3},{"a":2,"b":4}])

    def test_lsdyna_object_and_table(self):
        source = ("*SECTION_SHELL\n"+fixed([2,16,0,5,1,0,0,1],[10]*8)
                  +fixed([4,4,4,4,0,0,0,0],[10]*8)+"*LOAD_NODE_POINT\n$ comment\n"
                  +fixed([11,3,1,8000,0,0,0,0],[10]*8)
                  +fixed([12,3,1,-8000,0,0,0,0],[10]*8)+"*END\n")
        p = load("lsdyna",source)
        t = p.resolve("*SECTION_SHELL",2,["T1","T2","T3","T4"])
        f = p.resolve("*LOAD_NODE_POINT",2,["SF"])
        q = load("lsdyna",p.patch([(x,7) for x in t]+[(f[0],-4000)]))
        self.assertEqual([q.read(x) for x in q.resolve("*SECTION_SHELL",2,["T1","T2","T3","T4"])],["7"]*4)
        self.assertEqual(q.read(q.resolve("*LOAD_NODE_POINT",2,["SF"])[0]),"-4000")
        self.assertEqual(q.read(q.resolve("*LOAD_NODE_POINT",1,["SF"])[0]),"8000")
        self.assertEqual("".join(p.lines),source)
        with self.assertRaises(ValueError):
            p.resolve("*LOAD_NODE_POINT",3,["SF"])

    def test_optistruct_row_index_and_empty_fields(self):
        source = "BEGIN BULK\nPSHELL,2,1,4,1,,1,,0.0,\nFORCE,1,11,0,1,0,0,8000\nFORCE,1,12,0,1,0,0,-8000\nENDDATA\n"
        p = load("optistruct",source)
        out = p.patch([(p.resolve("PSHELL",2,["T"])[0],5),
                       (p.resolve("FORCE",2,["N3"])[0],-6000)])
        self.assertEqual(out,source.replace("PSHELL,2,1,4,","PSHELL,2,1,5,").replace("-8000","-6000"))

    def test_radioss_header_and_blank_cards(self):
        source = "/PROP/SHELL/2/9\nTitle\n# comment\n"+(" "*80)+"\n"+(" "*100)+"\n"
        source += fixed(["","",4.5],[10,10,20])+"/END\n"
        p = load("radioss",source)
        loc = p.resolve("/PROP/SHELL",2,["Thick"])[0]
        self.assertEqual(p.read(loc),"4.5")
        self.assertEqual(p.patch([(loc,7)]),source.replace("4.5\n","  7\n"))
        self.assertEqual(p.read(p.resolve("/PROP/SHELL",2,["unit_ID"])[0]),"9")

    def test_conflicting_variables(self):
        p = load("optistruct","BEGIN BULK\nPSHELL,2,1,4,1,,1,,0.0,\nENDDATA\n")
        v = {"name":"a","keyword":"PSHELL","selector":2,"fields":["T"],"values":[4,5]}
        with self.assertRaises(ValueError):
            validate_design_variables(p,[v,dict(v,name="b")])

    def test_radioss_engine_required_and_copied_to_all_runs(self):
        from generate_dataset import main
        with tempfile.TemporaryDirectory() as folder:
            workdir = Path(folder)
            template = workdir/"template"
            template.mkdir()
            source = "/PROP/SHELL/2/9\nTitle\n# comment\n"+(" "*80)+"\n"+(" "*100)+"\n"
            source += fixed(["","",4.5],[10,10,20])+"/END\n"
            (template/"model_0000.rad").write_text(source)
            (template/"doe.json").write_text(json.dumps({
                "sampling_method":"full_factorial",
                "design_variables":[{"name":"thickness","keyword":"/PROP/SHELL",
                                     "selector":2,"fields":["Thick"],"values":[4,7]}]
            }))
            argv = ["generate_dataset.py","--solver","radioss","--workdir",str(workdir)]
            with patch("sys.argv",argv), self.assertRaisesRegex(FileNotFoundError,"model_0001.rad"):
                main()
            self.assertFalse((workdir/"dataset").exists())
            engine = b"/RUN/model/1\n/END\n"
            (template/"model_0001.rad").write_bytes(engine)
            with patch("sys.argv",argv+["--dry-run"]):
                main()
            self.assertFalse((workdir/"dataset").exists())
            with patch("sys.argv",argv):
                main()
            runs = [workdir/"dataset"/name for name in ("Run001","Run002")]
            for run in runs:
                self.assertEqual((run/"model_0001.rad").read_bytes(),engine)
            run = runs[0]
            starter = (run/"model_0000.rad").read_bytes()
            (run/"model_0001.rad").unlink()
            with patch("sys.argv",argv):
                main()
            self.assertEqual((run/"model_0001.rad").read_bytes(),engine)
            self.assertEqual((run/"model_0000.rad").read_bytes(),starter)
            (run/"model_0001.rad").write_bytes(b"different engine")
            with patch("sys.argv",argv), self.assertRaises(FileExistsError):
                main()
            self.assertEqual((run/"model_0001.rad").read_bytes(),b"different engine")

    def test_overwrite_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            (dest/"model.k").write_bytes(b"old")
            (dest/"d3plot").write_bytes(b"results")
            self.assertTrue(check_existing(dest,{"model.k":b"old"},True))
            with self.assertRaises(FileExistsError):
                check_existing(dest,{"model.k":b"new"},True)
            self.assertEqual((dest/"d3plot").read_bytes(),b"results")


class ArgumentTests(unittest.TestCase):
    def resolve(self, solver, workdir, *options):
        args = parse_arguments(["--solver",solver,"--workdir",str(workdir),*options])
        adapter = importlib.import_module(f"{solver}.keyword_parser")
        return resolve_arguments(args,adapter)

    def test_default_paths_for_all_solvers(self):
        for solver,filename in [("lsdyna","model.k"),("optistruct","model.fem"),
                                ("radioss","model_0000.rad")]:
            with self.subTest(solver=solver), tempfile.TemporaryDirectory() as tmp:
                workdir = Path(tmp).resolve()
                folder = workdir/"template"
                folder.mkdir()
                (folder/filename).touch()
                (folder/"doe.json").touch()
                if solver=="radioss":
                    (folder/"model_0001.rad").touch()
                defaults = self.resolve(solver,workdir)
                placeholders = self.resolve(solver,workdir,
                    "--template","","--doe","false","--schema","","--dataset","false",
                    "--encoding","","--only","false","--companion","","--companion","false",
                    "--dry-run","false","--overwrite","")
                self.assertEqual(vars(defaults),vars(placeholders))
                self.assertEqual(defaults.template,folder/filename)
                self.assertEqual(defaults.doe,folder/"doe.json")
                self.assertEqual(defaults.schema,ROOT/solver/"keyword_schema.json")
                self.assertEqual(defaults.dataset,workdir/"dataset")
                self.assertEqual(defaults.encoding,"utf-8")
                self.assertFalse(defaults.dry_run)
                self.assertFalse(defaults.overwrite)
                self.assertFalse(defaults.dataset.exists())

    def test_overrides_and_boolean_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp).resolve()
            for filename in ["other.k","custom_doe.json","custom_schema.json","extra.k"]:
                (workdir/filename).touch()
            args = self.resolve("lsdyna",workdir,
                "--template","other.k","--doe",str(workdir/"custom_doe.json"),
                "--schema","custom_schema.json","--dataset","new_output",
                "--only","Run002","--encoding","ascii","--companion","extra.k",
                "--companion","","--dry-run","true","--overwrite")
            self.assertEqual(args.template,workdir/"other.k")
            self.assertEqual(args.doe,workdir/"custom_doe.json")
            self.assertEqual(args.schema,workdir/"custom_schema.json")
            self.assertEqual(args.dataset,workdir/"new_output")
            self.assertEqual(args.companion,[workdir/"extra.k"])
            self.assertEqual(args.only,"Run002")
            self.assertEqual(args.encoding,"ascii")
            self.assertTrue(args.dry_run)
            self.assertTrue(args.overwrite)

    def test_missing_or_ambiguous_template_and_no_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp).resolve()
            folder = workdir/"template"
            folder.mkdir()
            (folder/"doe.json").touch()
            with self.assertRaisesRegex(ValueError,"found 0"):
                self.resolve("lsdyna",workdir)
            (folder/"first.k").touch()
            (folder/"second.K").touch()
            with self.assertRaisesRegex(ValueError,"found 2"):
                self.resolve("lsdyna",workdir)
            args = self.resolve("lsdyna",workdir,"--template","template/first.k")
            self.assertEqual(args.template,folder/"first.k")
            with self.assertRaisesRegex(ValueError,"doe file does not exist"):
                self.resolve("lsdyna",workdir,"--template","template/first.k",
                             "--doe","missing.json")
            with self.assertRaisesRegex(ValueError,"template file does not exist"):
                self.resolve("lsdyna",workdir,"--template","missing.k")


if __name__=="__main__":
    unittest.main()
