"""Single local record per ticket. All transitions use the same named mutex and attempt."""
from pathlib import Path
import contextlib
import ctypes
import hashlib
import json
import os
import re
import sys
import time
import uuid

LOCAL=(Path(os.environ["LOCALAPPDATA"])/"CodexResearchCollab"/"collab-state-v1")
WAIT={"quota_exhausted","rate_limit","usage_unknown","quota","network","interrupted"}
TERMINAL={"cancelled","revoked","completed","verified","paused"}

def key(value):
    return hashlib.sha256(str(value).casefold().encode("utf-8")).hexdigest()

def folder(root):
    return LOCAL/key(Path(root).resolve())

def path_for(root,job):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}",job):
        raise ValueError("Invalid ticket id")
    return folder(root)/(key(job)+".pending.json")

@contextlib.contextmanager
def locked(path):
    """Only protect a transition. Never keep this lock while a worker runs or a project is audited."""
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateMutexW.argtypes=(ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p)
    k.CreateMutexW.restype=ctypes.c_void_p
    k.WaitForSingleObject.argtypes=(ctypes.c_void_p,ctypes.c_ulong)
    k.ReleaseMutex.argtypes=k.CloseHandle.argtypes=(ctypes.c_void_p,)
    h=k.CreateMutexW(None,False,"Local\\AgCollabJob_"+key(path))
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())
    owned=False
    try:
        owned=k.WaitForSingleObject(h,30000) in (0,128)
        if not owned:
            raise ValueError("Busy checkpoint. Retain for reconciliation")
        yield
    finally:
        if owned:
            k.ReleaseMutex(h)
        k.CloseHandle(h)

def atomic(path,row):
    path.parent.mkdir(exist_ok=True,parents=True)
    if path.resolve()!=path or str(path).startswith("\\"):
        raise ValueError("Require a local, unlinked checkpoint")
    temp=path.with_name(uuid.uuid4().hex+".tmp")
    with temp.open("x",encoding="utf-8") as f:
        json.dump(row,f,ensure_ascii=False,indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp,path)

def save(path,row):
    row["revision"]=row.get("revision",0)+1
    row["updated"]=int(time.time())
    atomic(path,row)

def load(path):
    # Windows readers can otherwise deny replacement or deletion. The mutex is reentrant.
    with locked(path):
        if path.stat().st_size>32768 or path.resolve()!=path:
            raise ValueError("Invalid checkpoint location or size")
        return json.loads(path.read_text(encoding="utf-8"))

def live(row):
    return row.get("schema")==2 and row.get("pending") is True and row.get("authorized") is True and row.get("stage") not in TERMINAL

def current(path,attempt,revision=None):
    if not path.is_file():
        raise ValueError("Inactive checkpoint")
    row=load(path)
    if not live(row) or not attempt or row.get("attempt")!=attempt or (revision is not None and revision!=row.get("revision")):
        raise ValueError("Inactive or stale checkpoint")
    return row

def lookup(root):
    out=[]
    for p in folder(root).glob("*.pending.json"):
        r=load(p)
        if live(r) and p==path_for(root,r["id"]):
            out.append(r)
    return out

def arm(row):
    if (row.get("stage") in WAIT and row.get("worker_stopped") and row.get("conversation_id") and
            LOCAL==(Path(os.environ["LOCALAPPDATA"])/"CodexResearchCollab"/"collab-state-v1")):
        import runpy
        return runpy.run_path(str(Path(__file__).with_name("power_resume.py")))["arm"]()

def validated(root,task,report,attempt):
    path=path_for(root,report["id"])
    old=current(path,attempt)
    cid=report.get("conversation_id") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID","")
    cid=str(uuid.UUID(cid)) if cid else ""
    if (old.get("conversation_id")!=cid or old.get("ticket")!=str(task) or old.get("root")!=str(root)
            or any(old.get(k)!=report[k] for k in ("ticket_sha256","id","mode","task_role","model","effort"))
            or old.get("allow_non_git")!=report.get("allow_non_git",False)
            or report.get("timeout",900)!=old.get("timeout",900)):
        raise ValueError("Wrong original conversation, ticket, timeout or permissions")
    if old.get("stage") not in WAIT or old.get("worker_stopped") is not True:
        raise ValueError("Already claimed or earlier work not reconciled")
    return old

def start(root,task,report,resume):
    path=path_for(root,report["id"])
    with locked(path):
        if resume:
            prev=validated(root,task,report,report.get("original_attempt"))
            if not prev.get("worktree_fingerprint") or prev["worktree_fingerprint"]!=report["worktree_fingerprint"]:
                raise ValueError("Worktree changed from authorized checkpoint")
            if prev.get("timer",{}).get("timer_state") in ("pending","reserved"):
                raise ValueError("Resolve outstanding native reservation before dispatch")
        elif path.exists():
            raise ValueError("Existing unfinished job. Use the original checkpoint")
        row={k:report[k] for k in ("id","ticket_sha256","mode","task_role","model","effort","worktree_fingerprint","git_before")}
        cid=report.get("conversation_id") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID","")
        row.update(schema=2,authorized=True,pending=True,root=str(root),ticket=str(task),
                   conversation_id=str(uuid.UUID(cid)) if cid else "",stage="checking",worker_stopped=False,
                   attempt=uuid.uuid4().hex,allow_non_git=report.get("allow_non_git",False),
                   timeout=report.get("timeout",900),first_anchor=report.get("first_anchor"),
                   timer={},notice=None,checked_at=None,quota_check={})
        if resume:
            row["prior_attempt"]=prev["attempt"]
            row["timer"]=prev.get("timer",{})
        save(path,row)
        report["attempt"]=row["attempt"]
        return row

def spawn_guard(root,report,factory):
    """Cancellation and actual process creation have a single order."""
    path=path_for(root,report["id"])
    with locked(path):
        row=current(path,report["attempt"])
        if row["stage"]!="checking":
            raise ValueError("Attempt already started")
        until=report.get("valid_until")
        if not until or time.time()>=until:
            raise ValueError("Usage expired at process creation. No worker started")
        row["stage"]="running"
        save(path,row)
        child=factory()
        report["worker_started"]=True
        return child

def settle(row,report):
    row.update(worker_stopped=not report.get("worker_started") or report.get("cli_exit") is not None,
               stage=report.get("status","interrupted"),reset_time=report.get("reset_time","unknown"),
               quota_check=report.get("quota_check",{}),notice=None,checked_at=None,refresh_used=False)
    if report.get("worker_started"):
        row["first_anchor"]=None
        if report.get("changed") or report.get("git_changed"):
            if row["stage"] in WAIT:
                row["stage"]="reconcile_changes"
                report["needs_reconciliation"]=True

def finish(root,report):
    path=path_for(root,report["id"])
    with locked(path):
        try:
            row=current(path,report.get("attempt"))
        except ValueError:
            return False
        if row.get("stage") not in ("checking","running"):
            return False
        settle(row,report)
        save(path,row)
    try:
        arm(row)
    except (OSError,ValueError,RuntimeError):
        report["listener"]="registration_failed_check_locally"
    return True

def defer(root,task,report,attempt):
    """A blocked preflight consumed neither an execution claim nor an attempt."""
    path=path_for(root,report["id"])
    with locked(path):
        row=validated(root,task,report,attempt)
        settle(row,report)
        report.update(attempt=attempt,worktree_fingerprint=row["worktree_fingerprint"],deferred=True)
        save(path,row)
    try:
        arm(row)
    except (OSError,ValueError,RuntimeError):
        report["listener"]="registration_failed_check_locally"

def close(root,job,action="cancelled",attempt=None):
    path=path_for(root,job)
    with locked(path):
        if not path.is_file():
            return False
        row=load(path)
        if row.get("id")!=job or action not in TERMINAL or (attempt is not None and row.get("attempt")!=attempt):
            raise ValueError("Stale transition")
        if action=="paused":
            row.update(authorized=False,stage=action)
            save(path,row)
        else:
            # Remove only our own pointer. No stale completion can recreate it.
            path.unlink()
        return True

if __name__=="__main__":
    try:
        if len(sys.argv)==3 and sys.argv[1]=="list":
            fields=("id","attempt","stage","authorized","worker_stopped","pending","notice","mode","model","effort",
                    "task_role","ticket_sha256","worktree_fingerprint","timeout","timer","quota_check","reset_time")
            records=[]
            for row in lookup(Path(sys.argv[2])):
                item={k:row.get(k) for k in fields}
                item["timer"]={k:v for k,v in item["timer"].items() if k!="handle"}
                records.append(item)
            print(json.dumps(records))
        elif len(sys.argv)==5 and sys.argv[1] in TERMINAL:
            print(json.dumps({"updated":close(Path(sys.argv[2]),sys.argv[3],sys.argv[1],sys.argv[4])}))
        else:
            raise ValueError()
    except (OSError,ValueError,KeyError,TypeError):
        sys.exit("Use list PROJECT or verified|cancelled|paused|revoked PROJECT JOB_ID ATTEMPT. Check original attempt.")
