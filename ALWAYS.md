## Always on (every session, every repo, every agent)

- **Git hooks**: never `--no-verify`, never change `core.hooksPath`, never add a remote or create a repo unasked.
- **Claims**: claim a task before working on it (`python {tools_dir}/taskgraph.py <tasks.json> claim <id> <agent>`); leave
  tasks other agents or sessions have claimed alone, except to review them read-only.
- **Procedures** are in the skills (`{skills_dir}/core`, `{skills_dir}/modules`): start research or code work with
  `devloop`. This machine's paths, repos, agents and owner rules are in `{skills_dir}/LOCAL.md`; read it once per
  session. If this harness can't load skills, read `{skills_dir}/core/devloop/SKILL.md` directly.
