"""Small regression cases for the common generator and solver adapters."""
import importlib
import json
from pathlib import Path
import tempfile
import unittest

from generate_dataset import generate_cases, generate_model, validate_design_variables, check_existing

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

    def test_overwrite_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            (dest/"model.k").write_bytes(b"old")
            (dest/"d3plot").write_bytes(b"results")
            self.assertTrue(check_existing(dest,{"model.k":b"old"},True))
            with self.assertRaises(FileExistsError):
                check_existing(dest,{"model.k":b"new"},True)
            self.assertEqual((dest/"d3plot").read_bytes(),b"results")


if __name__=="__main__":
    unittest.main()
