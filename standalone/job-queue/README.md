# job-queue

`jobq` keeps several agents or terminals from running one computer out of memory. Those that start their heavy commands
with it share one line, and a command starts only when its memory fits. No config, no background service.

```bash
uv tool install "git+https://github.com/rajul-kk/agentroof#subdirectory=standalone/job-queue"

jobq run --gb 4 python train.py    # prints a job id; the job outlives this shell and the agent that started it
jobq status                        # what runs and what waits
jobq wait <id>                     # exits 0 only if the job succeeded
jobq cancel <id>                   # stops it and every process it started
```

Leave out `--gb` after the first run: the job's measured peak plus 25% is used. Its expected time works the same way: give `--min`
(or another `--name`) when the next run will be longer, such as the full run after a quick trial. A job doesn't start if a file named in
its command changed while it waited. To make your agents use it, put this in their instructions file, such as `AGENTS.md`:

> Start any command that may use over 1 GB of memory or run over 2 minutes with `jobq run --gb <estimate> <command>`,
> then `jobq wait <id>`. Never cancel a job you did not start.

It is cooperative: a command started without `jobq` only counts as used memory, and a job that uses more than it asked
for is not stopped. On Linux and macOS the measured peak is the largest single process, so give `--gb` for a job with several
big workers. Details: [tools/docs/jobs.md](../../tools/docs/jobs.md#jobqpy).
