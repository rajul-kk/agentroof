# task-board

`taskboard` keeps two agents from doing the same work. A task has one holder at a time; a claim runs out after 4 hours
unless renewed, so a crashed agent never blocks a task for good.

```bash
uv tool install "git+https://github.com/rajul-kk/agentroof#subdirectory=standalone/task-board"

taskboard add fix-login-redirect "Fix the login redirect"    # makes tasks.json here if there is none
taskboard next                                  # what is free
taskboard claim fix-login-redirect agent-1                   # refused while someone else holds it
taskboard done fix-login-redirect agent-1
```

`tasks.json` is a plain file you can read and edit: add `"deps": ["other-task"]` to a task and it waits for that one. To
keep the list out of your commits, add `tasks.json` and `*.lock` to `.git/info/exclude`. To make your agents use it, put this in
their instructions file, such as `AGENTS.md`:

> Before working on something, find it with `taskboard next` and take it with `taskboard claim <id> <your name>`. If the
> claim is refused, pick another task. Finish with `taskboard done <id> <your name>`.

It is cooperative: nothing stops an agent that never asks. Agents on several computers can share a list through a private
git repo. Details: [tools/docs/tasks.md](../../tools/docs/tasks.md#taskgraphpy).
