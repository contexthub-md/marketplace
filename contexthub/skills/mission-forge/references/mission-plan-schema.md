# Mission + plan creation: the real schema

Authoritative, code-verified reference for landing a ContextHub mission. Read this BEFORE calling
`ch_create_mission` or `ch_edit_mission_plan` -- every rule below was learned by a call that
failed or silently dropped data. Do not infer the schema from tool docstrings; they are shorter than
the truth.

Sources (contexthub-brain): `backend/api/features/core/mcp_server/tools/missions.py`,
`backend/api/features/core/weaver/domain.py`, `backend/api/features/core/weaver/router.py`,
`agentcore/src/flows/weaver/input_readiness.py`, `agentcore/src/flows/mission/pipeline.py`.

## How a plan comes to exist

A plan exists only after AgentCore generated it. No MCP tool lands a hand-authored plan on a
mission that has none: `ch_edit_mission_plan` answers 404 until a plan is there.

| Step | Tool |
|---|---|
| 1. Create the mission and generate its plan | `ch_create_mission(pipeline_mode="process")`, or `"plan"` to stop at `review` first, or `ch_generate_mission_plan` on an existing mission |
| 2. Read the generated plan | `ch_get_mission_plan(mission_id, detail="full")` |
| 3. Shape it into the plan you want | `ch_edit_mission_plan`: `update`, `add_phase`, `add_todo`, `delete_*`, `reorder_*` |

Once you have shaped a plan, do not generate again: `ch_generate_mission_plan`, and
`ch_update_mission(mission_id, status="approved")`, both run generation and OVERWRITE the plan
(`features/core/missions/router.py`, `status == APPROVED` branch).

---

# The plan schema

Phase and todo ids are minted by Brain (`P{n}`, `P{n}.{m}`). Use the ids you read from the plan.
Dependencies are `blocked_by` on both phases and todos. A phase with no `blocked_by` has no gate
and runs unordered, which is almost never what a multi-phase mission wants.

**`references` only exists inside `spec`.** Put typed references at `spec.references`.

**Set `repo_id` on every todo.** On a multi-repo project a todo with the wrong repo quietly
points work at the wrong code. Check it in the read-back.

## `spec` -- exactly ten fields, nothing else survives

```
name  location  spec_type  summary  inputs  outputs  behavior  constraints  edge_cases  references
```

`inputs`/`outputs`/`behavior`/`constraints`/`edge_cases` are `list[str]`. There is nowhere to put a
root cause, a verification procedure, or a known limitation -- fold those into `summary` (problem +
root cause) and `edge_cases` (prefix lines `VERIFY:` / `EDGE:`) or they are lost.

`spec.references` entries:

```json
{"type": "file", "label": "ch_create_memo", "target": "backend/.../memos.py:133-200", "description": "optional", "section": "optional markdown heading"}
```

`type` is one of `file | url | kb_result | research | spec | doc | decision`. A **bare string**
instead of an object is a 422 (`Input should be a valid dictionary or instance of SpecReference`).

## `dod_gate` -- the wire contract, and the trap

Discriminated on `check`. This union is duplicated byte-identically in three places -- brain
`weaver/domain.py`, agentcore `flows/weaver/models.py`, and weaver-hub `src-tauri/src/mission/plan.rs`.

```json
{"check": "command",       "run": "make predeploy-check", "expect_exit": 0, "repo": null}
{"check": "file_exists",   "path": "src/x.rs"}
{"check": "file_contains", "path": "src/x.rs", "contains": "fn foo"}
{"check": "prose",         "text": "human-graded criterion, recorded not run"}
```

**The command field is `run`, not `command`.** `{"check": "command", "command": "..."}` fails with
`dod_gate.0.command.run Field required`. There is no `commit_ancestor` check; commit evidence is
enforced separately by `report_todo_complete`. A `prose`-only goal-gated phase never auto-passes; it
waits for a recorded verdict.

**`file_exists` / `file_contains` MUST set `repo` on a multi-repo mission.** With `repo` unset the path
resolves against the mission worktree ROOT, which holds only repo DIRECTORIES -- the check can never
pass and the phase is unpassable by construction. This stuck two phases in a live mission. A `command`
check in the same gate that does set `repo` will pass and mask it.

## Always read the plan back

```
ch_get_mission_plan(mission_id, detail="full")          # or phase_id="P1" to keep it small
```

Confirm `phase_count` / `todo_count`, that every phase has the `blocked_by` you intended, and that
the specs still contain what you wrote. This read-back is the only way to see what was kept.

## Editing a plan

`ch_edit_mission_plan(mission_id, phase_id[, todo_id], action="update", updates={...},
status=..., expected_revision=...)`. A partial `updates` dict is safe -- only the keys you send are
written, the rest of the phase/todo is untouched.

| Editable on a phase | Editable on a todo |
|---|---|
| `name`, `order`, `blocked_by`, `config`, `todos`, `execution_target`, `approval_mode`, `goal`, `acceptance_criteria`, `completion`, `dod_gate`, `exit_criteria`, `rollback_strategy`, `observability` | `role`, `description`, `file_paths`, `blocked_by`, `estimate`, `context_keys`, `spec`, `execution_target`, `repo_id`, `repo_branch`, `task_type`, `ownership_type` |

The gating fields are editable -- a wrong `dod_gate`, `goal`, or `repo_id` is an edit, not a
reason to recreate the mission. **One exception:** `ownership_type` is a TODO field only. Brain's
`WeaverPhase` model has no such field (weaver-hub's Rust `Phase` struct does), so there is
nothing to set on a phase.

Sending a phase's whole `todos` array still rebuilds every entry as `WeaverTodo(**t)`, so each dict
must carry at least `id`, `role`, and `description` and anything you omit reverts to its default
(`status` back to `pending`). There is no longer a reason to reach for it: edit the one todo, or
reorder with the action below.

## Structural actions

`action` selects the operation. It defaults to `"update"`, which is byte-identical to the old
field-edit behaviour -- existing callers are unaffected.

| action | what it does |
|---|---|
| `update` (default) | writes `updates` onto the phase, or onto the todo when `todo_id` is given |
| `add_phase` / `add_todo` | appends a new phase (`updates`: `name`, optional `config`, `blocked_by`, `position`), or a todo to `phase_id` (`updates`: `role`, `description`, optional `blocked_by`, `position`); set every other field with a following `update` |
| `delete_phase` / `delete_todo` | removes one |
| `reorder_phases` / `reorder_todos` | rewrites the order from an id list |

Generated ids come off a persisted high-water mark, never `len(array)`, so a deleted id is never
reused. Ids match `^P\d+$` (phase) and `^P\d+\.\d+$` (todo) -- weaver-hub's `sync_plan_status` git
scan depends on that shape.

## What the edit path rejects

- **422 on a malformed `dod_gate`**, and nothing is persisted. The command check's field is `run`
  here too; `command` is a 422.
- **422 on `completion: "goal_gated"` when that would leave an EMPTY `dod_gate`.** An empty gate can
  never pass, so the phase could never complete -- and silently downgrading it to `task_list` would
  make the phase read COMPLETE with its checks never run (a phantom completion).
- Switching a phase `goal_gated` -> `task_list` **RETAINS** `dod_gate` (inert while `task_list`).
  Nothing is destroyed.
- **422 listing the valid values** on an unknown `completion` (`task_list|goal_gated`), `task_type`
  (`standard|weaved`), or `ownership_type` (`agent|agent_human|human`).
- **422 on a reorder list that is not a COMPLETE permutation** of the current ids -- omitting an id
  does not delete it, the whole call is rejected.
- **409 NAMING the blocking referent** on a delete that would leave a dangling
  `blocked_by` edge. It never cascades: a dangling edge is dropped silently at both ends
  (Brain sanitises on every construction, weaver-hub's loader strips unknown edges on load), so a
  cascade would delete work nobody asked to delete.
- **409 on deleting a Running phase or an `in_progress` todo.** Stop it first.
- Deleting the **last** todo in a phase IS allowed -- the phase completes on the next pass rather than
  becoming uncompletable.

## `expected_revision` -- optimistic concurrency

Pass the `revision` you read from `ch_get_mission_plan` and a stale write is rejected with 409 instead
of clobbering a concurrent writer. Omit it and the write is last-write-wins.

It is honoured on the phase/todo field PUTs and on every structural action, but the **status-only path
is deliberately UNGUARDED** -- Weaver persists its own run record and holds no revision. Passing
`expected_revision` together with a status-only update returns a clear validation error rather than
silently ignoring the guard.

---

# Create the mission, let AgentCore analyse

## `ch_create_mission(pipeline_mode=...)`

- `open` -- register only, no AgentCore call.
- `plan` -- registers, then runs the AgentCore mission pipeline (MISSION.md, research, docs) and
  stops at `review` for a human.
- `process` -- the same, continuing into weaver-plan generation with no manual approve step.

`project_id` is **required** for `plan` and `process`; the tool rejects up front rather than leaving a
mission stuck at intake.

Always pass `pipeline_mode`. Without it the mode depends on the project:
a `ch_create_mission` call that leaves `pipeline_mode` out defaults to `"plan"` when a project
is set, passed or from the session, and to `"open"` only with no project. Register-only is
`pipeline_mode="open"`, passed explicitly.

The brief AgentCore researches is `"# {title}\n\n{description}"` -- nothing else. Invest in
`description`: it decides how close the generated plan is to the one you want. `requested_outputs`
left out takes the workspace or project setting for `open` and `plan` missions; the platform
value is `["findings-report"]`.

Poll `ch_get_mission(mission_id)` for `status` and `weaver_plan_status`:
`generating -> gathering -> structuring -> storing -> ready | failed`.

## Attachments are the only files the research agents read

`attachments` of `ch_create_mission` takes `{"filename", "mime_type", "content_base64"}` or
`{"filename", "mime_type", "upload_id"}` entries. The recipe lives in one place:
`/contexthub:context`, Attach files to a mission. The response carries `attachment_results`, one
`{attachment_id, doc_id, filename, status, version_id, error, error_code, retryable, unreadable}`
per file. Any file with `status: "error"` blocks dispatch of `plan` / `process` and the response
says `error: "ATTACHMENT_REGISTRATION_FAILED"`: send it again only if `retryable` is true,
otherwise stop and report it, and do not research without it. An
existing mission gets its files through the recipe's existing-mission step. Notes written with
`ch_write_context` are not given to the agents.

## Clear the input-readiness gate or generation stops

`agentcore/src/flows/weaver/input_readiness.py` scores six checks and needs **>= 0.60 (4 of 6)**:

`has_goals`, `has_title`, `has_description`, `has_mission_content` (content > 100 chars),
`has_impl_plan_phases`, `has_implementation_plan_file` (`docs/implementation-plan.md`).

A bare title + short description scores 3/6 and is **not ready**. The cheap way to clear it at
creation time: pass `goals` AND a `description` longer than 100 characters -- title + description +
goals + content-length = 4/6. The last two checks come from a completed research phase, so a mission
created `pipeline_mode="plan"` earns them on the way through.

## `ch_generate_mission_plan(mission_id)`

Triggers plan generation on a mission that already has content (from `pipeline_mode="plan"`/`process`,
or docs you wrote). Fails the readiness gate if the mission is thin. Use this to re-generate, or to
generate after enriching a mission created with `pipeline_mode="open"`.

`ch_update_mission(mission_id, status="approved")` fires the same generation (and sets
`weaver_plan_status="generating"`). Never do either to a plan you have already shaped.
