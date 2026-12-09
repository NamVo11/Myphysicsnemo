#!/usr/bin/env python3
"""Validated LS-DYNA 225-case full factorial: SECID 2 thickness and two opposing Z loads."""
import argparse
import csv
import itertools
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
def fields(line):
    s=line.rstrip("\r\n")
    if "," in s:return [x.strip() for x in s.split(",")],True
    return [s[i:i+10].strip() for i in range(0,len(s),10)],False

def replacement(line,values):
    original=line.rstrip("\r\n")
    newline=line[len(original):]
    fs,comma=fields(original)
    if max(values)>=len(fs):raise ValueError("Missing numeric field: "+repr(line))
    if comma:
        for j,v in values.items():fs[j]=str(v)
        return ",".join(fs)+newline
    out=original.ljust(len(fs)*10)
    for j,v in values.items():
        v=str(v)
        if len(v)>10:raise ValueError("Numeric value too wide")
        out=out[:j*10]+v.rjust(10)+out[(j+1)*10:]
    return out.rstrip()+newline

def sections(lines,keyword):
    for i,line in enumerate(lines):
        if line.strip().upper()==keyword:
            j=i+1
            while j<len(lines) and not lines[j].lstrip().startswith("*"):j+=1
            yield [k for k in range(i+1,j) if lines[k].strip() and not lines[k].lstrip().startswith("$")]

def patch(source,t,negative,positive):
    lines=source.splitlines(keepends=True)
    section=[]
    for a in sections(lines,"*SECTION_SHELL"):
        if len(a)<2:continue
        f,_=fields(lines[a[0]])
        try:sec=int(f[0])
        except (ValueError,IndexError):continue
        if sec==2:section.append(a[1])
    if len(section)!=1:raise ValueError("Expected unique SECTION_SHELL SECID=2")
    k=section[0]
    f,_=fields(lines[k])
    if len(f)<4 or any(abs(float(x)-4)>1e-5 for x in f[:4]):
        raise ValueError("Section 2 must have 4.0 mm baseline")
    lines[k]=replacement(lines[k],{i:f"{t:.6g}" for i in range(4)})
    loads=[]
    for a in sections(lines,"*LOAD_NODE_POINT"):
        for i in a:
            f,_=fields(lines[i])
            if len(f)<4:continue
            try:nid=int(f[0]);dof=int(f[1]);sf=float(f[3])
            except (ValueError,IndexError):continue
            if dof==3 and abs(abs(sf)-8000)<1e-5:loads.append((i,nid,sf))
    neg=[x for x in loads if x[2]<0]
    pos=[x for x in loads if x[2]>0]
    if len(neg)!=1 or len(pos)!=1:
        raise ValueError("Need exactly one negative and one positive 8000N Z point load")
    lines[neg[0][0]]=replacement(lines[neg[0][0]],{3:f"{negative:.6g}"})
    lines[pos[0][0]]=replacement(lines[pos[0][0]],{3:f"{positive:.6g}"})
    return "".join(lines),{"negative_node":neg[0][1],"positive_node":pos[0][1]}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--template",type=Path,default=ROOT/"templates/chassis_frame.k")
    p.add_argument("--dataset",type=Path,default=ROOT/"dataset")
    p.add_argument("--only",help="Only generate one run, e.g. Run001")
    p.add_argument("--dry-run",action="store_true")
    p.add_argument("--overwrite",action="store_true")
    args=p.parse_args()
    d=json.loads((ROOT/"doe.json").read_text())
    cases=list(itertools.product(d["thickness_mm"],d["force_negative_N"],d["force_positive_N"]))
    if len(cases)!=225 or cases[0]!=(4,-8000,8000):raise ValueError("Unexpected DoE")
    if not args.template.exists():raise FileNotFoundError("Copy verified chassis_frame.k to "+str(args.template))
    source=args.template.read_text(errors="replace")
    _,nodes=patch(source,4,-8000,8000)
    print("Validated nodes:",nodes,"cases:",len(cases))
    selected=[(f"Run{i:03d}",*case) for i,case in enumerate(cases,1)]
    if args.only:selected=[x for x in selected if x[0].lower()==args.only.lower()]
    if not selected:raise ValueError("No cases selected")
    full_features={};rows=[]
    for run,t,fn,fp in selected:
        result,_=patch(source,t,fn,fp)
        row={"run_id":run,"thickness_part_2":t,"force_negative_N":fn,"force_positive_N":fp,
             "thickness_scale":round(t/4,6),"force_negative_scale":round(abs(fn)/8000,6),
             "force_positive_scale":round(fp/8000,6),**nodes}
        full_features[run]={k:row[k] for k in ("thickness_part_2","force_negative_N","force_positive_N")}
        rows.append(row)
        if not args.dry_run:
            dest=args.dataset/run
            if dest.exists() and not args.overwrite:
                meta_path=dest/"parameters.json"
                deck_path=dest/"chassis_frame.k"
                if not meta_path.is_file() or not deck_path.is_file():
                    raise FileExistsError(str(dest)+" exists but lacks a matching generated deck")
                previous=json.loads(meta_path.read_text())
                if previous!=row or deck_path.read_text(errors="replace")!=result:
                    raise FileExistsError(str(dest)+" exists with different parameters/deck")
                print("KEEP existing",run)
                continue
            if dest.exists() and args.overwrite and any(dest.glob("d3plot*")):
                raise FileExistsError(str(dest)+" has solver results; refuse overwrite")
            dest.mkdir(parents=True,exist_ok=True)
            (dest/"chassis_frame.k").write_text(result)
            (dest/"parameters.json").write_text(json.dumps(row,indent=2)+"\n")
    if args.dry_run:
        print("First/last:",rows[0],rows[-1]);return
    with (args.dataset/"manifest.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    if not args.only:
        out=ROOT.parent.parent/"chassis_frame"/"global_features.json"
        out.write_text(json.dumps(full_features,indent=2)+"\n")
        print("Global features:",out)
    print("Generated",len(rows),"runs at",args.dataset)
if __name__=="__main__":main()
