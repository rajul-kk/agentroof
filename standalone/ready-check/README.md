# ready-check

`ready` looks at what git would publish and lists what is missing, most urgent first, each with a request you can give to an agent.

```bash
uv tool install "git+https://github.com/rajul-kk/agentroof#subdirectory=standalone/ready-check"

ready product          # secrets, licence, paths of one computer, first steps, pinned versions, tests, CI, systems, version, size
ready research         # the same basics, plus how to reproduce, where the data comes from, how to cite
ready split billing    # what ties a folder to the rest, and a request for making it a project of its own
ready merge ../tools   # what clashes with another project, and a request for joining the two
```

It changes nothing and prints no secret. It looks for signs, so "nothing missing" does not prove that the project works elsewhere.
