# Jobs: running heavy work without running out of memory

The list of every tool is in [../README.md](../README.md).

## slots.py

A job takes a slot of its class (light <= 4, medium <= 2 unless `SLOTS_MEDIUM_LIMIT` raises it, heavy <= 1 at once) and reserves its peak RAM. It starts
only if its class has a free slot, all reservations fit in physical RAM minus 4 GB, free RAM now (on Windows, at most what it can still promise) is at least its
peak plus a margin (`SLOTS_MARGIN_GB`, default 2; slots taken in the last 5 minutes count against free RAM, since
their jobs may not have allocated yet), and, for medium, no heavy job runs while free RAM is under
`SLOTS_MEDIUM_MIN_FREE_GB` (default 4). The folder is `SLOTS_DIR` or the config's `slots_dir`. Holders are files in
`slots/<id>.json`; admission drops a holder whose PID exited, or a PID-less holder after twice its estimate.
A live or inaccessible PID stays reserved even when overdue. Status views mark stale and overdue holders without deleting them. On Windows, `loop.py status` also marks a holder `asleep` with the most recent sleep span when the machine slept after the holder started. It reads the power log, so a silent or overdue job can be told apart from a hung one. It changes no power settings. A heavy slot also creates the `heavy/` folder (with `owner.txt`) for sessions that check it, and is refused while that folder exists.
Optional config `resources` (`{os_reserve_gb, margin_gb, medium_min_free_gb, limits: {light, medium, heavy}}`) overrides defaults;
`SLOTS_*` environment variables take precedence over `resources`, and `slots.py status` notes active env overrides.

### The line in front of the slots

Without a queue, slots go to whoever asks first at that moment, so a heavy job that keeps retrying can lose to a
stream of light ones. `slots.py` keeps a queue in front: `request <job> <class> <GB> <min> <pid>` files a ticket
(`queue/<id>.json` in the slots folder) and prints its id; `wait <ticket> [--timeout-min N]` (default 60) blocks
until the ticket gets a slot and prints the slot id, which is released with `slots.py release` as before. Each
waiter's poll (every 30 s) runs the same decision under one lock, so no separate process is needed: tickets are
taken in turn (below); one refused for RAM holds back later tickets, and one refused only
because its class is full lets later tickets of other classes pass (later tickets of its own class still wait
behind it). **Backfill:** a later ticket may pass one refused for RAM if it is expected to end (now plus its
`expected_min`) before the earlier one would fit, estimated from the slot holders' start plus `expected_min`. Once the earlier
one has waited 60 min (in `mixed`, or as long as it will run, if that is more), nothing passes it. When the holders' ending would
not free enough RAM, because programs outside the queue hold it, any later ticket that fits may run: holding it back would free
nothing. Its `granted` event names the passed ticket in `backfill`. A ticket whose pid has exited is dropped; one
that times out is withdrawn, unless the waiter passed `withdraw=False` to keep its place. Each pass first clears dead
holders' records, then adopts any live holder named after a ticket with no slot recorded (a queue grant uses the
ticket id as its slot id, so one whose granting process died between the two writes is found again), restoring a
missing heavy owner record. Holder and owner records are written atomically;
a job that could never fit (more than RAM minus `os_reserve_gb`, default 4 GB, or an unknown class) is refused at `request`. Each grant
logs a `granted` event. `status` and `loop.py status` list the waiting tickets in order (`loop.py` with minutes waited). `slots.py acquire` with a
pid joins the queue: its first call files a ticket for that job and pid, and each call runs a pass and returns the
slot once the ticket is granted (otherwise `queued: <position> of <n>`), so a caller polling it
takes its turn; when the caller exits, its ticket is dropped (and `status` stops listing it at
once). Without a pid it is refused while tickets wait. Requests in the same clock tick keep their arrival order.

**Whose turn it is** is the machine's `queue_order` setting (`agentroof settings queue_order=...`):

| Order | Sorted by | Good for | Weak at |
|---|---|---|---|
| `mixed` (default) | arrival plus the job's expected minutes | long and short jobs together: a short job passes a long one, but only while the long one has waited less than it will run | trusts the expected minutes |
| `arrival` | arrival (first come, first served) | jobs of about the same length | one long job holds up many short ones |
| `shortest` | expected minutes (shortest job first) | many short jobs, a person waiting | a long job may never start while short ones keep coming |

The `priority` setting, per project, or `jobq run --priority`, moves a job an hour forward (`high`) or back (`low`), so a waiting job
still gets its turn. The other resources need no choice: only one heavy job runs at a time, taken from the same line, and `rooms run --only gpu`
lets one holder in at a time, in no set order. Which task an agent takes next is set by the task list ([tasks.md](tasks.md)).

## launch.py

`launch.py [--pin FILE]... [--fg] <dir> <job> <class> <GB|auto> <expected_min> <wait_min> <log> <cmd...>` takes the
arguments above. It prints a run id, logs a `queued` event with it, and starts a detached worker
that outlives the shell and the agent's tool call (`--fg` runs it in place). The worker files a queue ticket, waits
up to `wait_min` for its slot, runs the command in `<dir>` with its output in `<log>` (relative to `<dir>`), then
appends `rc=<code>`, releases the slot and logs `end` with `rc`, `run`, `out` and `peak_gb`. Every outcome ends
with an `end` event carrying the run id (a killed worker's is logged by whoever waits, `rc=lost`), so `eventlog.py wait run:<id>` always wakes: at `wait_min` it logs
`waiting` and keeps its place in line, and `rc=no-slot` comes only when no slot frees within 12 hours, `rc=changed` when a pinned file changed while the job queued (it does not start; relaunch to run the new
code), `rc=launch-error` with the traceback in the log if the launcher itself fails.

- **Early exit (Windows):** if the first process ends or is killed while others it started still run, the job logs
  `outlived` and keeps its slot until they finish. `end` then carries the first process's `rc` and `left`: 0 when the
  rest finished (check the job's own output: their exit codes are not known), or how many were left running because
  they used under 1% of a core for 5 minutes, which is how a helper left on purpose lets go of the slot. A process that
  only waits on a container or VM looks the same. Elsewhere the job still ends with its first process.
- **Pinned files:** every argument that names a file under `<dir>` (the script and its inputs) plus each `--pin`,
  in `<dir>` or not (a module the script imports, a config it reads). Files over 100 MB are pinned by size and
  modification time.
- **Peak RAM:** on Windows the whole process tree's (a job object the command starts inside); elsewhere its
  largest single process's, so a job of several big workers is under-measured. Kept in the learning log for failed
  runs too. The slot reserves the highest of the job's last five peaks plus 25% (at most what the machine can
  reserve) when that is more than the GB asked for; `auto` takes it, or the class default (light 1, medium
  3, heavy 8 GB) before the job has a measured run.
- On Windows `bash` and `sh` run Git's bash (not WSL's in System32), with no console window; the machine is kept
  awake while the job runs.

## jobq.py

`jobq run|status|wait|cancel` is a front for `launch.py`, installable alone (`standalone/job-queue` lists the files it needs;
`test_jobq.py` runs exactly those). It shares slots, event log and measured peaks with the tools above when both are
on one machine. `run` queues the command in the current folder, prints the run id (also its ticket and slot id) and
writes output to `logs/` beside the event log, which nothing deletes. `run --wait` stays until the job ends and exits with its code. The class comes from the memory: up to 1 GB
light, up to 3 GB medium, more heavy, so the class limits (4, 2 and 1 at once) apply. Without `--gb` it reserves the
measured peak plus 25%, or 3 GB before the first run. Without `--min` it expects the longest of the job's last five
successful runs plus 25% (at least a minute), or 30 minutes before the first. A stated time is used as given. A job that can never fit ends at once with `rc=no-slot`.

`cancel` asks the job's own worker to stop by creating `cancel/<id>` in the slots folder, so it never kills by a pid
another program may have since. The worker kills the whole tree (on Linux and macOS, the command's session) without a
chance to save, and logs `rc=cancelled`; a waiting job answers within about 30 s. A `launch.py --fg` run and one whose
worker is gone don't answer, and `cancel` says so after a minute.

On macOS free memory is `vm_stat`'s free, speculative and inactive pages.

## sweep.py

A sweep imports it to save each finished case to an append-only JSONL and to skip finished cases after a crash. `case_key(inputs)` hashes the case's inputs as canonical JSON. `code_hash(*files)` hashes the files the results depend on, so changed code reruns every case. `save(path, key, code, row)` appends one row and syncs it to disk. `finished(path, code)` returns the cases done under that code, first dropping a row cut off mid-append (L117). With `registered=True` it refuses to resume a run that has any saved rows, from any code, unless `allow_resume=True`, and then logs a `resumed` event: a registered gate never resumes silently. The usual course is to keep the partial file as an interrupted record and start again. One process writes each results file; parallel workers each get their own.
