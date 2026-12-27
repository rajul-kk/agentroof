---- MODULE shared_tasks ----
\* The rules of a shared task list and of landing work, for one task, two agents and other work that moves main.
\* Run: java -cp tla2tools.jar tlc2.TLC -deadlock -config shared_tasks.cfg shared_tasks.tla
EXTENDS Naturals
CONSTANTS Agents, MaxRev, Cas, Exact
VARIABLES rev, attempt, late, status, main, merges, untested, view, token, work
vars == <<rev, attempt, late, status, main, merges, untested, view, token, work>>

NoWork == [base |-> 0, passed |-> FALSE]
Init == /\ rev = 1 /\ attempt = 0 /\ late = FALSE /\ status = "todo" /\ main = 1
        /\ merges = 0 /\ untested = FALSE
        /\ view = [a \in Agents |-> [rev |-> 0, attempt |-> 0, late |-> FALSE, status |-> "todo"]]
        /\ token = [a \in Agents |-> 0]
        /\ work = [a \in Agents |-> NoWork]

\* An agent acts on the copy it read; the hub takes the write only if nothing changed since.
Accepts(a) == rev < MaxRev /\ view[a].rev > 0 /\ (Cas => view[a].rev = rev)

Read(a) == /\ view' = [view EXCEPT ![a] = [rev |-> rev, attempt |-> attempt, late |-> late, status |-> status]]
           /\ UNCHANGED <<rev, attempt, late, status, main, merges, untested, token, work>>
Claim(a) == /\ Accepts(a) /\ view[a].status = "todo" /\ (view[a].attempt = 0 \/ view[a].late)
            /\ rev' = rev + 1 /\ attempt' = rev + 1 /\ late' = FALSE /\ token' = [token EXCEPT ![a] = rev + 1]
            /\ UNCHANGED <<status, main, merges, untested, view, work>>
Renew(a) == /\ Accepts(a) /\ view[a].status = "todo" /\ token[a] > 0 /\ view[a].attempt = token[a] /\ ~view[a].late
            /\ rev' = rev + 1 /\ late' = FALSE
            /\ UNCHANGED <<attempt, status, main, merges, untested, view, token, work>>
\* Time runs out on the hub's clock; nothing is written.
Expire == attempt > 0 /\ status = "todo" /\ late' = TRUE
          /\ UNCHANGED <<rev, attempt, status, main, merges, untested, view, token, work>>
Build(a) == /\ token[a] > 0 /\ work' = [work EXCEPT ![a] = [base |-> main, passed |-> FALSE]]
            /\ UNCHANGED <<rev, attempt, late, status, main, merges, untested, view, token>>
Pass(a) == /\ work[a].base > 0 /\ work' = [work EXCEPT ![a].passed = TRUE]
           /\ UNCHANGED <<rev, attempt, late, status, main, merges, untested, view, token>>
\* Main and the task move in one push; main only moves forward from the commit that was tested.
Land(a) == /\ Accepts(a) /\ view[a].status = "todo" /\ token[a] > 0 /\ view[a].attempt = token[a] /\ ~view[a].late
           /\ work[a].base > 0 /\ (Exact => work[a].passed /\ work[a].base = main)
           /\ rev' = rev + 1 /\ status' = "done" /\ main' = main + 1 /\ merges' = merges + 1
           /\ untested' = (untested \/ ~work[a].passed \/ work[a].base # main)
           /\ UNCHANGED <<attempt, late, view, token, work>>
OtherLands == /\ rev < MaxRev /\ rev' = rev + 1 /\ main' = main + 1
              /\ UNCHANGED <<attempt, late, status, merges, untested, view, token, work>>

Next == Expire \/ OtherLands \/ \E a \in Agents: Read(a) \/ Claim(a) \/ Renew(a) \/ Build(a) \/ Pass(a) \/ Land(a)
Spec == Init /\ [][Next]_vars

OneHolder == \A a, b \in Agents: token[a] > 0 /\ token[a] = token[b] => a = b
MergedOnce == merges <= 1 /\ (status = "done" <=> merges = 1)
MainIsTested == ~untested
\* A write that lands never erases a live claim: checked on every step.
NoTheft == [][attempt' # attempt => attempt = 0 \/ late]_vars
====
