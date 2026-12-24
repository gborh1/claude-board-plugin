---
name: pickup
description: Pick up a GitHub issue and run the full lifecycle — branch through PR — with ONE user gate (the post-plan Brief). Pass an issue number, or nothing (or "next") to let the board's scheduler resolve the target mechanically.
argument-hint: "[issue-number | next]"
---

# /pickup — Issue Lifecycle

The reasoning and incidents behind these rules are in `HISTORY.md` beside this file.
You don't need it to run a pickup; read it before changing a rule here.

## The contract (governs every phase)

**The user decides direction; agents decide construction.** Interrupt the user in
exactly these cases:

1. **The Brief** — once per pickup, after planning. The go/hold gate.
2. **A product fork** — the product could go two valid ways. Fold it into the Brief
   when planning surfaces it; one that emerges mid-execution stops work and asks.
3. **A tripwire / FLAG** — the work would change the product's direction.
4. **The filing question** — ONE batched ask, at the TOP of Phase 6, and only when
   something genuinely file-able turned up.
5. **The done-check cap** — 3 fix rounds and still not clean. Say so and wait; never
   ship on an uncleared done-check by default.

Two more stops exist for things going wrong: plan mode blocking the claim (Phase 1),
and build or tests still red after 2 fix attempts (Errors).

Everything else is delegated or automatic. The ship summary is a **report, not a
gate**.

**Think for yourself.** Weigh a reviewer's, adversary's or bot's objection on its
merits; don't stop just because one objects, and don't ask another agent's permission
for something the owner's rules already allow. This never overrides a permission block,
the Brief, the done-check or the merge gate.

**Writing rule for every user-facing message: consequences, never mechanisms.** Say
what changes about the product, never how it's built: no file paths, function names or
library names. Phrase a technical decision by its product consequences ("A loads
instantly but can be a beat stale; B is always fresh but slower — recommend A"). Brief
≤ 8 lines; ship summary ≤ 10. Details on request, never volunteered.

**Escalation rule.** Hard mid-flight decisions, ambiguous design calls, Planning-mode
analysis and the done-check go to a fresh spawn with `model: "opus"` at **high** effort,
not out to the user. Use max only for a one-way-door decision: a destructive migration,
data deletion, permissions, money.

> **Effort trial (from 2026-12-21):** these spawns ran at max until Opus 5.6. If over
> ~10 pickups later reviews or real use find defects the done-check missed, or plans
> visibly degrade, put that role back to max.

**Every spawn names its model; none inherits.** The `opus` alias resolves to the newest
Opus; never pin a version. Use `"fable"` only for a **big plan**, or when the user asks
for it by name.

**Big plan** (owner ruling 2026-12-21) = an architecture redesign, a major refactor, or a
migration that moves a whole subsystem. An ordinary schema migration or a feature that
spans several PRs is not one. When unsure, use Opus.

| spawn | `model:` |
|---|---|
| Phase-3 plan | `"opus"`; `"fable"` for a big plan |
| done-check, every round; mid-flight escalation; Planning-mode analysis | `"opus"` |
| rules-compliance reviewer (`/code-review`) — pass it on if the skill asks | `"opus"` |
| recon / codebase search / browser and user-flow walks | `"sonnet"` |

The advisor is a setting, not a spawn, and stays as configured.

---

## Phase 0 — Resolve the target

`/pickup <N>` → Phase 1. Bare `/pickup` (or `next`) →

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/pickup/resolve-next.py
```

Use its `NEXT` as the target. It reads the live board; never dispatch from a queue table
in an epic body.

- All devs busy → print who's on what and STOP.
- **`⚠ collision flag` on the target is a hard gate.** Verify it by reading both issues,
  and the code if they plausibly touch the same component. A real collision → append
  `Depends-on: #<in-progress issue> — <shared surface>` to the candidate that must wait,
  then take the next one. Encode any prose-only relationship you notice the same way.
- **`CLAIMED OFF-BOARD`** lists candidates already in flight while the board says
  pickable. If your target came at the cost of a skip, set the skipped issue to In
  Progress as you pass. `NOTHING AVAILABLE that isn't already in flight` → reconcile the
  board or wait.
- **One board pull per cycle, live.** Never re-pull the full board later. For another
  issue's board-item id use `resolve-next.py --item-id <N>`; to see whether an issue
  changed, read that issue (`gh issue view <N>`). The on-disk copy is an outage-only
  fallback.
- Resolver errors, or the board looks off → the manual walk in
  `${CLAUDE_PLUGIN_ROOT}/skills/conventions/issue-management.md` → Priority & Devs.
- Nothing available anywhere → print the blocker graph and STOP; that report is the
  deliverable.

## Phase 1 — Claim first, then set up

**In a cloud session**, set board fields with
`python3 ${CLAUDE_PLUGIN_ROOT}/skills/pickup/board.py set <N> "Status=In Progress" Dev=<Dev>`
and use `gh api repos/…` where this file says `gh issue` or `gh pr`. The full list is
"In a cloud session" in `${CLAUDE_PLUGIN_ROOT}/skills/conventions/issue-management.md`.

**Claim BEFORE you read the body, branch, or audit.** Until you write the claim, a
parallel `/pickup` can take the same issue.

**Plan-mode tripwire.** Plan mode blocks the claim writes. STOP before any reading and
tell the user in one short message: "plan mode blocks the claim, so #<N> stays open to a
parallel pickup while I plan — lift plan mode so I can claim first, or explicitly accept
the unclaimed-planning risk." Continue read-only only after they choose.

1. **Claim (Phase 1.1) — the first action, using the resolver's item id** (do
   NOT re-pull the board):
   - Board → **In Progress**; **Dev** → most senior free dev, in the seniority
     order the resolver prints on its `devs` line (`DEVS` in `resolve-next.py`
     is the source of truth; solo session = the first name in it).
   - Post the **claim comment** — the authoritative lock (board field edits
     carry no visible author/timestamp; a comment does), one human line plus a
     hidden marker the resolver and your verify step read:
     ```
     🔒 Claimed by <Dev> · <worktree-name> · <UTC-timestamp> (pickup)
     <!-- pickup:claim dev=<Dev> wt=<worktree-name> -->
     ```
   - `/pickup <N>` (manual) claims identically. Not on the board → skip the
     field edit but STILL post the claim comment.
   - If you must (re)find the item id:
     `python3 ${CLAUDE_PLUGIN_ROOT}/skills/pickup/resolve-next.py --item-id <N>` — zero
     GraphQL, it reads the id-map from the last board pull. Empty → run bare
     `resolve-next.py` once to refresh it.
     **NEVER `gh project item-list`** (~1.2 pts/item — 8 calls drained the whole
     hourly budget on 2026-08-09), and never the repository-GraphQL path
     (`issue.projectItems` returns silently empty when board owner ≠ repo owner).
2. **Verify the claim — two checks, different remedies.**

   **(a) Same issue.** Re-read the issue's comments. Another `pickup:claim` with an
   EARLIER timestamp and no later `pickup:release` → you lost: release (see *Releasing a
   claim*) and re-run the resolver.

   **(b) Same dev.** Re-read the In Progress set
   (`python3 ${CLAUDE_PLUGIN_ROOT}/skills/pickup/resolve-next.py --list | grep 'In Progress'`).
   If your dev is on another In Progress issue whose claim is EARLIER, you double-booked
   that dev. **Do NOT release**: only the label is wrong. Step down to the next free dev
   in the resolver's `devs` order, update the board's **Dev** field, and post an amended
   claim:
   ```
   🔒 Re-claimed by <NewDev> · <worktree> · <UTC-timestamp> (pickup; was <OldDev>, double-booked)
   <!-- pickup:claim dev=<NewDev> wt=<worktree> -->
   ```
   No free dev remains → release and stop.
3. `gh issue view <N>` — title, body, labels, acceptance criteria, comments.
4. **Classify KIND:**
   - An explicit `Kind:` line in the body wins.
   - Else map the board's Work Type: Bug → **Bug fix** · Refactor / Chore / Test →
     **Invisible** · Feature → **New feature** or **Change to existing** (judge from the
     body).
   - A planning issue ("let's figure out / decide / spec …") → **Planning Mode** (below).
     No branch, no PR.
5. **Branch** — `<fix|feat|chore|test>/<slug>` off fresh staging
   (`git checkout staging && git pull && git checkout -b …`). Already in a worktree → sync
   it FIRST (`git fetch origin staging && git merge --no-edit origin/staging`) and resolve
   conflicts now.

## Phase 2 — Drift audit + tripwire (silent unless tripped)

**Always runs, however recent the issue.** It catches a bad premise, not just a stale
one.

Check what moved since the issue was written: `git log --since=<createdAt>` on relevant
paths, merged PRs, "(after #X)" caveats now closed, renamed files or tools. Map the
cascade both ways: what this issue depends on (its Connections block + `Design:` doc)
and who depends on it (grep open bodies for `Depends-on: #<N>`).

**Tripwire — the only pre-plan stop about the work itself.** Ask first (≤5 lines,
consequences) only if the audit predicts a veto: the premise is stale, the issue was
machine-scaffolded and the ground has shifted, or doing it would reverse a settled
decision. Otherwise say nothing and proceed.

## Phase 3 — Plan

**Right-size first (declared, never asked).** A small mechanical shape — one-file bug
fix, chore, copy change, no design surface — is planned INLINE by the main agent. The
Brief declares it (`PLAN inline — <one clause>`). Anything with genuine ambiguity or
design surface gets the spawn.

**That declaration sets how heavy verification is.** An inline-planned pickup gets a
single-agent code review and ONE done-check round with no loop. If the diff grows real
surface during execution, upgrade to the full path and say so in the ship summary.
Never the reverse.

Otherwise spawn the **Plan agent** (`model: "opus"`, or `"fable"` for a big plan; high effort) with the issue, the
drift audit and the cascade map. Tell it the audit's measurements are GIVEN: it verifies
only what it newly builds on. It returns the plan (approach, files, test plan) plus the
**blast-radius enumeration**, any **product fork**, and any **FLAG** condition.

### The blast-radius enumeration (required section, usually empty)

**Trigger:** does this change introduce, alter, or retire a *state, field, value, or
record class that more than one place reads*? A status value, a column, a lifecycle
state, a taxonomy member, a verdict enum, a shared predicate — yes. A one-file bug fix,
copy change or self-contained component — no, and the section is one line:
`_(none — nothing shared changes)_`.

**When it triggers, enumerate exhaustively and mechanically, never from memory.** Grep
every read of the field or state, every rule keyed on the old values, and every column
list, SQL projection, view, RPC, prompt and skill template that carries it. Give each
site a verdict: *changes / already correct / deliberately unchanged, because …*. A site
nobody can account for is a plan defect. This belongs in the plan because reviewers
sample; enumeration covers.

**The three shapes that hide best:** a rule keyed on a state the new class never reaches;
a field specified at both ends of a pipeline and dropped in the middle; one write
silently undone by another (a nightly job, a trigger, a sweep).

### The vendor-claims enumeration (required when the pickup wires a dependency)

**Trigger:** the change introduces or reconfigures a third-party library whose runtime
behaviour it depends on.

List every behavioural claim the change makes about the dependency — each "the library
does X" in a comment, each config value chosen for what it supposedly controls — and
verify each against the INSTALLED package: read its source in node_modules, or run a
throwaway probe. Settle the list at plan time or first verify, never through
adversarial rounds. The defect is not visible in the diff.

Main agent sanity pass, no spawn: does the plan solve the issue? Is the enumeration
exhaustive, or a plausible-looking sample? Fork? Flag? Route the answers into the Brief.

## Phase 4 — THE BRIEF (the one gate)

Print exactly this shape, then AskUserQuestion (options: **Go** / **Hold**,
plus the fork options when one exists):

```
#<N> — <short handle>

KIND      Bug fix | New feature | Change to existing | Invisible
PROBLEM   <1–2 sentences, user's side of the screen>
AFTER     <what the app does once this ships that it doesn't today;
           Invisible: "nothing visible changes — <one clause why it matters>">
FLAG      none | ⚠ <one sentence: which direction changes and why>
PLAN      <only when inline: "inline — <one clause why no spawn>">
FORK      <only if one exists: A vs B in consequences + recommendation>
```

**FLAG triggers — flag on these, nothing else:** reverses a settled/ratified
decision · changes a core pattern (data model, a signature surface, the
voice, pricing/credits) · hard to undo (destructive migration, data
deletion, external publish) · stale or machine-scaffolded premise (from
Phase 2) · true scope ≫ what the issue implies.

**Stop and wait.** Go → Phase 5. **Hold → release the claim** and stop. This is the only
checkpoint in a normal pickup; do not add others.

## Phase 5 — Execute

Implement the plan; write tests per testing-standards.

- **Targeted tests only while iterating** — the ones that map to the changed surface.
  Prompt, skill and docs edits run zero code tests. The FULL suite runs once, in Phase 6.
  See `${CLAUDE_PLUGIN_ROOT}/skills/conventions/testing-standards.md` → Cadence.
- **Hard decision mid-flight** → escalate per the contract, not to the user.
- **Product fork mid-flight** → stop and ask, consequences framing.
- **Emergent problems — bias hard toward FIXING.** Full rule in
  `${CLAUDE_PLUGIN_ROOT}/skills/conventions/issue-management.md` → *Findings: fix or file*.
  - **Dedup FIRST, before fixing or filing.** Grep the resolver's cached issue bodies
    (`~/.cache/claude-pickup/bodies-*.json`) for the finding's keywords, and run
    `git log origin/staging --since=<claim time> -- <file>`. Already fixed → sync staging.
    Already filed → comment anything new on that issue.
  - **A find that blocks EVERY session** (broken dev server, broken shared tooling) is an
    outage. File it to ⚡ Express Lane the moment you find it, note in your PR that you are
    fixing it, and close it when that merges. This is the one exception to never filing
    mid-flight.
  - **A regression this change introduced** → fix it, never file it, and always re-run the
    done-check afterwards. Exempt from the cap.
  - **Small AND pertains to the issue at hand** → fix it now, even when the code sits
    outside this change, and note it in the PR body. Noting alone is never a disposition.
  - **Too big, substantial, or wholly unrelated** → add it to a filing-candidates list and
    keep working. Do NOT file it or decide its placement mid-flight.

## Phase 6 — Verify (no gate)

0. **The filing question, if candidates accumulated.** Ask once, now, before any
   verification runs, so a chosen fold-in is verified with the rest. For each candidate:
   one line, and the choice of fold in now · file at priority · file to Back Burner. File
   per the Birth Protocol (all board fields, parent, Connections). **User unreachable or
   autonomous run** → file at Back Burner P3 and say so in the ship summary. A candidate
   that surfaces after this point also files at Back Burner P3; it never buys a second ask
   or a fold-in.

1. **Migrations, build, lint, full suite.** Migrations per
   `${CLAUDE_PLUGIN_ROOT}/skills/conventions/supabase-migrations.md`. Then build, lint and
   the FULL test suite, green or fixed until green (after 2 failed fix attempts: stop and
   ask). Fixes here re-run targeted tests; the full suite runs again only after the last
   fix. Mutation testing follows the same cadence: affected cases while iterating, the full
   matrix once.
2. **Browser-verify the change**, scoped to the affected flow: every REQ checkbox if the
   issue has them, no skipping; else the golden path and obvious edges. The only valid skip
   is "no browser-observable surface: <reason>", carried into the ship summary. Build any
   verification rig once in the scratchpad, keep it through every round, then dismantle it
   and prove the tree clean.
3. **`/code-review`**, at the tier the Brief declared. Inline-planned → the skill's
   small-diff mode (one reviewer, both mandates). Spawn-planned → ONE rules-compliance
   reviewer; the bug hunt moves into the done-check's first round. Fix every confirmed
   finding without asking, then re-run targeted tests. Item 4's disposition rule applies.
4. **Done-check — after review findings are fixed, before `/commit`.** Spawn a fresh agent
   (`model: "opus"`, high effort) charged to **refute the claim that this issue is done**.
   It catches what a diff review cannot: acceptance criteria met in letter but not spirit,
   verification that exercises something *adjacent* to the fix, evidence for a different
   claim than the one made.

   **How many rounds**
   - Inline-planned → ONE round, no loop. Only a regression re-runs it.
   - Spawn-planned → round 1 also carries the diff-level bug hunt. Then loop until a round
     returns `done` or finds only filing candidates.
   - Rounds 2+ use a **fresh** agent and are delta-scoped: the prior gap list, what was done
     about each, the diff since that round, and the issue + ACs. Charge it to confirm each
     gap is closed and that the fixes opened no new one.
   - A round that changed nothing does not re-run.

   **What to feed round 1:** raw artifacts, never your narrative. Verbatim: the issue body
   + ACs, the Brief as printed, the plan, the full diff, the actual verification evidence,
   and a plain list of assumptions and plan-deviations.

   **Hard constraints in every done-check prompt**
   - No broad process kills: never `pkill` / `killall` by pattern; stop only exact PIDs you
     started.
   - Restore any file you mutate byte-for-byte and prove it (checksum, `git status`).
   - Never pipe test output through a filter that can drop a failing test's name.

   **What it returns per gap, IN THIS ORDER**
   1. The gap. The verdict rests on this alone.
   2. The class it belongs to, and every other place that class appears, enumerated.
   3. A proposed remedy pitched at the class. "No remedy known" is a legal answer.

   The remedy is a PROPOSAL you judge, not an instruction. When rounds fault the same
   hand-rolled mechanism twice (a parser, a matcher, a traversal), stop patching instances
   and take the structural remedy.

   **What to do with each gap** (dedup first, as in Phase 5)

   | The gap is… | Do | Re-runs the check? |
   |---|---|---|
   | A regression this change introduced, including a removed safety net | Fix | Always, any tier, cap or no cap |
   | An AC violation, or breaking (data loss, an unreachable record, something that stops shipping) | Fix | Yes, on the spawn-planned path |
   | Small and pertains to the issue | Fix, note in the PR body | Only if the fix could plausibly open a new gap |
   | In a test or guard AUTHORED IN THIS PICKUP | Fix it, or narrow the guard's claims to what it checks | No |
   | Too big, substantial, or wholly unrelated | Files at Back Burner P3 in Phase 7 | No |

   A guard longer than the diff it protects is the wrong guard: state a smaller invariant.
   The loop exists to stop *fix → break → fix → break*. It is not a reason to avoid fixing.

   **Repeated gap class → enumerate before round 3.** If two rounds find the same shape of
   gap, round 3 may not be spawned until that class has been enumerated exhaustively (the
   Phase-3 enumerations) and the fixes verified against the list.

   **Cap: 3 FIX rounds.** A round that only carried filing candidates doesn't count. At the
   cap, STOP AND FLAG: say "hit the 3-round cap with the done-check still not clean", list
   what is outstanding, recommend ship or keep going, and **wait for the owner's call**. If
   they lift it, report and re-ask after two further rounds. The cap never applies to a
   regression this change introduced: at the cap with one outstanding, say so and ask.

   **Verdict:** `done` → Phase 7. `not-done` → apply the table. A round whose findings are
   ALL filing candidates is a `done`. A gap unresolvable in this pickup rides in the ship
   summary. Report rounds there (`done-check ✓ (round 2)`).

   **Skips:** docs-only or otherwise trivial diffs skip the done-check; state the skip and
   why. Any other bypass — the done-check on a real diff, or browser verification on an
   issue with REQs — needs the owner's explicit yes, asked in the Brief when foreseeable.

## Phase 7 — Ship (report, not gate)

1. Commit via `/commit`; PR to staging with `Relates to #<N>`.
2. Board: On Staging, on the event the repo's rules name (some repos move it at merge, not
   when the PR opens). Reuse the target's item id. **Dev stays** — permanent attribution.
   Check off satisfied ACs in the issue body.
3. Cascade: dated comment on each affected issue from the Phase-2/3 map; graduate dependents
   whose blockers all shipped (P2 → P1); check off this issue in its epic's order. Get ids
   from `resolve-next.py --item-id <N>`, never a full board re-pull. Epic drained → announce
   the new top-ranked epic in the ship summary and ask the user to confirm it as the next
   target.
4. **Late filing candidates** file at **Back Burner P3** now, per the Birth Protocol, and are
   listed in the summary. No ask here.

5. **Ship summary — ≤10 lines, plain English, past tense:**

```
#<N> shipped → <PR url>
<one sentence: the problem → what the app now does>
verified   build ✓ · tests ✓ · browser ✓ <or the stated skip>
review     <n> findings, all fixed <or "1 carried → asked below">
done-check ✓ (round <r>) <or "n gaps found, fixed (round <r>)" / "1 unresolved: <clause>" / stated skip>
also fixed <one clause each: found along the way, fixed in this PR> (omit if none)
filed      #A <one clause why> · #B <why>        (omit if none; placement per your
                                                    Phase-6 answer — Back Burner for
                                                    late finds, re-place in one line
                                                    if you disagree)
next up    #<M> — <handle>                        (advisory — from THIS cycle's
                                                    Phase-0 queue; do NOT re-pull
                                                    the board to compute it — the
                                                    next fresh /pickup resolves live)
```

## Releasing a claim (a pickup that stops before shipping)

A claim is a lock; a lock you don't ship you must release, or it silently blocks
the next resolver run. **Release when:** the Brief is answered **Hold**, a
tripwire aborts, you lost the optimistic-lock race, or you abandon the issue for
any reason before a PR exists.

Release =
- Board → its prior pickable status (**Todo**, or Backlog if it came from
  Backlog). If **nothing was built** (no branch, no commits), also **clear Dev**
  — there is no work to attribute, and a lingering Dev reads as a live claim. If
  partial work exists, leave Dev and say so in the release comment.
- Post the **release comment**:
  ```
  🔓 Released — <UTC-timestamp> · <reason>
  <!-- pickup:release -->
  ```

A pickup that **ships** never releases — the claim converts to permanent
attribution (Dev stays, per Phase 7).

## Planning Mode (KIND = Planning)

The deliverable is a **decision**, not code. Claim first exactly as Phase 1.1; no branch, no
PR, no build gates. If you exit without spawning execution issues or amending the issue,
release the claim.

1. Delegate the analysis per the escalation rule: landscape, options, consequences, a
   recommendation, at product altitude.
2. Walk it through with the user: short turns, consequences only, weeds on request.
3. Exit one of three ways (the user picks):
   - **Execute now** — it turned out small; reclassify KIND and continue as a normal pickup
     from Phase 1 step 3.
   - **Plan into the issue** — write the decided plan into the issue body (it becomes the
     governing doc); return it to Todo, re-scoped.
   - **Spawn execution issues** — file them per the Birth Protocol (parented, ordered,
     connected); close the planning issue with a comment recording the decision.
4. Close with a 5-line summary: what was decided, what was filed or amended, what's next.

## Errors

Issue doesn't exist → stop and report. Staging conflicts → resolve at
setup; ask only if genuinely ambiguous. Build/tests red after 2 fix
attempts → stop, ask, consequences framing. Already In Progress under another
dev, OR carrying an unreleased `pickup:claim` from another session, OR a branch
/ worktree already names it → it is claimed; route around it (bare `/pickup`
re-resolves and skips off-board claims). Not on the board → warn and skip board
steps (still post the claim comment — it is the lock).
