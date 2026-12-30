# Implementing

| | Claude Code | Codex |
|---|---|---|
| Start a worker | `Agent`, type `cfq:worker`, with `model` and supported `effort`; `description` starts with "Package <NN>" | `spawn_agent` with model, effort and fresh context, task name `package_<NN>`; the message starts with "Read `<root>/agents/worker.md` and follow it" |
| Search many files | `Agent`, type `Explore`, with the `search` model | `spawn_agent`, task name `search_<NN>`, with the `search` model |
| Send defects back | `SendMessage` | `followup_task` |
| Final reviewer | type `cfq:reviewer` | `<root>/agents/reviewer.md`, task name `reviewer` |

## Start

1. Each round run `cfq next <plan> [--limit N]` with any remaining count. Omit the plan only
   for an authorized queue run. STOP means no new work. Context off allows compaction.
   Begin every report to the user with the profile and mode each command prints first. At start,
   resume and changes add scope, live worker cap vs maximum, context stop and `ifq mode`. Handle switches via `<root>/references/settings.md`.
   Run `cfq start <plan>` per new plan. Use `--expensive` for prior user or project approval.
   Only take over a lock with confirmation (`--takeover`).
2. Fetch first. Use the plan branch or create `cfq/<plan>` per project rules, based on the remote
   default or the unmerged prerequisite branch named by `start`. Ask on unclear history or local
   commits ahead of remote. Never carry along uncommitted changes.
3. Read the plan and its Rules. Compare findings with changes since planning and
   correct small differences in the plan yourself. Ask when a decision of the user no longer holds.
4. Show the goal and **all** packages in a table with state, planned worker model and effort
   (undecided if unknown), and what comes next. Keep these columns on resume.

## Parallel work

Session mode has no plan leads, retire them. In continuous mode follow `<root>/references/leads.md` if `next` lists leads.
Launch independent candidates together within live worker and host limits including searches.
Serialize on shared files, ports, data, generated output, dependency changes or doubt.
Never bypass Needs or After. Split out independently testable work where useful.
Each concurrent plan needs a separate branch and working copy before start. Use temporary
worktrees where allowed. Tag agent names/descriptions with `plan_<NNN>` after the role and number.
For concurrent packages in one plan give each worker a separate detached worktree at the plan HEAD.
Link needed local dependencies privately, never stage links. Integrate one result at a time:
stage there, apply `git diff --cached --binary HEAD` via `git apply --3way --index` in the plan
tree, then check the combined state. Remove only your own disposable trees when safe.
After compaction recover the scope, remaining count and running workers before resuming.
Drain the round before selecting again. Release stalled plans with `cfq stop <plan>`.

## Per package

1. **Read** enough to review the change. Settle risk first. Delegate broad searches only.
2. **Brief** one worker. Pick the fitting model and effort yourself using the planned worker
   and Models line. For older plans choose routine for direct tests, integration for interfaces or
   state, complex for coupled invariants. Follow binding project settings. Verify actual availability
   before claiming a mismatch. Matching names need no question. Adapt or escalate within the rules
   without asking. Only raise a verified conflict you cannot resolve. The brief holds:
   - goal and acceptance, copied from the plan
   - the folder to work in, files and symbols, the pattern to follow, contracts to keep
   - decisions already made, the entries under Rules that bind this package, and what is out of scope
   - the commands and scenarios that prove it, and how to start what they need
   - `Language`, the `search` model and whether a worker slot is reserved for search

   Implement yourself only for about 30 lines or less in files already read, with no new tests
   or experiments. Edit `CLAUDE.md` or `AGENTS.md` yourself.
3. **Check.** Stage exactly what belongs to the package, new files included, then:
   ```bash
   cfq check <plan> <NN> --run "<command>" [--run …] [--red "<test command>" --tests <test files>]
   ```
   Pass commands without `tail` or `grep`; the output is shortened for you. `--red` runs the new
   tests against the old code, where they have to fail. Use it whenever behaviour changes, and read
   why they fail: a missing dependency proves nothing. Run long suites in the background. Check in the
   browser or by hand what no command covers.
4. **Read the diff**, all of it and unshortened (`git diff --cached`), against the acceptance and not
   against the worker's report. Does it do this in every place that needs it? Do the tests assert the
   acceptance, or only that something ran? What breaks for existing callers and data? What is missing?
   What is there that the goal does not need?
   - Search all tests for the behaviour, texts and selectors the package changes, also the suites the
     checks do not run. A test that is now out of date belongs to this package.
   - Documentation the change makes wrong belongs to this package too.
   - If it matters who may see something, follow the data down every path that delivers it: lists,
     search, exports, notifications, live updates, APIs.
5. **Return defects** together to the same worker with failing cases. After two failed attempts
   check your diagnosis, brief and package size first. Fix these on the same model. If still needed,
   increase effort then model one step at a time within project rules. Explain why. Reassess the
   next package independently. Ask when the strongest permitted choice fails or a decision or access
   is missing. Never weaken a check.
6. **Commit** with a message that follows the repository's rules, then push:
   ```bash
   cfq commit <plan> <NN> --message-file <file> [--found "<defect>"]
   ```
   One `--found` per real defect that your reading of the diff found and the checks did not. The
   command accepts only content that was checked; `--unchecked "<reason>"` is for changes no command
   can check. Never go around it with `git commit`, and never force-push. If the repository has CI,
   look at the result for this commit before you commit the next package; red CI comes first.
7. **Adjust.** Report progress with the worker cap. Update remaining packages.
   Put all out-of-scope findings, including workers', in the inbox.

Then go on without asking. When something blocks a package, `cfq mark` it and take one that does not
need it. Ask before anything that cannot be undone or that reaches other people.

## Stop

Between packages, stop when the budget says STOP, when the number of packages the user asked for is
reached, or when only the user can decide what comes next. Finish packages in progress first, unless
the user stops you. `cfq stop`, then say what is done, what is next, and that `ifq` continues, here
or in the other tool; at a usage limit also which one it is and when it is reset.

## Finish

1. CI, if there is one, is green for the last commit. Start one reviewer with the plan file, the base
   commit and nothing about how the work went. Judge its findings yourself: add real defects as a new
   package to the plan file and do it, put the rest into the inbox.
2. `cfq finish <plan> --run "<each command of the plan's Final Check>" --review "<result>"` archives
   the plan if the checks are green. If not, add a package that fixes it. Remove the worktrees the
   plan's workers left behind, once nothing in them is needed. Push the changelog it committed.
3. Report briefly: what now works, how it was proven, what the user still has to check by hand, open
   decisions, what was noted for later (also when it is nothing), the branch, and whether an audit is due, which `pfq` or `cfq` starts. Do not merge. On a queue run repeat from Start until no eligible work remains.
