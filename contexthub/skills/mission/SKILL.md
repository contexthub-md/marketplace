---
name: mission
description: Mission management -- list, create, update, and track development missions. Use when working with tasks, stories, or bugs in ContextHub.
---

# Mission Management with ContextHub

Manage development missions (tasks, stories, bugs) through ContextHub.

## Workflow

Given: "$ARGUMENTS" (mission action or query)

### List Missions

Call `ch_list_missions` to see current missions.
- Filter by `status`: active, completed, paused, archived
- Filter by `project_id` to scope to a specific project

### Get Mission Details

Call `ch_get_mission` with the mission ID for full details including:
- Goals, notes, and progress
- Related memos (issues, findings)
- Current status and priority

### Create a Mission

Two shapes. Every mission starts with `ch_create_mission`; a plan exists only after AgentCore
generated it, and you shape it afterwards with `ch_edit_mission_plan`.

**1. Register only (no plan, no analysis).**
`ch_create_mission(title, description, project_id, priority, pipeline_mode="open")`:
- `title`: What needs to be done
- `description`: Details and acceptance criteria
- `project_id`: Which project this belongs to
- `priority`: low, medium, high, critical
- `pipeline_mode="open"`: registers a mission shell and calls no AgentCore

Always pass `pipeline_mode`. Without it the mission is not register-only:
a `ch_create_mission` call that leaves `pipeline_mode` out defaults to `"plan"` when a project
is set, passed or from the session, and to `"open"` only with no project. The research run
then starts inside the create call, before any file you meant to attach afterwards.

**2. No plan, let AgentCore analyse it.** Same call plus `pipeline_mode="plan"` (research + docs, stops
at `review` for a human) or `pipeline_mode="process"` (continues into weaver-plan generation with no
approve step). `project_id` is required. AgentCore's brief is `"# {title}\n\n{description}"` and
nothing else, and its readiness gate needs 4 of 6 checks -- so pass `goals` and a description over 100
characters or generation stops. Poll `ch_get_mission` for `weaver_plan_status`
(`generating -> gathering -> structuring -> storing -> ready | failed`). To generate on a mission that
already has content, call `ch_generate_mission_plan(mission_id)`.

**Your own phases and todos.** No MCP tool lands a hand-authored plan on a mission that has none.
Create with `pipeline_mode="process"`, wait for `weaver_plan_status` `ready`, read the plan with
`ch_get_mission_plan`, then shape it with `ch_edit_mission_plan` (`update`, `add_phase`,
`add_todo`, `delete_*`, `reorder_*`). Read `../mission-forge/references/mission-plan-schema.md`
first: the spec and `dod_gate` schema is not guessable from the docstring. Do not generate again
after shaping: that overwrites the plan. For the full research-and-author pipeline use
`/contexthub:mission-forge`.

**Attachments.** Files the research agents must read (md, json, text, images, PDFs) go in
`attachments` of `ch_create_mission`, never in a note. Recipe: `/contexthub:context`, Attach files
to a mission. After the create call the response must carry no `error` and every
`attachment_results` entry must show `status: "registered"`. If not, follow the recipe's failure
rule (send the file again only when `retryable` is true, otherwise stop and report it by file
name and `error_code`); do not start or continue the research. Then confirm each text or PDF
file by the `doc_id` its entry returned, as the recipe says; an image has no text to read. An
existing mission gets its files through the recipe's existing-mission step.

### Update Progress

Call `ch_update_mission` to:
- Change `status`: active, completed, paused, archived
- Set `progress`: 0-100 percentage
- Update `priority` or add `notes`

### Record Decisions

When important decisions are made during mission work, persist them with `ch_record_decision`:
- `content`: the decision text
- `decision_type`: architecture, scope, priority, technical, process
- `mission_id`: links the decision to the mission

Recorded decisions are searchable across future sessions via `ch_search_memory`.

## Examples

```
/contexthub:mission list active missions for project brain
/contexthub:mission create "Fix EMQX reconnection logic" priority=high
/contexthub:mission update M-001 status=completed progress=100
```
