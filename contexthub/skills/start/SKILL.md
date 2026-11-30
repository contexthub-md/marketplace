---
name: start
description: Orientation map for working with ContextHub -- which ch_* tool or /contexthub skill to use for a given intent. Use when you are new to a ContextHub project, unsure which ContextHub tool/skill fits a task, deciding between similar-sounding tools (search vs discover vs memory, ocxp search vs query vs grep, record_decision vs create_memo vs write_context), or the user mentions ContextHub / ch_ tools / "what can ContextHub do". Use FIRST when orienting in a ContextHub project.
---

# ContextHub Start -- Router & Orientation

ContextHub is your project memory + code-intelligence layer: the `ch_*` MCP tools and a set of
`/contexthub:*` skills. This skill is the MAP -- it tells you which one to reach for. Skills stay
lazy-loaded; invoke the right one per intent rather than loading everything.

## First moves (any ContextHub project)

1. `ch_get_memory_context` -- call FIRST to orient (bundles project, mission, memos, sessions, decisions, auto-SOPs).
2. If you get `NO_PROJECT` / not connected -> `/contexthub:connect`.
3. Prefer `detail="summary"` on data tools; escalate only when needed.

## Intent -> what to use

| You want to... | Use |
|----------------|-----|
| Get oriented / "what's going on here" | `ch_get_memory_context`, then `/contexthub:status` |
| Project health: what needs attention | `ch_get_compass` (or `/contexthub:status`) |
| Understand the codebase / find where X is implemented / trace calls | `/contexthub:explore` |
| Plan a change / assess blast radius before coding | `/contexthub:plan` |
| Audit code quality / dead code / coverage | `/contexthub:analyze` |
| Search OUR project's reference docs (indexed library/framework repos) | `/contexthub:kb` |
| Multi-source research (web + external library docs + KB) | `/contexthub:research` |
| Recall a past decision ("what did we decide about X?") | `ch_search_memory` |
| Persist a session decision / working note you'll want to recall | `ch_record_decision` |
| Check which accepted architecture decisions (ADRs) govern files before editing | `/contexthub:adr-follow` |
| Record an architectural choice as a proposed ADR (a human accepts it) | `/contexthub:adr-capture` |
| Fix ADR anchors after moving, renaming or deleting governed code | `/contexthub:adr-anchors` |
| Flag an issue/bug/finding to track | `ch_create_memo` |
| Attach a file a mission's agents must read | `/contexthub:context`, Attach files to a mission |
| Save a note or document in mission or project docs | `/contexthub:context` (`ch_write_context`) |
| Create / update / track a mission | `/contexthub:mission` |
| Read a mission's phases/todos (the Weaver plan) | `ch_get_mission_plan` |
| Fix a phase/todo in a landed plan, or add/delete/reorder one | `ch_edit_mission_plan` |
| Pause/resume/kill a running plan, or approve the review gate | `ch_control_mission_plan` |
| Confirm a file you just attached | `ch_read_attachment` with the `doc_id` its attach result returned |
| Find and read a mission attachment later | `ch_search_attachments`, then `ch_read_attachment` |
| Read a Weaver plan's resources, or build a todo's context bundle | `ch_get_mission_resources` |
| Start dev on a mission (branch + index) | `/contexthub:mission-dev` |
| Import a GitHub repo | `/contexthub:import` |
| Write a runbook / deployment guide / SOP | `/contexthub:sop` or `/contexthub:sop-writer` |
| Deploy / merge / release | list + read the SOPs (`ch_list_sops` -> `ch_read_sop`) |
| Resume a previous session | `/contexthub:resume` |
| Post-run feedback / retro | `/contexthub:reflect` |

When unsure of a content type or what's available, query live (`ch_list_context_types`, `ch_list_projects`, `ch_list_missions`) rather than guessing -- the catalog changes.

## Tiebreakers for similar-sounding tools

**Recall / context (the 4 that sound alike):**
- `ch_get_memory_context` -- session orientation BUNDLE (start here).
- `ch_get_compass` -- project HEALTH dashboard (missions/memos/attention).
- `ch_search_memory` -- recall past **decisions/findings** (semantic, LTM).
- `ch_discover_context` -- search **knowledge**: project KB, docs, web, library docs.

**Code search (OCXP):**
- `ch_ocxp_search` -- by **meaning** ("auth middleware").
- `ch_ocxp_query` -- by **type/relationship** ("all Repository classes", "callers of X").
- `ch_ocxp_grep` -- **literal** string / regex.
- `ch_ocxp_route` -- task -> ordered **waypoints** to implement it.
- Always `ch_ocxp_warmup` first; OCXP needs an active project UUID (`ch_set_project`).

**Writing things down (3 that sound alike):**
- `ch_record_decision` -- a durable session DECISION or note you'll want to recall later. Architectural decisions with lasting effect go to ADRs instead (`/contexthub:adr-capture`, proposed only; a human accepts).
- `ch_create_memo` -- a trackable ISSUE/finding/alert (has status, gets resolved).
- `ch_write_context` -- a NOTE or DOCUMENT in mission/project docs. Never use a memo as a doc;
  never raw-S3. The research agents are not given these as input files.

**Files a mission's agents must read (attachments, not notes):**
- `ch_presign_attachment` -> run the returned curl -> pass the `upload_id` in `attachments` of
  `ch_create_mission` or to `ch_attach_file`, never both -> check the response: no `error`, and
  `status: "registered"` on every `attachment_results` entry (`registered: true` from
  `ch_attach_file`) -> confirm every text or PDF file with
  `ch_read_attachment(doc_id=<doc_id from that result>, level="l0")`: the returned `title` is
  the file name; an image has a null `doc_id` and no text to read
- On an `error` or a failed entry: a failure with `retryable: true` (storage or the reader did not
  answer) is sent again, the same file, at most twice, by the route it failed on: `ch_attach_file`
  again for a `ch_attach_file` failure; `attachments` of `ch_update_mission` with the returned
  `mission_id` for a failed `attachment_results` entry, never `ch_attach_file`, which does not link
  that upload to the mission; any other `error` is a verdict on the file: stop and report it by
  file name and `error_code`, and never create a second mission. Do not start research. Full
  recipe: `/contexthub:context`, Attach files to a mission.
- `ch_search_attachments(query=...)` finds a file later, across every attachment of the
  project; it does not confirm a file you just attached -> take the `doc_id` of a hit (a hit
  is one section; its `title` is a heading, not the file name) ->
  `ch_read_attachment(doc_id=..., level="l0")` -> the returned `title` is the file name.

**Weaver plan (structured phases/todos, not raw docs):**
- `ch_get_mission_plan` -- READ the plan. Note the `revision` and pass it back as `expected_revision`.
- `ch_edit_mission_plan` -- WRITE. `action="update"` (default) edits fields on a phase/todo;
  `add_phase`, `delete_phase`, `reorder_phases`, `add_todo`, `delete_todo`, `reorder_todos` change
  structure. Gating fields (`goal`, `dod_gate`, `completion`, a todo's `repo_id`) ARE editable.
- `ch_control_mission_plan` -- RUN control: pause/resume/kill, approve/reject the review gate, batch
  phase/todo status updates.
- `ch_get_mission_resources` -- the resources a plan's specs point at: list, read one, or assemble
  a todo's context bundle (`token_budget`). It scans mission scope only and is not the way to
  read a file uploaded before the mission existed; use `ch_search_attachments` for those.

**Show vs get:**
- `ch_show_*` -- renders a zero-token UI panel (user wants to SEE it).
- `ch_get_*` -- returns data for YOU to reason on.

**Skill vs the tool it wraps:** skills (`/contexthub:discover`, `/contexthub:kb`, `/contexthub:research`) orchestrate multi-step workflows over the tools; call the tool directly only for a one-shot.

## Skill lane clarifier (these three overlap)

- `/contexthub:kb` -- our project's OWN indexed reference repos (e.g. Strands, EMQX docs).
- `/contexthub:research` -- broadest: web (Tavily) + external library docs (Context7) + KB.
- `/contexthub:discover` -- general semantic search over project knowledge.

## Examples

```
/contexthub:start                      # show me the map
/contexthub:start how do I attach a file to a mission
/contexthub:start search code vs search docs vs search memory
```
