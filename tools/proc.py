"""Start programs: detached, or measured for peak RAM; find the right one on Windows; and see which use the most memory.

Usage: proc.py LOG CMD... starts CMD detached and exits; output is added to LOG ("" drops it)."""
import ctypes
import functools
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

POLL_S, IDLE_POLLS = 5, 60  # processes left behind that stay under 1% of a core for this many polls are helpers, not work


def exe(name):
    """On Windows `bash` would find WSL's in System32 first; prefer Git's, which the job scripts are written for."""
    if os.name == "nt" and name in ("bash", "sh") and (git := shutil.which("git")):
        b = Path(git).resolve().parents[1] / "bin" / "bash.exe"
        if b.is_file():
            return str(b)
    return shutil.which(name) or (sys.executable if name == "python" else name)    # some systems have only python3


def pid_alive(pid):
    """True, False, or None when it cannot be told."""
    if not pid:
        return None
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return False
        except PermissionError:      # alive, owned by another user
            return True
        return True
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False if ctypes.GetLastError() == 87 else None  # invalid PID vs access denied
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259 if ok else None                             # STILL_ACTIVE


class _ProcessInfo(ctypes.Structure):
    """The head of SYSTEM_PROCESS_INFORMATION."""
    _fields_ = [("next", ctypes.c_uint32), ("threads", ctypes.c_uint32), ("times", ctypes.c_int64 * 6),
                ("name_bytes", ctypes.c_uint16), ("name_max", ctypes.c_uint16), ("name", ctypes.c_void_p),
                ("priority", ctypes.c_int32), ("pid", ctypes.c_size_t), ("parent", ctypes.c_size_t),
                ("handles", ctypes.c_uint32), ("session", ctypes.c_uint32), ("key", ctypes.c_size_t),
                ("peak_virtual", ctypes.c_size_t), ("virtual", ctypes.c_size_t), ("faults", ctypes.c_uint32),
                ("peak_working_set", ctypes.c_size_t), ("working_set", ctypes.c_size_t)]


def _windows_processes():
    """One call to the kernel: `tasklist` can take over 10 s on a busy machine."""
    size, status = ctypes.c_ulong(1 << 20), 0xC0000004      # STATUS_INFO_LENGTH_MISMATCH: the buffer is too small
    while status == 0xC0000004:
        buf = ctypes.create_string_buffer(size.value + (1 << 16))
        status = ctypes.windll.ntdll.NtQuerySystemInformation(5, buf, len(buf), ctypes.byref(size)) & 0xFFFFFFFF
    at, rows = 0, []
    while not status:
        p = _ProcessInfo.from_buffer(buf, at)
        rows.append((p.pid, p.parent, ctypes.wstring_at(p.name, p.name_bytes // 2) if p.name else "idle", p.working_set / 2 ** 30))
        if not p.next:
            break
        at += p.next
    return rows


def processes(run=subprocess.run, nt=os.name == "nt"):
    """[(pid, parent pid, program, GB of RAM)] of everything running; empty when the system won't say."""
    if nt:
        return _windows_processes()
    try:
        out = run(["ps", "-axo", "pid=,ppid=,rss=,comm="], capture_output=True, text=True, errors="replace", timeout=5,
                  check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    rows = [r for ln in out.splitlines() if len(r := ln.split(None, 3)) == 4]
    return [(int(pid), int(parent), os.path.basename(name), int(kb) / 2 ** 20) for pid, parent, kb, name in rows]


def by_program(rows, n=5):
    """[(program, processes, GB)] of the biggest users in `processes()` rows, processes of one name added up."""
    used = {}
    for _, _, name, gb in rows:
        count, total = used.get(name, (0, 0))
        used[name] = count + 1, total + gb
    return [(name, count, round(gb, 1)) for name, (count, gb) in sorted(used.items(), key=lambda x: -x[1][1])[:n]]


def top_memory(n=5, **kw):
    return by_program(processes(**kw), n)


def tree(root, rows):
    """`root` and every process under it in `processes()` rows."""
    seen, todo = set(), [root]
    while todo:
        if (pid := todo.pop()) not in seen:
            seen.add(pid)
            todo += [r[0] for r in rows if r[1] == pid]
    return seen


# reads {line, cwd, env} on stdin, so the environment (it can hold tokens) is in no file or command line
WMI_START = """$ErrorActionPreference = 'Stop'
$j = [Console]::In.ReadToEnd() | ConvertFrom-Json
$s = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{
    CreateFlags = [uint32]8; ShowWindow = [uint16]0; EnvironmentVariables = [string[]]$j.env }
$r = Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{
    CommandLine = $j.line; CurrentDirectory = $j.cwd; ProcessStartupInformation = $s }
exit $r.ReturnValue"""


def _spawn_by_wmi(cmd, cwd, out, env):
    """Have Windows' own service start `cmd`, outside the caller's job object; False if it could not."""
    log = os.path.abspath(out.name) if hasattr(out, "name") else ""     # an open handle cannot cross, its path can
    line = subprocess.list2cmdline([sys.executable, os.path.abspath(__file__), log, *map(str, cmd)])
    ask = json.dumps(dict(line=line, cwd=os.path.abspath(cwd or "."),
                          env=[f"{k}={v}" for k, v in (os.environ if env is None else env).items()]))
    try:
        return not subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", WMI_START], input=ask, text=True,
                                  capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW).returncode
    except (OSError, subprocess.TimeoutExpired):
        return False


def no_popups():
    """For a background program without a console: what it starts from now on opens no terminal window."""
    if os.name == "nt":
        subprocess.Popen.__init__ = functools.partialmethod(subprocess.Popen.__init__, creationflags=subprocess.CREATE_NO_WINDOW)


def spawn(cmd, cwd=None, out=subprocess.DEVNULL, env=None):
    """Start `cmd` so it outlives this shell and the agent's tool call."""
    kw = dict(stdin=subprocess.DEVNULL, stdout=out, stderr=out, close_fds=True, cwd=cwd, env=env)
    if os.name != "nt":
        subprocess.Popen(cmd, start_new_session=True, **kw)
        return
    # a hidden console, not none: what `cmd` starts then opens no window of its own
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:    # out of the caller's job object, which may kill its processes when the tool call or session ends
        subprocess.Popen(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
    except PermissionError:    # the job object forbids leaving it
        if not _spawn_by_wmi(cmd, cwd, out, env):
            print(f"{cmd[0]} may be stopped when this session ends: Windows would not start it outside", file=sys.stderr)
            subprocess.Popen(cmd, creationflags=flags, **kw)


def run_measured(cmd, cwd, out, outlived=None, stop=None):
    """(first process's exit code, peak RAM in GB: the whole tree on Windows, its largest process on POSIX; or None).

    On Windows, `outlived(rc, left)` asks to wait for the processes the first one left behind, and hears how many remain.
    Once `stop()` is true the whole tree is killed (on POSIX, the command's session).
    """
    if os.name != "nt":
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=bool(stop))
        # this child only: RUSAGE_CHILDREN keeps the peak of every earlier one
        while not (ended := os.wait4(proc.pid, os.WNOHANG if stop else 0))[0]:
            if stop():
                os.killpg(proc.pid, signal.SIGKILL)
            time.sleep(0.2)
        _, status, used = ended
        proc.returncode = os.waitstatus_to_exitcode(status)
        return proc.returncode, used.ru_maxrss / (2 ** 30 if sys.platform == "darwin" else 2 ** 20)    # bytes on macOS
    k, job = _kernel32(), None
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW | 0x4)   # suspended until it is in the job
    try:
        job = k.CreateJobObjectW(None, None)
        if not (job and k.AssignProcessToJobObject(job, int(proc._handle))):
            job = None
    finally:
        k.NtResumeProcess(int(proc._handle))
        while stop:
            try:
                proc.wait(0.5)
                break
            except subprocess.TimeoutExpired:
                if stop():
                    k.TerminateJobObject(job, 1) if job else proc.kill()
        rc = proc.wait()
    if not job:
        return rc, None
    if outlived:
        _wait_for_rest(k, job, lambda left: outlived(rc, left), stop)
    info = _JobInfo()
    ok = k.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), None)  # extended limit info
    k.CloseHandle(job)
    return rc, info.PeakJobMemoryUsed / 2 ** 30 if ok else None


def _wait_for_rest(k, job, tell, stop):
    """Until the job has no process left or the rest sit idle; `tell` gets the count at each poll."""
    info, used, idle = _JobAccounting(), None, 0

    def left():
        ok = k.QueryInformationJobObject(job, 1, ctypes.byref(info), ctypes.sizeof(info), None)
        return info.ActiveProcesses if ok else 0
    for _ in range(10):    # a console host closes just after the last program does
        if not left():
            return
        time.sleep(0.1)
    while (n := left()) or used is not None:
        if stop and stop():
            k.TerminateJobObject(job, 1)
        tell(n)
        cpu = info.TotalUserTime + info.TotalKernelTime    # in 100 ns
        # polls, not time: a laptop asleep is not an idle job
        idle = idle + 1 if used is not None and cpu - used < POLL_S * 1e5 else 0
        if not n or idle >= IDLE_POLLS:
            return
        used = cpu
        time.sleep(POLL_S)


def _kernel32():
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    k.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
    k.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.NtResumeProcess = ctypes.WinDLL("ntdll").NtResumeProcess
    k.NtResumeProcess.argtypes = (wintypes.HANDLE,)
    return k


class _JobAccounting(ctypes.Structure):
    """JOBOBJECT_BASIC_ACCOUNTING_INFORMATION."""
    _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                ("TotalPageFaultCount", ctypes.c_uint32), ("TotalProcesses", ctypes.c_uint32),
                ("ActiveProcesses", ctypes.c_uint32), ("TotalTerminatedProcesses", ctypes.c_uint32)]


class _JobInfo(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION."""
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32),
                *[(f"Io{i}", ctypes.c_uint64) for i in range(6)], ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


if __name__ == "__main__":
    with open(sys.argv[1] or os.devnull, "a") as log_file:
        subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, stdout=log_file, stderr=log_file,
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
