"""Who is working on what, for several agents on one project: a task list where each task has one holder at a time.

CLI: taskboard add <id> <what...>       (makes tasks.json here when there is none in this folder or above)
     taskboard next | claims | plan     what is free, who holds what, what can run side by side
     taskboard claim <id> <agent> [hours=4] | renew <id> <agent> [hours=4] | release <id> <agent> | done <id> <agent>
     taskboard <any other verb of tools/README.md, taskgraph.py>
"""
import os
import sys

import taskgraph


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        raise SystemExit(__doc__)
    path = taskgraph.project_tasks(os.getcwd(), default=False)
    if path is None and argv[0] not in ("add", "join"):
        raise SystemExit("no tasks.json in this folder or above: start one with `taskboard add <id> <what>`")
    return taskgraph.main([str(path or "tasks.json"), *argv])


if __name__ == "__main__":
    sys.exit(main())
