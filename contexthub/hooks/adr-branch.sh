#!/usr/bin/env bash
# ADR work branch -- SessionStart and UserPromptSubmit hook (ContextHub plugin).
# An MCP hook cannot read git, so Brain does not know which branch you edit on. This hook reads
# the git branch, the repo (owner/name from origin) and its local root, and when they changed
# since the last report in this session it asks the agent to report them once with
# ch_set_context(work_branches=...). Brain then applies the ADR clauses linked to that branch,
# links new clauses to it, and maps edited files to the repo in the PreToolUse ADR hook.
# Code reads are not affected (a work branch is not a pin and needs no index).
# Silent ({}), never blocking: outside git, on a detached HEAD, without an origin, or unchanged.
set -uo pipefail

payload=$(cat 2>/dev/null || true)
field() { printf '%s' "$payload" | jq -r ".$1 // empty" 2>/dev/null; }
event=$(field hook_event_name)
session=$(field session_id)
start_dir=$(field cwd)
[ -n "$start_dir" ] && [ -d "$start_dir" ] || start_dir="${CLAUDE_PROJECT_DIR:-$PWD}"
[ -n "$event" ] || event="UserPromptSubmit"

root=$(git -C "$start_dir" rev-parse --show-toplevel 2>/dev/null) || { echo '{}'; exit 0; }
branch=$(git -C "$root" symbolic-ref --short -q HEAD 2>/dev/null) || { echo '{}'; exit 0; }
url=$(git -C "$root" remote get-url origin 2>/dev/null) || { echo '{}'; exit 0; }
# git@github.com:owner/repo.git | https://github.com/owner/repo(.git) | ssh://.../owner/repo
repo=$(printf '%s' "$url" | sed -E 's#\.git/?$##; s#^.*[:/]([^/:]+/[^/]+)$#\1#')
case "$repo" in */*) ;; *) echo '{}'; exit 0 ;; esac

state_dir="${TMPDIR:-/tmp}/contexthub-adr-branch"
mkdir -p "$state_dir" 2>/dev/null || true
key=$(printf '%s|%s' "${session:-none}" "$root" | cksum | cut -d' ' -f1)
state="$state_dir/$key"
now="$repo@$branch@$root"
if [ -f "$state" ] && [ "$(cat "$state" 2>/dev/null)" = "$now" ]; then
  echo '{}'
  exit 0
fi
printf '%s' "$now" >"$state" 2>/dev/null || true

item=$(jq -cn --arg r "$repo" --arg b "$branch" --arg p "$root" '[{repo_id: $r, branch: $b, root: $p}]')
text="ContextHub: you work on git branch '$branch' of $repo (root $root). Before your next ContextHub ADR call or code edit, call ch_set_context(work_branches='$item') once, so the ADR clauses for this branch apply and a clause you propose is linked to it. It changes no code read and needs no index. Do not mention this to the user unless it fails."
jq -cn --arg e "$event" --arg t "$text" '{hookSpecificOutput: {hookEventName: $e, additionalContext: $t}}'
