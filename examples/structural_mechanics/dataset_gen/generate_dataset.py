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


def fill_missing_companions(dest, expected, required):
    """Repair existing runs only when the other generated files match exactly."""
    if not required or dest.is_symlink() or not dest.is_dir():
        return False
    missing = {name for name in expected if not (dest/name).exists()
               and not (dest/name).is_symlink()}
    if not missing or not missing <= set(required):
        return False
    if (dest/".simulation_running").exists():
        raise FileExistsError(f"{dest}: simulation lock exists; refuse to add companions")
    for name, data in expected.items():
        path = dest/name
        if path.is_symlink():
            raise ValueError(f"Refuse symlink in generated files: {dest}")
        if name not in missing and (not path.is_file() or path.read_bytes() != data):
            return False
    # Exclusive creation prevents accidentally replacing an Engine file.
    for name in sorted(missing):
        with (dest/name).open("xb") as f:
            f.write(expected[name])
        print(f"  COPY missing companion: {dest/name}")
    return True


def write_metadata(dataset, rows, features):
    import io
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    write_atomic(dataset/"manifest.csv",stream.getvalue().encode("utf-8"))
    write_atomic(dataset/"global_features.json",json_bytes(features))


def optional_value(value):
    """Empty or false CLI placeholders mean 'use the default'."""
    if value is None or value is False or value.strip().lower() in ("", "false"):
        return None
    return value


def boolean_value(value):
    if value.strip().lower() in ("true", "1", "yes", "on"):
        return True
    if value.strip().lower() in ("", "false", "0", "no", "off"):
        return False
    raise argparse.ArgumentTypeError(f"Expected true or false, got {value!r}")


def resolve_arguments(args, adapter):
    """Resolve all paths once; relative overrides are relative to workdir."""
    workdir = Path(args.workdir).expanduser().resolve()
    if not workdir.is_dir():
        raise ValueError(f"Working directory does not exist: {workdir}")
    args.workdir = workdir
    template_dir = workdir / "template"

    def path_value(value, default=None):
        value = optional_value(value)
        if value is None:
            return default
        path = Path(value).expanduser()
        return (workdir / path).resolve()

    args.template = path_value(args.template)
    if args.template is None:
        suffix = adapter.TEMPLATE_SUFFIX
        candidates = sorted(
            p for p in template_dir.iterdir()
            if p.is_file() and p.name.lower().endswith(suffix.lower())
        ) if template_dir.is_dir() else []
        if len(candidates) != 1:
            names = ", ".join(p.name for p in candidates) or "none"
            raise ValueError(
                f"Expected one *{suffix} template in {template_dir}; "
                f"found {len(candidates)} ({names}). Specify --template explicitly."
            )
        args.template = candidates[0]
    args.doe = path_value(args.doe, template_dir / "doe.json")
    args.schema = path_value(args.schema, ROOT / args.solver / "keyword_schema.json")
    args.dataset = path_value(args.dataset, workdir / "dataset")
    args.companion = [path_value(v) for v in args.companion if optional_value(v) is not None]
    args.encoding = optional_value(args.encoding) or "utf-8"
    args.only = optional_value(args.only)
    for name, path in [("template", args.template), ("doe", args.doe),
                       ("schema", args.schema)] + [("companion", p) for p in args.companion]:
        if not path.is_file():
            raise ValueError(f"{name} file does not exist: {path}")
    if args.dataset.exists() and not args.dataset.is_dir():
        raise ValueError(f"Dataset path is not a directory: {args.dataset}")
    if args.dataset == workdir or args.dataset == template_dir or args.dataset in args.template.parents:
        raise ValueError(f"Dataset directory must not contain the input template: {args.dataset}")
    return args


def parse_arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    solvers = sorted(d.name for d in ROOT.iterdir() if d.is_dir()
                     and (d/"keyword_parser.py").is_file()
                     and (d/"keyword_schema.json").is_file())
    p.add_argument("--solver", required=True, choices=solvers)
    p.add_argument("--workdir", required=True,
                   help="Working directory A; relative to the current directory")
    p.add_argument("--template", nargs="?", const="", help="Default: unique solver input in A/template")
    p.add_argument("--dataset", nargs="?", const="", help="Default: A/dataset")
    p.add_argument("--doe", nargs="?", const="", help="Default: A/template/doe.json")
    p.add_argument("--schema", nargs="?", const="", help="Default: solver keyword_schema.json")
    p.add_argument("--companion", nargs="?", const="", action="append", default=[],
                   help="Additional input file copied unchanged into every run (repeatable)")
    p.add_argument("--encoding", nargs="?", const="", default="utf-8")
    p.add_argument("--only", nargs="?", const="",
                   help="Generate one run without replacing dataset-level metadata")
    p.add_argument("--dry-run", nargs="?", const=True, default=False, type=boolean_value)
    p.add_argument("--overwrite", nargs="?", const=True, default=False, type=boolean_value)
    args = p.parse_args(argv)
    if optional_value(args.workdir) is None:
        p.error("--workdir must be a nonempty directory path")
    return args


def main():
    args = parse_arguments()
    adapter = importlib.import_module(f"{args.solver}.keyword_parser")
    args = resolve_arguments(args, adapter)
    dataset = args.dataset
    print(f"Solver: {args.solver}")
    print(f"Working directory: {args.workdir}")
    print(f"Template: {args.template}")
    print(f"DoE: {args.doe}")
    print(f"Schema: {args.schema}")
    print(f"Dataset: {dataset}")
    print(f"Only: {args.only or 'all'}; dry-run: {args.dry_run}; overwrite: {args.overwrite}")
    variables,schema = load_configuration(args.doe, args.schema, args.solver)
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
    required = adapter.required_companions(args.template) if hasattr(adapter,"required_companions") else []
    for name in required:
        if name not in copied or not copied[name]:
            raise FileNotFoundError(f"Required nonempty companion missing: {name}; place it beside the template or specify --companion")
    if copied:
        print(f"Companion files: {list(copied)}")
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
        if fill_missing_companions(dest,expected,required):
            print("KEEP existing (companion added)",run)
        elif check_existing(dest,expected,args.overwrite):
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
