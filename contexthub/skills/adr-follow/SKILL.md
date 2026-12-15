---
name: adr-follow
description: Follow the project's accepted architecture decisions (ADRs) while changing code. Use BEFORE editing, creating, moving or deleting files in a ContextHub project, when planning a change, or when a code result lists governing decisions. Finds the accepted clauses that govern the files, states them in the plan, stops when the task would break one, and cites the respected clauses when done.
---

# Follow Accepted ADRs

Architecture decision records (ADRs) hold the rules a project has decided on. Each ADR has clauses D1..Dn. Clauses with status `accepted` are binding. `proposed` clauses are trial clauses: they warn only; mention them, do not obey them as rules. `superseded`, `rejected` and `withdrawn` clauses no longer apply.

Branch clauses: when the workspace has branch-scoped ADRs on (setting `adrs.flags.branch_scope_enabled`, off by default), a proposed clause linked to the branch you work on binds work on that branch like an accepted one (`basis: "branch"`). It is hidden on other branches, and still proposed: never call it accepted. A person approves it later; until then its proposer may still edit it.

## Prerequisites

An active project (`ch_get_memory_context`; on `NO_PROJECT` run `/contexthub:connect`).

## Workflow

Given: "$ARGUMENTS" (the change you are about to make)

### 1. Find the governing clauses

In Claude Code a PreToolUse hook adds the binding clauses that govern a file to your context
just before each Edit, Write or MultiEdit. When you see that "ContextHub: accepted ADR clauses
govern ..." text (or "ContextHub: ADR clauses govern ... (accepted, and proposed for your
branch)"), treat it as the result of this step for that file: the clauses bind you, a line
marked `(branch)` is a proposed clause linked to your branch (`(branch; replaces ADR-<n> D<k>)`
takes the place of that accepted clause on your branch), the `BROKEN` line means do not add to
that rule's violations, and trial clauses only warn. `[adr-hook:<code>]` means the answer is
incomplete: `project_ambiguous`, `deadline` or `lookup_failed` (the file may be governed) or
`branch_unknown` (branch clauses may bind here, but no branch was known); do the lookup below.
The hook sends only the file path. Your branch comes from, in order: the session pin
(`ch_set_context` `repos`), the work branch you reported, then the session mission's branch.
When your git branch changes, the plugin asks you to report it once with
`ch_set_context(work_branches='[{"repo_id":"<owner>/<repo>","branch":"<branch>","root":"<repo folder>"}]')`:
do that before the next ADR call or edit. A work branch decides only which ADR clauses apply and
which branch a clause you propose is linked to; it changes no code read. With a reported root
the hook maps a file to its repo even when the folder is not named like the repo; without one it
maps only files inside a folder named like a project repo. It fails open, so silence does not
prove nothing governs: still do the lookup below before planning a change. It does not cover
NotebookEdit.

List the files and folders you expect to touch, as `<owner>/<repo>:<path>` with the repo-root git path (`backend/api/...`).

- When a code result carries a `governing_decisions` field, use it. Tools that can carry it: `ch_ocxp_route`, `ch_ocxp_search`, `ch_ocxp_query`, `ch_ocxp_plan`, `ch_ocxp_entity`, `ch_ocxp_zoom`, `ch_ocxp_references`, `ch_ocxp_communities`, `ch_ocxp_gap_analysis`, `ch_ocxp_find_file`, `ch_ocxp_grep`, `ch_ocxp_file_read` and `ch_ocxp_diff`. Keys:
  - `decisions`: binding clauses that govern files in the result, closest match first (at most three with full text). Each has `clause` (for example "ADR-0001 D2"), `adr_id`, `title`, a one-sentence `decision`, the covered `path`, `match` (`symbol`, `file`, `folder` or `inside`: how closely the anchor covers it) and `rules` (the rule state). A branch clause also has `basis: "branch"`, and `replaces` when it takes the place of an accepted clause. Binding clauses are never cut from the block; past the size cap they lose their text, so read them.
  - `read`: the call to read the whole ADR, `ch_get_adr(adr_id=<adr_id>, tier='L2')`.
  - `shown_earlier`: clauses listed by id only, because you already saw their text this session (`adr_ids` maps their ADR numbers to ids). They still bind you; do not treat them as gone.
  - `on_trial` (and the count `on_trial_more`): proposed clauses on these files, `binding: false`, `enforcement: "warn_only"`. They warn and never block; mention them, do not obey them as rules.
  - `branch_unknown`: a count of branch clauses that may bind here, but no branch was known. Pass `branch` (below).
  - `unreadable`: ADRs whose stored record cannot be read; any of them may govern these files. Tell the user before editing.
- When the result has no `governing_decisions` field (nothing governs, or the lookup was skipped), or you have not read the files yet, call `ch_list_adrs` with `governs=["<owner>/<repo>:<path>", ...]` (a folder path covers everything under it). Use `tier="L2"` to get the clause list with status and implementation state. Or call `ch_get_governing(repo="<owner>/<repo>", path=["<path>", ...])` for the binding clauses with their rule state and the trial clauses. Both take `branch` (your git branch; default: the session pin for the repo, else your reported work branch, else the session mission's branch); when `ch_get_governing` answers `branch_unknown` (with a `branch_hint`), call again with `branch`.

Accepted clauses on non-superseded ADRs bind you, and so do branch clauses for your branch. `binding=true` on an ADR in `ch_list_adrs` means at least one clause is accepted: check each clause status, since the rest may still be proposed. At `tier="L2"` with a branch, a proposed clause's `branches` lists the `repo@branch` it is linked to.

### 2. State them in the plan

Before the first edit, write a short "Governing decisions" list in your plan or reply: `ADR-<n> D<k>: <title>` and how the change respects it. If none apply, say "no accepted ADR governs these files".

Drill into a clause with `ch_get_adr` (`tier="L3"`) only when the title and short text do not settle whether your change complies. Do not read full ADRs by default; it costs tokens.

### 3. If the task conflicts with a binding clause

Stop. Do not edit against it, and do not look for a workaround that keeps the letter and breaks the intent. Tell the user:

- which clause (`ADR-<n> D<k>`, title) and which part of the task conflicts,
- the two ways forward: (a) change the decision, by proposing an amending or superseding ADR (see `/contexthub:adr-capture`; `ch_create_adr` or `ch_update_adr` action `propose_clause` with a `supersedes` or `amends` link), or (b) a one-off exception, which only the user can grant as a waiver on the ContextHub dashboard.

A branch clause is still proposed: if you proposed it, you may edit or withdraw it (`ch_update_adr` `action="edit"` or `"withdraw_clause"`) once the user agrees; otherwise stop as above.

Change lifecycle for an accepted clause: the meaning changes, so a superseding clause (you propose it; never edit in place); a wording fix with the same meaning, so an erratum; one time-boxed exception, so a waiver with an end date; it no longer applies, so retire. Erratum, waiver and retire are human dashboard verbs.

Accept, reject, waive, erratum, retire, confirming a link, acknowledging a finding and unlinking a clause from a branch are human-only actions; MCP callers are refused with `HUMAN_VERB_ONLY`. Never try them. Continue only after the user confirms the clause was changed or waived, or narrows the task so it complies.

### 4. When you finish

Cite the clauses you respected in the PR description or final summary: `Respects ADR-<n> D<k>, ADR-<m> D<j>`. If you touched a governed file but found no clause that applied, say so. If the change moved or renamed governed files, run `/contexthub:adr-anchors`. If you made a new architectural choice, run `/contexthub:adr-capture`.

## Rules

- Accepted clauses are binding, and branch clauses bind work on their branch; other proposed clauses are not. Never describe a trial clause as a rule, or a branch clause as accepted.
- Never accept, reject, waive, correct or retire anything; ask the human to use the dashboard.
- A clause's `implementation` state ("decided, not implemented") does not weaken it: it still binds new work.
- Look up by file path, not by guessing ADR titles.

## Examples

```
/contexthub:adr-follow add a retry layer to the export job
/contexthub:adr-follow move session storage to Redis
```
