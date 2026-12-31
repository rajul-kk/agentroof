# rooms

Two agents start the same app in two folders, and both want port 3000, the same test database and the same cache. `rooms` gives each
folder and each git worktree its own, once, and remembers it.

```bash
uv tool install "git+https://github.com/rajul-kk/agentroof#subdirectory=standalone/rooms"

rooms run npm run dev -- --port {port}                      # {port}, {port1} to {port9} and {name} are filled in
rooms set DATABASE_URL=postgres://localhost/{name}          # for every folder of this project
rooms run --only gpu python train.py                        # there is one of it: wait for a turn
rooms list
```

A command run this way gets `PORT`, `ROOM`, its own temp and cache folder, and whatever you set. In a git worktree it also gets
`COMPOSE_PROJECT_NAME`, so docker keeps its containers and volumes apart; the main folder keeps docker's usual name, so existing data stays
where it was.

- It creates no database: your app or its migrations do that under the new name.
- A program that ignores `PORT` needs `{port}` in its command. A compose file with `"5432:5432"` needs `"${PORT}:5432"`; `rooms` points it out.
- `rooms forget` frees nothing on disk, and a number is never given to another folder, so no project can meet another's old data.
