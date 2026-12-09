#!/usr/bin/env python3
"""Run LS-DYNA SMP sequentially with NCPU=8 per run, verify termination."""
import argparse,json,os,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--solver",required=True,help="Native LS-DYNA SMP executable")
    p.add_argument("--dataset",type=Path,default=ROOT/"dataset")
    p.add_argument("--only",help="Run001")
    p.add_argument("--cpus",type=int,default=8)
    p.add_argument("--dry-run",action="store_true")
    p.add_argument("--rerun",action="store_true")
    a=p.parse_args()
    folders=sorted(q for q in a.dataset.glob("Run[0-9][0-9][0-9]") if q.is_dir())
    if a.only:folders=[q for q in folders if q.name.lower()==a.only.lower()]
    if not folders:raise SystemExit("No generated cases")
    errors=[]
    for q in folders:
        status_file=q/"solver_status.json"
        if status_file.is_file() and not a.rerun:
            status=json.loads(status_file.read_text())
            if status.get("success"):print("SKIP",q.name);continue
        cmd=[a.solver,"i=chassis_frame.k",f"ncpu={a.cpus}","o=d3hsp"]
        print(q.name,cmd,"cwd",q)
        if a.dry_run:continue
        env=os.environ.copy();env["OMP_NUM_THREADS"]=str(a.cpus);env["MKL_NUM_THREADS"]=str(a.cpus)
        with (q/"solver.log").open("w") as f:
            completed=subprocess.run(cmd,cwd=q,env=env,stdout=f,stderr=subprocess.STDOUT,check=False)
        normal=any(p.is_file() and re.search("normal\\s+termination",p.read_text(errors="replace"),re.I)
                   for p in [q/"d3hsp",q/"messag",q/"solver.log"])
        results=sorted(p.name for p in q.glob("d3plot*") if p.is_file())
        success=completed.returncode==0 and bool(normal) and bool(results)
        status={"run_id":q.name,"returncode":completed.returncode,"normal_termination":bool(normal),
                "d3plot_files":results,"success":success}
        status_file.write_text(json.dumps(status,indent=2)+"\n")
        print("OK" if success else "FAILED",q.name)
        if not success:errors.append(q.name)
    if errors:raise SystemExit("Failed: "+", ".join(errors))
if __name__=="__main__":main()
