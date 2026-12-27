"""On-demand Windows suspend/resume notification. Never sets a wake timer."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time
import uuid

kernel=c.WinDLL("kernel32",use_last_error=True)
power=c.WinDLL("powrprof",use_last_error=True)
P=c.c_void_p
D=c.c_ulong
CB=c.WINFUNCTYPE(D,P,D,P)
class Subscription(c.Structure):
    _fields_=[("Callback",CB),("Context",P)]
def win(lib,name,ret,*args):
    f=getattr(lib,name)
    f.argtypes=args
    f.restype=ret
    return f
reg=win(power,"PowerRegisterSuspendResumeNotification",D,D,P,c.POINTER(P))
unreg=win(power,"PowerUnregisterSuspendResumeNotification",D,P)
create=win(kernel,"CreateMutexW",P,P,c.c_int,c.c_wchar_p)
open_mutex=win(kernel,"OpenMutexW",P,D,c.c_int,c.c_wchar_p)
wait_one=win(kernel,"WaitForSingleObject",D,P,D)
release=win(kernel,"ReleaseMutex",c.c_int,P)
close=win(kernel,"CloseHandle",c.c_int,P)
event=win(kernel,"CreateEventW",P,P,c.c_int,c.c_int,c.c_wchar_p)
signal=win(kernel,"SetEvent",c.c_int,P)
wait=win(kernel,"WaitForMultipleObjects",D,D,c.POINTER(P),c.c_int,D)
changes=win(kernel,"FindFirstChangeNotificationW",P,c.c_wchar_p,c.c_int,D)
advance=win(kernel,"FindNextChangeNotification",c.c_int,P)
end=win(kernel,"FindCloseChangeNotification",c.c_int,P)
base=Path(__file__).resolve().parent
start=runpy.run_path(str(base/"startup.py"))
INDEX=start["INDEX"]
registry=runpy.run_path(str(base/"local_state.py"))

def pending(root):
    if not start["enabled"]():
        return False
    for path in root.glob("*/*.pending.json"):
        try:
            row=registry["load"](path)
            if start["eligible"](row,path,0,ignore_time=True):
                return True
        except (KeyError,TypeError,ValueError,OSError):
            pass
    return False

def owner_path(root):
    return root/".listener-generation"

def mutex_name(root):
    return "Local\\AgCollabPower_"+hashlib.sha256(str(root).casefold().encode()).hexdigest()

def identity(root):
    # In-memory only. A rotated CSRF token on the same address is a different instance.
    values=(os.getenv("ANTIGRAVITY_LS_ADDRESS",""),os.getenv("ANTIGRAVITY_CSRF_TOKEN",""))
    suffix=hashlib.sha256("\0".join(values).encode()).hexdigest()
    return mutex_name(root)+"_"+suffix

def live_mutex(name):
    h=open_mutex(0x00100000,False,name)
    if h:
        close(h)
    return bool(h)

def owns(root,generation):
    if not generation:
        return True
    try:
        with registry["locked"](owner_path(root)):
            return owner_path(root).read_text(encoding="ascii")==generation
    except OSError:
        return False

def arm(rebind=False):
    if not pending(INDEX):
        return False
    exe=Path(sys.executable)
    if not exe.is_file():
        raise ValueError("Local Python unavailable")
    owner=owner_path(INDEX)
    with registry["locked"](owner):
        if not pending(INDEX):
            return False
        running=live_mutex(mutex_name(INDEX))
        if running and (live_mutex(identity(INDEX)) or not rebind or not start["ls_ready"]()):
            return False
        # A random local generation is the only handoff datum on disk. The existing
        # index change notification releases the old worker. No polling or new watcher.
        generation=uuid.uuid4().hex
        tmp=owner.with_suffix("."+generation+".tmp")
        tmp.write_text(generation,encoding="ascii")
        os.replace(tmp,owner)
        env=dict(os.environ,CODEX_COLLAB_GENERATION=generation)
        subprocess.Popen([str(exe),"-I","-B","-S","-X","utf8",str(base/"power_resume.py")],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,cwd=str(base),
            creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP,env=env)
        return True

def serve(root,trigger,emit=lambda event:None,simulate=None):
    if not pending(root):
        return "idle"
    generation=os.environ.get("CODEX_COLLAB_GENERATION") if root==INDEX and __name__=="__main__" else None
    if not owns(root,generation):
        return "superseded"
    mutex=create(None,False,mutex_name(root))
    if not mutex:
        raise c.WinError(c.get_last_error())
    if not generation and c.get_last_error()==183:
        close(mutex)
        return "duplicate"
    if wait_one(mutex,180000 if generation else 0) not in (0,128):
        close(mutex)
        return "duplicate"
    if not owns(root,generation):
        release(mutex)
        close(mutex)
        return "superseded"
    instance=create(None,False,identity(root))
    wake=event(None,False,False,None)
    watch=changes(str(root),True,0x01|0x02|0x10)
    handle=P()
    @CB
    def notify(context,kind,setting):
        if kind==0x12:
            signal(wake)
        return 0
    params=Subscription(notify,None)
    try:
        if not wake or watch in (None,P(-1).value):
            raise c.WinError(c.get_last_error())
        err=reg(2,c.byref(params),c.byref(handle))
        if err:
            raise c.WinError(err)
        emit("registered")
        if simulate:
            simulate(notify)
        while owns(root,generation) and pending(root):
            result=wait(2,(P*2)(wake,watch),False,10000 if simulate else 0xffffffff)
            if result==0:
                if owns(root,generation) and pending(root):
                    trigger()
            elif result==1:
                if not advance(watch):
                    raise c.WinError(c.get_last_error())
            else:
                raise RuntimeError("Power notification wait failed")
        return "stopped"
    finally:
        if handle.value:
            if unreg(handle)==0:
                emit("unregistered")
        if watch not in (None,P(-1).value):
            end(watch)
        if wake:
            close(wake)
        if instance:
            close(instance)
        release(mutex)
        close(mutex)
        if generation and not sys.exc_info()[0]:
            with registry["locked"](owner_path(root)):
                if owns(root,generation):
                    if pending(root):
                        arm()
                    else:
                        owner_path(root).unlink(missing_ok=True)

if __name__=="__main__":
    serve(INDEX,lambda:start["run"]())
