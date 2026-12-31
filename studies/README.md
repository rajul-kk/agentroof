# Studies

Tests of `dev-loop`'s own claims, each registered before it was run. The files are kept as they were written. Paths such as `D:/Work/...`
are on the author's computer: the raw runs are not published, so these results can be read but not rerun from here.

| Study | Question | Result |
|---|---|---|
| [p0](p0/result.md) | Does pinned proof catch false "done" claims that step receipts let through? | Passed, on synthetic tasks: receipts accepted 7 of 8 core fault types, pinned proof none. Pinned proof is in the `evidence-ext` add-on, not in the core. |
| [p2](p2/result.md) | Are task claims, job admission and resuming correct in every order of events? | Invalid: an error in the test's own code, and a pinned file changed during the run. It shows nothing either way. |

Not tested yet: whether projects go faster or better with `dev-loop` than without it.
