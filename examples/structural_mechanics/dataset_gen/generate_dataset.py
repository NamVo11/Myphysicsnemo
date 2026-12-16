#!/usr/bin/env python3
"""Common, schema-driven DoE dataset generator (no model-specific variables)."""
import argparse
import csv
import importlib
import itertools
import json
from pathlib import Path

from parser_core import value_text

ROOT = Path(__file__).resolve().parent


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_configuration(doe_path, schema_path, solver):
    doe, schema = load_json(doe_path), load_json(schema_path)
    if schema.get("schema_version") != 1 or schema.get("solver") != solver:
        raise ValueError("Schema version or solver mismatch")
    if doe.get("sampling_method") != "full_factorial":
        raise ValueError("Only full_factorial sampling is implemented")
    variables = doe.get("design_variables")
    if not isinstance(variables, list) or not variables:
        raise ValueError("design_variables must be a nonempty list")
    names = set()
    for v in variables:
        name = v["name"]
        if not isinstance(name, str) or not name.strip() or name == "run_id" or name in names:
            raise ValueError(f"Invalid or duplicate variable name: {name!r}")
        names.add(name)
        if not isinstance(v["keyword"], str) or not v["keyword"]:
            raise ValueError(f"{name}: keyword must be a string")
        if "selector" not in v:
            raise ValueError(f"{name}: selector required (null for singleton)")
        fields, values = v["fields"], v["values"]
        if not isinstance(fields, list) or not fields or any(not isinstance(f,str) or not f for f in fields):
            raise ValueError(f"{name}: fields must be a nonempty string list")
        if not isinstance(values, list) or not values:
            raise ValueError(f"{name}: values must be a nonempty list")
        for x in values:
            value_text(x)
    return variables, schema


def generate_cases(variables):
    names = [v["name"] for v in variables]
    return (dict(zip(names, values))
            for values in itertools.product(*(v["values"] for v in variables)))

# return dict[str, list[Location]], each location is an instance of class Location containing the line and column information needed to be modified.
def validate_design_variables(parser, variables):
    targets = {}   
    occupied = {}
    for var in variables:
        name = var["name"]
        # each time of calling this function coresponds to one design variable, return a list of instance of class Location needed to be modified.
        locs = parser.resolve(var["keyword"], var["selector"], var["fields"]) 
        targets[name] = locs
        for field, loc in zip(var["fields"], locs):
            for other,owner in occupied.get(loc.line, []):
                if loc == other or max(loc.start,other.start)<min(loc.stop,other.stop):
                    raise ValueError(f"Overlapping targets: {owner} and {name}")
            occupied.setdefault(loc.line,[]).append((loc,name))
            for value in var["values"]:
                parser.formatted(loc,value)
            print(f"{name}: {var['keyword']} selector={var['selector']} "
                  f"{field}={parser.read(loc)!r} (line {loc.line+1})")
            print(f"  Original row: {parser.body(loc.line)}")
        print(f"  Values: {var['values']}")
    return targets


def generate_model(parser, targets, sample):
    return parser.patch((loc,sample[name]) for name,locs in targets.items() for loc in locs)


def json_bytes(obj):
    return (json.dumps(obj,indent=2,ensure_ascii=False)+"\n").encode("utf-8")


def write_atomic(path, content):
    # Same-directory temporary file to avoid leaving a partially written file.
    import tempfile
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(content)
            f.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def check_existing(dest, expected, overwrite):
    if dest.is_symlink():
        raise ValueError(f"Refuse symlink run directory: {dest}")
    if not dest.exists():
        return False
    if not dest.is_dir():
        raise FileExistsError(dest)
    actual = {p.name for p in dest.iterdir()}
    if any((dest/name).is_symlink() for name in expected):
        raise ValueError(f"Refuse symlink in generated files: {dest}")
    if set(expected) <= actual and all(
        (dest/name).is_file() and (dest/name).read_bytes()==data
        for name,data in expected.items()
    ):
        return True
    if not overwrite:
        raise FileExistsError(f"{dest} differs; use --overwrite only for unsolved runs")
    if actual - set(expected):
        raise FileExistsError(f"{dest} has extra files (possibly solver results); refuse overwrite")
    if any(not p.is_file() for p in dest.iterdir()):
        raise FileExistsError(f"{dest} contains a non-file entry; refuse overwrite")
    return False


def write_metadata(dataset, rows, features):
    import io
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    write_atomic(dataset/"manifest.csv",stream.getvalue().encode("utf-8"))
    write_atomic(dataset/"global_features.json",json_bytes(features))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    solvers = sorted(d.name for d in ROOT.iterdir() if d.is_dir()
                     and (d/"keyword_parser.py").is_file()
                     and (d/"keyword_schema.json").is_file())
    p.add_argument("--solver",required=True,choices=solvers)
    p.add_argument("--template",required=True,type=Path)
    p.add_argument("--dataset",type=Path)
    p.add_argument("--doe",type=Path)
    p.add_argument("--schema",type=Path)
    p.add_argument("--companion",type=Path,action="append",default=[],
                   help="Additional input file copied unchanged into every run (repeatable)")
    p.add_argument("--encoding",default="utf-8")
    p.add_argument("--only",help="Generate one run without replacing dataset-level metadata")
    p.add_argument("--dry-run",action="store_true")
    p.add_argument("--overwrite",action="store_true")
    args = p.parse_args()

    config_dir = ROOT/args.solver
    dataset = args.dataset or config_dir/"dataset"
    variables,schema = load_configuration(args.doe or config_dir/"doe.json",
                                           args.schema or config_dir/"keyword_schema.json",
                                           args.solver)
    adapter = importlib.import_module(f"{args.solver}.keyword_parser")
    source = args.template.read_bytes().decode(args.encoding)
    parser = adapter.Parser(source,schema)
    targets = validate_design_variables(parser,variables)
    companions = list(args.companion)
    if hasattr(adapter,"companion_files"):
        companions.extend(adapter.companion_files(args.template))
    copied = {}
    for path in companions:
        if path.resolve()==args.template.resolve() or path.name in ("parameters.json",args.template.name):
            raise ValueError(f"Conflicting companion file: {path}")
        if path.name in copied and copied[path.name]!=path.read_bytes():
            raise ValueError(f"Conflicting companion filename: {path.name}")
        copied[path.name] = path.read_bytes()
    if args.template.name=="parameters.json":
        raise ValueError("Reserved template filename")

    cases = [(f"Run{i:03d}",sample) for i,sample in enumerate(generate_cases(variables),1)] # list[tuple[str, dict]]

    # if only, just get the appointed case, Ex: python generate_dataset.py ... --only Run003
    selected = [(run,sample) for run,sample in cases if not args.only or run.lower()==args.only.lower()] 
    if not selected:
        raise ValueError(f"Unknown run: {args.only}")
    print(f"Total cases: {len(cases)}; selected: {len(selected)}")
    print(f"First/last selected: {selected[0]} / {selected[-1]}")

    # dry run, just check if the model can be generated without writing files
    # - Không sửa file template gốc, Không tạo hoặc lưu file mới, Vẫn thực hiện thay thế các giá trị trong bộ nhớ (RAM) để kiểm tra lỗi, Kết quả tạo ra không được lưu lại.
    if args.dry_run:
        for _,sample in selected:
            generate_model(parser,targets,sample).encode(args.encoding)
        print("Dry run successful; no files written.")
        return

    rows,features = [],{}
    for run,sample in selected:
        row = {"run_id":run,**sample}
        content = generate_model(parser,targets,sample).encode(args.encoding)
        expected = {args.template.name:content,"parameters.json":json_bytes(row),**copied}
        dest = dataset/run
        if check_existing(dest,expected,args.overwrite):
            print("KEEP existing",run)
        else:
            dest.mkdir(parents=True,exist_ok=True)
            for name,data in expected.items():
                write_atomic(dest/name,data)
        rows.append(row)
        features[run] = sample
    if not args.only:
        write_metadata(dataset,rows,features)
    print(f"Generated/verified {len(rows)} runs at {dataset}")


if __name__=="__main__":
    main()
