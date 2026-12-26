"""One pass on local app startup. No imports from the skill, login or network on idle."""
from datetime import datetime
import hashlib
import json
import runpy
import ctypes
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
enabled = runpy.run_path(str(Path(__file__).with_name("collab_switch.py")))["enabled"]

INDEX=(Path(os.environ["LOCALAPPDATA"])/"CodexResearchCollab"/"collab-state-v1")
SCRIPTS=Path.home()/".agents/skills/codex-research-collab/scripts"
NOTICE="Local collaboration checkpoint ready. Read codex-research-collab recovery rules. Verify current user authorization and unfinished work before resuming the original ticket. Report status. Do not redispatch duplicates."
def key(s):
    return hashlib.sha256(str(s).casefold().encode()).hexdigest()

def preview(j,usage=False):
    ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    cmd=[str(ps),"-NoProfile","-NonInteractive","-File",str(SCRIPTS/"invoke-codex.ps1"),
         "-Project",j["root"],"-TaskFile",j["ticket"],"-TaskRole",j["task_role"],"-Mode",j["mode"],"-Model",j["model"]]
    cmd+=["-UserNamedMode" if j["effort"] in ("ultra","persistent") else "-Effort",j["effort"]]
    if j.get("allow_non_git"):
        cmd.append("-AllowNonGit")
    if usage:
        cmd+=["-CheckUsage","-Authorized","-PrivacyChecked"]
    else:
        cmd+=["-Audit"]
    result=subprocess.run(cmd,capture_output=True,timeout=65,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode!=0 and not (usage and result.returncode==6):
        return {}
    return json.loads(result.stdout.decode("utf-8-sig"))

def ls_ready():
    # Only a local, client-provided LS. Do not store or echo the address or CSRF secret.
    address=os.getenv("ANTIGRAVITY_LS_ADDRESS","").strip()
    match=re.fullmatch(r"(?i)(?:https?://)?(?:localhost|127\.0\.0\.1|\[::1\]):(\d{1,5})/?",address)
    return bool(match and 0<int(match[1])<65536 and os.getenv("ANTIGRAVITY_CSRF_TOKEN","").strip())

def notify(cid,attempts=()):
    if not enabled():
        return None
    # Three outcomes: sent, known not sent (None), unknown (False). Never retry an ambiguous send.
    if not ls_ready() or not all(re.fullmatch("[a-f0-9]{32}",v) for v in attempts):
        return None
    api=Path.home()/".gemini/antigravity/bin/agentapi.bat"
    if not api.is_file():
        return None
    try:
        reply=subprocess.run([str(api),"send-message",str(uuid.UUID(cid)),NOTICE+" Local attempts "+" ".join(attempts)],
            capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return None
    if reply.returncode==0:
        return True
    diagnostic=(reply.stderr+b"\n"+reply.stdout).decode("utf-8","ignore").lower()
    known=("antigravity_ls_address is not set","antigravity_csrf_token is not set","connection refused",
           "actively refused","connectex: no connection","wsaeconnrefused","econnrefused",
           "invalid csrf token","csrf token mismatch","missing csrf token","csrf token is invalid")
    if any(msg in diagnostic for msg in known) or re.search(r"\bdial tcp\b.{0,140}(?:i/o timeout|connectex:|10061)",diagnostic):
        return None
    return False

def eligible(j,file,now,ignore_time=False):
    if not j.get("worktree_fingerprint") and not j.get("first_anchor"):
        return False
    if (j.get("schema")!=2 or j.get("notice") or j.get("pending") is not True or j.get("authorized") is not True or j.get("worker_stopped") is not True
        or j.get("stage") not in ("quota_exhausted","rate_limit","usage_unknown","quota","network","interrupted")
        or not re.fullmatch("[0-9a-f]{32}",j.get("attempt",""))):
        return False
    if str(uuid.UUID(j["conversation_id"]))!=j["conversation_id"]:
        return False
    if file.name!=key(j["id"])+".pending.json" or file.parent.name!=key(j["root"]):
        return False
    reset=j.get("reset_time")
    if not ignore_time:
        if reset and reset!="unknown" and datetime.fromisoformat(reset).timestamp()>now:
            return False
        obs=j.get("quota_check",{})
        if obs.get("state")=="quota_exhausted" and type(obs.get("reset_at"))==int and now<obs["reset_at"]:
            return False
    for name in ("root","ticket"):
        p=Path(j[name])
        if not p.is_absolute() or str(p).startswith("\\") or p.resolve()!=p:
            return False
    return Path(j["root"]).is_dir() and Path(j["ticket"]).is_file()


def _scan(index=INDEX,check=preview,send=notify,now=None,only=None):
    stamp=now if now is not None else time.time()
    stats={"pending":0,"checked":0,"notified":0,"held":0}
    if not index.is_dir():
        return stats
    reg=runpy.run_path(str(Path(__file__).with_name("local_state.py")))
    quotas={}
    batches={}
    for file in index.glob("*/*.pending.json"):
        try:
            j=reg["load"](file)
            cid=j["conversation_id"]
            attempt=j["attempt"]
            target={"id":j["id"],"attempt":attempt}
            if only and only[:3]!=(cid,j["id"],attempt):
                continue
            refresh=bool(only and only[3]=="refresh")
            if not eligible(j,file,stamp,ignore_time=bool(only)):
                continue
            stats["pending"]+=1
            with reg["locked"](file):
                j=reg["current"](file,attempt,j["revision"])
                timer=j.get("timer",{})
                if only and only[3]=="timer":
                    _,_,_,_,when,handle=only
                    if (timer.get("timer_state")!="pending" or timer.get("last_reset_at")!=when
                            or not handle or handle!=timer.get("handle") or stamp<when):
                        stats["held"]+=1
                        continue
                    timer["timer_state"]="fired"
                    reg["save"](file,j)
                    stats["fired"]=target
                last=j.get("checked_at")
                obs=j.get("quota_check",{})
                fresh=type(obs.get("read_at"))==int and 0<=stamp-obs["read_at"]<120
                if only and not refresh and fresh and obs.get("state")=="quota_exhausted" and (obs.get("reset_at") or 0)>stamp:
                    stats.setdefault("recheck",[]).append(dict(target,quota_check=obs))
                    continue
                if refresh:
                    if timer.get("timer_state") not in (None,"fired","cancelled") or j.get("refresh_used"):
                        stats["held"]+=1
                        continue
                    if fresh and obs.get("state")=="quota_exhausted" and (obs.get("reset_at") or 0)>stamp:
                        stats.setdefault("recheck",[]).append(dict(target,quota_check=obs))
                        continue
                if last is not None and 0<=stamp-last<45:
                    if only and fresh and obs.get("state")=="quota_exhausted":
                        stats.setdefault("recheck",[]).append(dict(target,quota_check=obs))
                    continue
                j["checked_at"]=stamp
                j["refresh_used"]=refresh
                reg["save"](file,j)
            model=j["model"]
            if model not in quotas:
                stats["checked"]+=1
                quotas[model]=check(j,True)
            status=quotas[model]
            observation=status.get("quota_check",{})
            with reg["locked"](file):
                j=reg["current"](file,attempt,j["revision"])
                j["quota_check"]=observation
                if status.get("billing")=="quota_exhausted":
                    j["stage"]="quota_exhausted"
                    when=observation.get("reset_at")
                    j["reset_time"]=datetime.fromtimestamp(when).astimezone().isoformat() if type(when)==int and when>stamp else "unknown"
                    if only:
                        stats.setdefault("recheck",[]).append(dict(target,quota_check=observation))
                elif status.get("billing")=="included_available":
                    j["reset_time"]="unknown"
                reg["save"](file,j)
            if status.get("billing")!="included_available":
                stats["held"]+=1
                continue
            if not j.get("worktree_fingerprint") and not j.get("first_anchor"):
                stats["held"]+=1
                continue
            if status.get("valid_until") and time.time()>=status["valid_until"]:
                stats["held"]+=1
                continue
            report=check(j,False)
            if report.get("status")!="preview" or any(report.get(k)!=j[k] for k in
                    ("ticket_sha256","model","effort","mode","task_role","id")):
                stats["held"]+=1
                continue
            with reg["locked"](file):
                j=reg["current"](file,attempt,j["revision"])
                fingerprint=report.get("worktree_fingerprint")
                if not j.get("worktree_fingerprint"):
                    if not fingerprint or not j.get("first_anchor") or report.get("first_anchor")!=j["first_anchor"]:
                        stats["held"]+=1
                        continue
                    j.update(worktree_fingerprint=fingerprint,git_before=report.get("git_before"),first_audited=True)
                elif fingerprint!=j["worktree_fingerprint"]:
                    stats["held"]+=1
                    continue
                if status.get("valid_until") and time.time()>=status["valid_until"]:
                    # A long audit must not confer permission to wake on an expired observation.
                    stats["checked"]+=1
                    late=True
                else:
                    late=False
                reg["save"](file,j)
            if late:
                status=quotas[model]=check(j,True)
                with reg["locked"](file):
                    j=reg["current"](file,attempt,j["revision"])
                    j["quota_check"]=status.get("quota_check",{})
                    reg["save"](file,j)
                if status.get("billing")!="included_available" or time.time()>=status.get("valid_until",0):
                    if only and status.get("billing")=="quota_exhausted":
                        stats.setdefault("recheck",[]).append(dict(target,quota_check=j["quota_check"]))
                    stats["held"]+=1
                    continue
            batches.setdefault(cid,[]).append((file,j,target,status.get("valid_until")))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,subprocess.SubprocessError):
            stats["held"]+=1
    for cid,group in batches.items():
        claimed=[]
        for file,j,target,expiry in group:
            try:
                with reg["locked"](file):
                    current=reg["current"](file,j["attempt"],j["revision"])
                    if current.get("notice") or (expiry and time.time()>=expiry):
                        stats["held"]+=1
                        continue
                    current["notice"]="attempted"
                    reg["save"](file,current)
                    claimed.append((file,current,target))
            except (OSError,ValueError,TypeError,KeyError):
                stats["held"]+=1
        if not claimed:
            continue
        try:
            outcome=send(cid,[j["attempt"] for f,j,t in claimed]) if send is notify else send(cid)
        except (OSError,subprocess.SubprocessError):
            outcome=False
        if outcome:
            stats["notified"]+=1
            stats.setdefault("ready",[]).extend(t for f,j,t in claimed)
        else:
            stats["held"]+=len(claimed)
            if outcome is None:  # No client command was started.
                for f,row,_ in claimed:
                    try:
                        with reg["locked"](f):
                            r=reg["current"](f,row["attempt"],row["revision"])
                            r["notice"]=None
                            r["checked_at"]=None
                            reg["save"](f,r)
                    except (ValueError,OSError):
                        pass
    return stats

def run(index=INDEX,check=preview,send=notify,now=None,only=None):
    if not enabled():
        return {"disabled": True, "checked": 0, "notified": 0}
    if not index.is_dir():
        return {"pending":0,"checked":0,"notified":0,"held":0}
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateMutexW.argtypes=(ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p)
    k.CreateMutexW.restype=ctypes.c_void_p
    k.CloseHandle.argtypes=(ctypes.c_void_p,)
    k.WaitForSingleObject.argtypes=(ctypes.c_void_p,ctypes.c_ulong)
    k.ReleaseMutex.argtypes=(ctypes.c_void_p,)
    handle=k.CreateMutexW(None,False,"Local\\AgCollabCheck_"+key(index))
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    owned=False
    try:
        # A native timer may arrive while the startup path is reading usage.
        # Wait for that result once, without polling or a second wake.
        owned=k.WaitForSingleObject(handle,65000 if only else 0) in (0,128)
        if not owned:
            return {"pending":0,"checked":0,"notified":0,"held":0,"locked":True}
        return _scan(index,check,send,now,only)
    finally:
        if owned:
            k.ReleaseMutex(handle)
        k.CloseHandle(handle)

def selected(args):
    action,cid,job,attempt,*extra=args
    cid=str(uuid.UUID(cid))
    if not re.fullmatch("[0-9a-f]{32}",attempt) or not re.fullmatch("[a-zA-Z0-9_-]{1,48}",job):
        raise ValueError("Invalid target")
    if action=="timer" and len(extra)==2:
        binding=(cid,job,attempt,action,int(extra[0]),extra[1])
    elif action=="refresh" and not extra:
        binding=(cid,job,attempt,action)
    else:
        raise ValueError("Expected timer CID JOB ATTEMPT RESET HANDLE or refresh CID JOB ATTEMPT")
    return run(send=lambda value:value==cid,only=binding)

if __name__=="__main__":
    try:
        stats=selected(sys.argv[1:]) if len(sys.argv)>1 else run()
        if enabled() and INDEX.is_dir() and any(INDEX.glob("*/*.pending.json")):
            runpy.run_path(str(Path(__file__).with_name("power_resume.py")))["arm"](rebind=len(sys.argv)==1)
        print("collab-startup-v2",json.dumps(stats),flush=True)
    except (ValueError,OSError,TypeError):
        sys.exit("Invalid or unavailable local checkpoint. Retain and verify the original task.")
