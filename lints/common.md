# Lints: common

## architecture

- **A1 Give each state a distinct representation.** Reserve separate codes for missing, unavailable and valid values so readers never infer state from a measurement. Example: store a missing reading as null with a reason, not as zero.
  **Code:** bad `labels[mask] = 0` for both "no data" and "not forest"; good `NODATA = 255` beside the real classes, then `assert set(np.unique(labels)) >= CLASSES`.
- **A2 Check generated data against an independent inventory.** Compare keys, class counts and allowed values with an upstream definition before use; a faulty generator can agree with its own summary. Example: compare exported categories with the source catalog.
  **Code:** after generating, `assert Counter(labels) == Counter(upstream_labels)`, and print both counts when they differ.
- **A3 Convert to one coordinate system and unit at the boundary.** Fix shared dimensions and units before writing intermediate files so rounding differences cannot masquerade as changes. Example: convert timestamps to UTC before grouping by day.
  **Code:** bad `lat / 0.00025` in one file and `lat / 0.000269495` in another; good one `to_cell(lat, lon)` that every loader calls.
- **A4 Define the comparison population once.** Apply the same eligibility rule to both sides and disclose any exceptions; different samples can explain an apparent gain. Example: compare two readers on the same eligible document IDs.
  **Code:** bad `err(pred[valid])` against `err(base)`; good `m = valid & np.isfinite(base)`, then `err(pred[m])` against `err(base[m])`.
- **A5 Preserve identities across transformations.** Carry stable, scoped keys or publish a mapping so downstream joins survive renames and splits. Example: retain the source document ID and section number on each extracted section.
  **Code:** resolve once where the name enters (`p = Path(p).resolve()`), pass that value on, and test with `./a`, `A` and a symlink.
- **A6 Put reusable logic in one importable module.** Keep command wrappers thin so callers cannot drift into different implementations. Example: have both the batch runner and the report import the same scoring function.
- **A8 Keep imports free of side effects.** Put execution in an explicit entry point and pass dependencies to helpers so importing a module cannot start work. Example: open the input file in `main()` and pass the stream to the parser.
- **A9 Give shared rules and settings one authoritative source.** Derive counts and defaults from that source and point every consumer to it so edits cannot leave stale copies. Example: read the output root from one resolver in both the writer and the cleanup command.
  **Code:** bad `TIMEOUT = 30` in two files; good one `CFG["timeout"]`, and `git grep -n timeout` before moving it.
- **A19 Keep tool-specific conversions in the adapter.** Verify flag behavior and document conversion rules there so callers neither assume undocumented semantics nor compensate twice. Example: convert seconds to integer milliseconds only in the exporter and verify the value in the receiving tool.
- **A20 Reduce representation cost before raising limits.** Use a smaller equivalent representation when redundant detail drives memory or runtime. Example: encode consecutive equal values as runs and verify that decoding reproduces the input.
- **A21 Distinguish custom logic from independent checks.** Identify shared components and test them against a separate reference because two paths can repeat the same mistake. Example: check two wrappers that share a normalizer against a hand-calculated case.
- **A23 Verify data conventions before comparing sources.** Check what indices and samples mean against known records; matching field names need not imply matching semantics. Example: confirm whether each hourly timestamp marks the start or end of its interval.
  **Code:** fit both readings (`x = i * dx` and `x = (i + 0.5) * dx`) to the data and keep the one with the smaller error.
- **L146 Read earlier versions of persistent state.** Migrate supported older shapes explicitly so an upgrade cannot silently disable a check. Example: convert a saved integer into a counter record before reading its fields.
  **Code:** good `n = v if isinstance(v, int) else v["n"]`, with a test that loads a file the old version wrote.
- **L177 Confine recorded paths to their intended root.** Resolve each path through one helper and reject escapes or disallowed aliases before access; textual prefixes can hide traversal. Example: reject a link in an output directory that resolves outside it.

## bugs

- **L3 Allocate IDs independently of collection size.** Advance a unique sequence for every new item because grouping or deletion can keep the collection length unchanged. Example: give each row in a group its own sequence number.
- **L4 Exercise the real transform in identity tests.** Use neutral parameters and compare every element because a bypass or an unchanged total can hide a broken transform. Example: run the resampler at the original resolution and compare every position.
- **L5 Account for every input record.** Count unmatched, skipped and malformed records and fail on unexpected losses so partial processing cannot look complete. Example: report the line number and reject an unknown record type.
  **Code:** bad `m = RX.match(ln)`, then `if not m: continue`; good `skipped += 1`, then `sys.exit(f"{skipped} lines not read")`.
- **L9 Serialize strict types and finite numbers.** Convert library scalars to their intended primitive types and reject unsupported values before writing, or readers may disagree. Example: preserve a Boolean as `true` and reject a non-finite score rather than emitting invalid JSON.
- **L25 Apply defaults only to absent values.** Distinguish a missing field from one that failed to parse so invalid input cannot silently change behavior. Example: default an omitted timeout but reject a timeout spelled `later`.
  **Code:** bad `lat = float(m[1]) if m else 0.0`; good `if "-latency" in line and not m: raise ValueError(line)`.
- **L44 Reject options that cannot take effect.** Validate names, allowed values and combinations for the selected mode so accepted flags describe actual behavior. Example: reject a compression level when compression is disabled.
- **L48 Use stable digests across processes.** Hash consistently encoded data rather than a runtime hash that may vary between launches. Example: compute a SHA-256 digest of a canonical JSON representation for a cache key.
- **L56 Isolate optional random draws.** Give optional features separate reproducible streams so enabling one cannot shift all later draws. Example: seed data shuffling independently of optional noise injection.
- **L74 Handle expected exceptional states at their source.** Give every caller the same explicit outcome for a known condition without swallowing unexpected errors. Example: return a distinct no-match result from the lookup helper but propagate storage failures.
- **L89 Normalize both sides of a join.** Use one canonicalizer and check for collisions because spelling differences can lose matches or conflate records. Example: test real escaped and unescaped keys from both producers and reject ambiguous mappings.
- **L155 Break timestamp ties in arrival order.** Assign a sequence under the queue lock because clock resolution can make simultaneous requests sort arbitrarily. Example: freeze the clock in a test and verify the first ticket stays first.
  Enforced by `dispatch.request` in `dispatch.py` (`test_queue_grants_in_request_order`).
- **L162 Validate configuration at every level.** Check containers, keys, item types and ranges before use so nested mistakes fail with a useful location. Example: reject a Boolean in a list of positive numeric limits and name its index.
- **L176 Recheck decisions under the write lock.** Reread the relevant record and clock after waiting, then save related updates before releasing the lock so another writer cannot invalidate the decision. Example: cancel a pending expiry if the lease was renewed in the meantime.
- **L178 Recompute verdicts from the underlying evidence.** Verify expected coverage and derive the decision independently so missing outputs or an incorrect summary cannot pass. Example: reject a stated pass when a required control failed in the raw results.
- **L180 Update attempt fields as a unit.** Preserve the original identity and start time on renewal and replace all attempt-specific fields on retry so records cannot mix executions. Example: clear the old finish time when assigning a fresh attempt ID.
- **L196 Read a shared record in every shape its writers produce.** Grep every emit site, and the docs that tell agents what to write, before deciding what counts as a run, a failure or bookkeeping, and handle each marked state the reader returns. Example: count a `failed` event with no exit code as a failure, skip the handoff and receipt jobs, and drop a slot holder whose process is gone.
  **Code:** `git grep -n "emit("` lists every writer; the reader handles each `event` it finds and reports any it does not know.
- **L195 Test an embeddable page inside its frame.** Load it in a sandboxed `srcdoc` frame behind a stand-in host and click every link, because relative and `#` links resolve against the host's address there and leave the page. Example: keep the current view in memory when framed, and confirm a menu click still shows the page's own heading.
- **L34 Require positive evidence of completion.** Check the tool's success signal, error fields and required outputs because a clean exit can accompany a partial result. Example: reject an export that exits successfully but lacks its final record.
  **Code:** bad `if r.ok: return r.json()`; good also check `"remark" not in d` and `len(d["elements"]) > 0`.
- **L54 Cache only recognized outcomes.** Distinguish expected domain failures from infrastructure errors so a transient crash cannot become a permanent answer. Example: cache a proven no-solution result but retry a failed connection under the retry policy.
  **Code:** bad `except RuntimeError: save("unsettled")`; good `class Runaway(Exception)`, raised by the solver check and caught alone.

## memory

- **L12 Stream large inputs once.** Process records incrementally and retain only needed state to bound memory and avoid repeated scans. Example: accumulate counts while reading a log line by line.
  **Code:** bad `f.read().splitlines()`; good `for line in f:`, with one dict of ids filled from the header.
- **L11 Set limits from measured peaks.** Measure the whole job at representative load and record the source and margin because one worker's peak can understate concurrent demand. Example: size a reservation from the combined memory of a worker pool during a pilot.
- **L137 Check the limit the worker will actually receive.** Compare projected peak use with effective runtime and scheduler limits because host capacity may not be available to the job. Example: refuse a batch whose estimated memory exceeds its container allowance.
- **L154 Account for unconsumed grants and preserve queue order.** Deduct reservations not yet reflected in free capacity and hold later requests in a blocked class so racing workers cannot overbook or jump the queue. Example: defer a second request while the first worker is still allocating its memory.
  Enforced by `slots.py acquire` and `dispatch.py tick` (`test_queue_counts_new_grants_across_waiters`, `test_queue_keeps_order_within_a_full_class`).

## speed

- **A10 Recalculate cost when scale changes.** Probe representative sizes and record time and peak memory per stage because a small sample can hide nonlinear growth. Example: measure one full-size partition before scheduling the entire collection.
- **L13 Build lookup structures outside hot loops.** Index stable data once because rescanning or rebuilding it for every item can turn linear work into quadratic work. Example: build a set of eligible IDs before filtering a batch.
- **L69 Apply one deadline to every job step.** Limit each child to the remaining budget, record timeout status and stop the owned process group if necessary so no orphan consumes resources. Example: give the final analysis only the time left after setup and reserve time to save its status.

## machine

- **A11 Give long jobs an independent supervisor and deadline.** Keep the job and watchdog alive beyond the launching shell, with time to save progress before a hard stop. Example: run a batch under a supervisor that reserves the final minute for checkpoints.
  **Code:** bad `run.sh &` from the agent's shell; good `subprocess.Popen(cmd, start_new_session=True)`, with each step's `timeout=deadline - time.time()`.
- **A12 Isolate measurements of machine-wide activity.** Use an exclusive measurement window or a job-specific counter; unrelated work contaminates global deltas. Example: measure bytes from the worker rather than subtracting host network totals during another transfer.
  **Code:** take an OS lock on one absolute path (`fcntl.flock`, `msvcrt.locking`) around both counter reads.
- **A13 Validate service responses before caching them.** Record the endpoint and check payload errors and completeness because a successful request can return partial data. Example: reject a page marked truncated even when the server reports success.
  **Code:** bad `cache[key] = r.json()`; good `d = r.json()`, then refuse on `d.get("remark")` or a missing field before caching.
- **A16 Isolate independent batch failures.** Record errors per unit and continue unrelated work so one bad input cannot erase valid results. Example: report a corrupt archive by name and finish processing the other archives.
  **Code:** bad one `solve(all_cells)`; good `for c in cells: try: solve(c)`, recording `(c, error)` and going on.
- **A17 Resume only completed units with matching inputs.** Bind checkpoints to their dependencies so interrupted or obsolete work cannot count as complete. Example: reuse a partition only if its completion record matches the current input and code digests.
- **A18 Prove parity before moving compute.** Run reference tests and a small end-to-end case in both environments because dependency or hardware changes can alter results. Example: compare a remote worker's output with a pinned local fixture before dispatching a batch.
  **Code:** run `pytest tests/solver` and one small case there first, and compare every field of its `result.json` with the pinned image's.
- **L15 Keep escape-sensitive text out of nested shell input.** Write the intended bytes directly when a shell or launcher could reinterpret escapes in a here-document. Example: save a regular expression in a fixture instead of embedding it in a shell-generated script.
  Enforced by `hooks.py bash-guard` for recognized here-document escape sequences.
- **L19 Use the process ID the lock checker can see.** Register the owner in the checker's process namespace or a live reservation can look abandoned. Example: translate a sandbox process ID to its host ID before registering with a host supervisor.
  Enforced by `with_slot.sh` for shell-to-host ID translation; check manual `slots.py acquire` calls separately.
- **L31 Specify the encoding for text I/O.** Open text streams with an explicit encoding and close them reliably because system defaults and resource limits differ. Example: use `read_text(encoding='utf-8')` for a UTF-8 manifest.
- **L36 Coordinate through one stable lock path.** Use the same lock across processes for the entire read, check and update; per-process temporary roots allow concurrent writers. Example: lock a shared registry before checking for and appending a new key.
- **L39 Publish only after all writes succeed.** Wait for the complete batch and check each result so a consumer cannot snapshot stale or mixed versions. Example: enqueue a bundle only after both its data and manifest have been saved successfully.
  **Code:** bad two parallel calls, `Write(f)` and `queue.py add f`; good queue only after the write returned.
- **L40 Check generated input with its real consumer.** Test accepted and rejected cases in the actual tool because a substitute parser can disagree with its semantics. Example: pass a valid configuration and one with an unsupported option through the tool's validation command.
  **Code:** feed the tool one value just inside and one just outside the limit (`slot = 2**32 / 1e20`) and read back what it used.
- **L42 Replace files atomically.** Finish and close a temporary file in the destination directory before replacing the old file so a failed write leaves the previous version intact. Example: write a new state file beside the original and publish with `os.replace`.
- **L65 Keep diagnostics out of data streams.** Separate profiling, timing and progress output from machine-readable results so downstream parsers receive only data. Example: send timing details to a log while streaming CSV on standard output.
- **L131 Match checksum records literally.** Compare the whole expected line as plain text because filenames may contain pattern characters. Example: use `grep -Fxq --` with the expected checksum line and manifest as separate arguments.
- **L142 Pass arguments as data, not shell source.** Supply an argument vector directly to the executable so spaces and metacharacters cannot become shell syntax. Example: invoke a converter with a filename as a separate argument rather than concatenating a command string.
- **L150 Reserve control names when forwarding key-value pairs.** Reject collisions or nest user details so metadata cannot override function parameters. Example: refuse `log=` in event details when the destination log is a separate argument.
  Enforced by `eventlog.py emit` for `log=` (`test_wait_returns_once_every_job_has_finished`).
- **L185 An installer converges to the chosen state, and its undo spares what the user changed since.** Remove what is no longer chosen, matched exactly to what the tool made; record a digest of each file written and keep, with a note, any file changed since. Example: dropping an add-on removes its link, while rollback leaves a config file the user filled in.
- **L41 Stop when resource admission fails.** Check the grant before starting work so an unavailable lock, slot or quota cannot be bypassed. Example: exit without launching a worker when the scheduler returns no reservation ID.
- **L64 Bound retries and clean up on exhaustion.** Retry transient failures within an attempt or time budget, then withdraw pending claims and report a distinct failure so work cannot hang or strand tickets. Example: poll again after a busy lock but cancel the ticket at the deadline.
  Enforced by `dispatch.wait` for transient lock contention (`test_wait_polls_on_through_a_busy_queue_lock`).
- **L86 Measure failed work as well as successes.** Record cost before cleanup on every exit and distinguish warm from cold runs because success-only timings bias future estimates. Example: save elapsed time and cache state for a timed-out partition before removing scratch data.
- **L117 Check the full checkpoint before skipping work.** Validate data and required metadata together because interruption can leave a plausible but incomplete file. Example: publish a completion marker last and verify both the data digest and metadata on resume.
- **L139 Prepare the log before a detached launch.** Create its parent directory and check that the log opens so redirection failure cannot look like a running job. Example: abort visibly on an unwritable log destination before starting the worker.
  Enforced by `with_slot.sh` for log directory creation; check failure reporting separately.
- **L157 Verify liveness before relaunching.** Look up the original execution by its own ID because a quiet worker may still be waiting or computing. Example: skip an automatic restart when the supervisor still lists that run as active.
  Enforced by `resume.due` (`test_resume_finds_idle_sessions_skips_parked_ones_and_launches_once`).

## research

- **A14 Version results instead of overwriting them.** Freeze scripts, inputs and protocol at launch and preserve each run's outputs so edits cannot change active work or erase its history. Example: save a corrected run in a new directory with a note linking to the original.
  **Code:** bad `open("results.json", "w")` on a rerun; good `open(f"results_v{n}.json", "x")`, which fails if the file exists.
- **A25 Link claims to the evidence that supports them.** Cite the output for each number and distinguish a measured change from a proposed cause. Example: link a speedup to matched timing logs and label the cache explanation as untested.
- **A30 Restart at the first stage that reads a changed input.** Invalidate its dependent outputs because rerunning only the last step can silently reuse the old value. Example: rebuild the index after changing tokenization, then rerun search.
- **A31 Measure noise at the scale of the decision.** Estimate repeat variation for the same statistic and grouping used by the threshold; individual values and averages fluctuate differently. Example: repeat the paired mean comparison rather than using the spread of single observations.
- **A32 Record what the run actually used.** Capture resolved inputs, overrides, commands and limits because defaults cannot reproduce a modified run. Example: save the final configuration after applying command-line options, alongside the launch arguments.
- **A33 Bound decisions learned from past runs.** Detect impossible estimates and provide a safe recalibration path so one outlier cannot block all future measurements. Example: if predicted memory exceeds capacity, request a smaller probe instead of queueing an impossible reservation.
- **L29 Reject empty or missing evidence.** Define the expected inputs independently and require a nonempty set so a loop over nothing cannot pass. Example: fail validation when a required control directory contains no cases.
- **L57 Compare dry-run effects with repeat variation.** Estimate uncertainty across independent repeats of the paired difference because a small apparent gain may be noise. Example: report the mean paired change and its standard error across independent seeds.
- **L58 Apply the scoring scope to validity checks.** Use the registered eligibility filter for related checks and document justified exceptions so excluded rows cannot silently decide the verdict. Example: evaluate a negative control on the same categories as the primary score.
- **L59 Check decisive failures before abstaining.** Apply failures that hold regardless of unresolved evidence before any early return so an unrelated timeout cannot hide a known failure. Example: report a mandatory safety constraint violation even if an optional comparison timed out.
- **L62 Test verifiers in both directions.** Check a known match and the exact reason for rejecting a mismatch because unrelated errors can make negative tests pass. Example: verify an unchanged fixture, then alter one output and require a digest mismatch.
- **L75 Pair comparisons on the same random draws.** Generate shared inputs once and match them by identity because equal seeds alone do not guarantee equal draw order. Example: give both methods the same noise sample for each case ID.
- **L83 Check evaluation prerequisites before spending an attempt.** Run the evaluator's input and environment checks up front so an avoidable mismatch cannot invalidate an expensive run. Example: reject an unregistered dependency version before starting the timed experiment.
- **L85 Hash the bytes being verified.** Recompute the digest and compare it with an independently pinned value because two copied digest strings can agree after the data changes. Example: edit a fixture without updating its metadata and require the verifier to catch it.
- **L93 Pin every scored input, including resumed work.** Require a registered digest or manifest for all contributing files and recheck cached units so a stale subset cannot enter the score. Example: reject a resumed extension whose dataset digest is missing or changed.
- **L94 Derive completeness from the measurements.** Check every required unit and primary contrast for finite values before scoring because missing or invalid numbers can evade threshold comparisons. Example: mark an undefined primary ratio inconclusive rather than accepting it as zero.
- **L98 Test each decision condition independently.** Hold the other conditions true and flip one at a time so a missing clause cannot hide behind another failure. Example: test a passing score with insufficient coverage, then adequate coverage with a failing score.
- **L107 Record a single-use attempt before reading sealed data.** Create an exclusive start record with the input identities so a crash or concurrent launch cannot grant another look. Example: refuse a second start when the first attempt left a marker but no result.
- **L110 Choose the operating point outside the scored sample.** Freeze thresholds using independent calibration data so tuning cannot exploit the answers used for evaluation. Example: select a cutoff on validation cases and apply it unchanged to the test cases.
- **L134 Keep deterministic dry runs off the sealed split.** Exercise the complete pipeline on separate data because previewing a deterministic test result defeats registration. Example: write and read back a mock result using only development fixtures before fixing the pass rule.
- **L136 Verify comparison coverage before aggregating.** Match the exact expected reference keys and reject duplicates or omissions because a partial join can remove the worst cases. Example: compare the joined IDs with the reference inventory before reporting median error.
- **L159 Check whether the planned test can reject.** Compare the smallest attainable significance probability with the corrected threshold before registration so the design can actually support its claim. Example: enumerate possible outcomes for a small paired test before dividing the significance level across comparisons.
- **L160 Make parity fixtures expose the intended fault.** Break symmetries and choose changes that survive rounding because indistinguishable test inputs can conceal wrong implementations. Example: use a rectangular array with distinct corners to detect a transposition or reversal.

## upkeep

- **A15 Prove refactors preserve behavior on representative data.** Compare old and new outputs at the promised precision; small fixtures can miss real input variations. Example: compare every record of a saved export before replacing its parser.
  **Code:** run old and new on the same input and compare: `cmp old.csv new.csv`, not only the unit tests.
- **A24 Move shared code with all its consumers.** Update imports, packaged files and supported compatibility paths together so deployments keep working outside the checkout. Example: test the previous public import in an isolated installation of the rebuilt package.
- **A34 Run the quick start as written on a fresh machine before it ships.** A clean clone, no config, no optional pieces: check every exit code, and bundle or name in the quick start itself anything a step needs. Example: a setup check that requires an unbundled plugin fails for every new reader unless the quick start says so.
- **L184 Isolate test logs from live state.** Redirect shared log destinations for every test so fake events never trigger real automation. Example: use a per-test temporary directory for job and learning records.
  Enforced by `tools/conftest.py` (`_private_logs`).
