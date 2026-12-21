"""Periodic Git updater for a separately managed EasyLearn service.

Run this as a dedicated service/process on both master and workers. It only performs
fast-forward updates from the configured branch, installs declared Python requirements,
then asks the OS service manager to restart the EasyLearn service.
"""
import os, subprocess, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BRANCH=os.getenv("EL_UPDATE_BRANCH","main")
INTERVAL=int(os.getenv("EL_UPDATE_INTERVAL","300"))
SERVICE=os.getenv("EL_SERVICE_NAME","")
PLATFORM=sys.platform

def run(args):
    return subprocess.run(args,cwd=ROOT,check=True,capture_output=True,text=True)

def update_once():
    run(["git","fetch","origin",BRANCH])
    local=run(["git","rev-parse","HEAD"]).stdout.strip()
    remote=run(["git","rev-parse",f"origin/{BRANCH}"]).stdout.strip()
    if local==remote:
        return False
    # Refuse non-fast-forward rewrites. Operators must resolve these manually.
    run(["git","merge-base","--is-ancestor","HEAD",f"origin/{BRANCH}"])
    run(["git","merge","--ff-only",f"origin/{BRANCH}"])
    req=ROOT/"requirements.txt"
    if req.exists():
        run([sys.executable,"-m","pip","install","-r",str(req)])
    if SERVICE:
        if PLATFORM=="win32":
            run(["sc.exe","stop",SERVICE])
            time.sleep(3)
            run(["sc.exe","start",SERVICE])
        else:
            run(["systemctl","restart",SERVICE])
    return True

def main():
    while True:
        try:
            if update_once(): print("EasyLearn update applied.")
        except subprocess.CalledProcessError as e:
            print("Updater error:",e.stderr or e.stdout or str(e))
        except Exception as e:
            print("Updater error:",e)
        time.sleep(INTERVAL)

if __name__=="__main__": main()
