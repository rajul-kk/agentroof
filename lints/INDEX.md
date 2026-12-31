# Lints

One list per project in `lints/`, by category: architecture, bugs, memory, speed, machine, research, upkeep. `lints/common.md` holds the
starter set and whatever a second project needed too. A project reads its own list, the common one and those of the projects it imports.

Each lint is `- **<id> <rule>.** why and an example`; ids are never used twice, and gaps are expected. Add one with
`lessons.py add <category> "<rule>" "<why and an example>"`, in the project's folder.
