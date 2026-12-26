"""One reservation per job and later quota window. Only Antigravity creates the real timer."""
import json

import re

from pathlib import Path
import runpy
import sys
import time
import uuid

local=runpy.run_path(str(Path(__file__).with_name("local_state.py")))

def transition(old,action,now,when,handle="",active=True):
    state=old.get("timer_state","none")
    last=old.get("last_reset_at",0)
    if not active:
        raise ValueError("No active authorization")
    if action=="reserve":
        if state not in ("none","fired","cancelled") or type(when)!=int or not max(last,now)<when<now+366*86400:
            raise ValueError("Duplicate, overdue, unknown or unresolved timer")
        return dict(last_reset_at=when,timer_state="reserved",duration_seconds=when-now+60)
    if when!=last or (action,state) not in {("pending","reserved"),("failed","reserved"),("fired","pending"),("cancelled","pending")}:
        raise ValueError("Invalid timer transition")
    if action=="pending" and (not handle or not re.fullmatch(r"(?:[a-fA-F0-9-]{36}/task-[a-zA-Z0-9_.:-]{1,128}|[a-zA-Z0-9_.:-]{1,160})",handle)):
        raise ValueError("Confirm native Pending and provide its id")
    if action=="fired" and now<last:
        raise ValueError("Premature wake")
    return dict(last_reset_at=last,timer_state=action,handle=handle or old.get("handle",""))

def apply(root,job,cid,action,when,handle="",*,attempt):
    if action in ("reserve", "pending", "fired"):
        runpy.run_path(str(Path(__file__).with_name("collab_switch.py")))["require_enabled"]()
    if "/" in handle and not handle.startswith(str(uuid.UUID(cid))+"/task-"):
        raise ValueError("Timer belongs to a different conversation")
    path=local["path_for"](root,job)
    with local["locked"](path):
        row=local["current"](path,attempt)
        old=row.get("timer",{})
        if not (row["id"]==job and row["root"]==str(Path(root).resolve()) and
                row["conversation_id"]==str(uuid.UUID(cid)) and row.get("worker_stopped") is True and
                row["stage"] in local["WAIT"]):
            raise ValueError("Wrong job, conversation or state")
        if action in ("fired","cancelled") and (not handle or handle!=old.get("handle")):
            raise ValueError("Wrong native timer")
        if action=="reserve":
            if row.get("notice"):
                raise ValueError("Already notified")
            evidence=row.get("quota_check",{})
            if (evidence.get("state")!="quota_exhausted" or evidence.get("reset_at")!=when or
                    type(evidence.get("read_at"))!=int or not 0<=time.time()-evidence["read_at"]<120):
                raise ValueError("Missing fresh evidence; refresh this attempt once")
        result=transition(old,action,int(time.time()),when,handle)
        row["timer"]=result
        local["save"](path,row)
        return {k:v for k,v in result.items() if k!="handle"}

if __name__=="__main__":
    try:
        root,job,cid,attempt,action,stamp,*opt=sys.argv[1:]
        if action not in ("reserve","pending","failed","cancelled") or len(opt)>1:
            raise ValueError("Use startup.py timer to record and process a real wake in one operation")
        print(json.dumps(apply(root,job,cid,action,int(stamp),*opt,attempt=attempt)))
    except (ValueError,OSError,KeyError,TypeError) as e:
        print(json.dumps({"hold":True,"reason":str(e) if type(e)==ValueError and str(e).startswith(("Wrong ","Missing fresh","Duplicate,","Invalid timer","Already ","Inactive ","Timer belongs","Confirm native","Premature ","Use startup")) else "Invalid timer request"}))
        sys.exit(2)
