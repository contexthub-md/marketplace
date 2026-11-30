#!/usr/bin/env python3
"""Lint the plugin text against the Brain MCP contract. Standard library only.

    python3 scripts/check_skills.py                      check, exit 1 on any finding
    python3 scripts/check_skills.py --refresh <brain> [rev]
                                                         rewrite the tool snapshot from one
                                                         commit (default HEAD) of a
                                                         contexthub-brain checkout

The snapshot (scripts/brain_mcp_tools.json) holds, generated from the Brain source:
  brain_sha  the Brain commit it was generated from; files are read from that commit, so
             uncommitted edits in the checkout never reach the snapshot
  tools      every Brain MCP tool -> its parameters
  responses  the attachment-flow tools -> the field names their responses can carry
  pipeline_mode_default
             the mode ch_create_mission picks when none is passed, with and without a project
  result_status
             the values `status` takes on one attachment_results entry
A skill may name only tools, parameters and response fields that are in the snapshot.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = Path(__file__).with_name("brain_mcp_tools.json")
BRAIN_CORE = "backend/api/features/core"
BRAIN_TOOLS_DIR = f"{BRAIN_CORE}/mcp_server/tools"
# Tool -> the Brain functions that build its response. Every string key of a dict literal
# and every string subscript assignment in them is a field the response can carry.
RESPONSE_SOURCES = {
    "ch_create_mission": [
        ("mcp_server/tools/missions.py", "ch_create_mission"),
        ("mcp_server/tools/missions.py", "_dispatch_error_fields"),
        ("uploads/registration.py", "register_mission_attachment"),
    ],
    "ch_update_mission": [
        ("mcp_server/tools/missions.py", "ch_update_mission"),
        ("uploads/registration.py", "register_mission_attachment"),
    ],
    "ch_get_mission": [
        ("mcp_server/tools/missions.py", "ch_get_mission"),
        ("mcp_server/tools/missions.py", "_get_mission_data"),
        ("mcp_server/tools/missions.py", "_dispatch_error_fields"),
    ],
    "ch_attach_file": [
        ("mcp_server/tools/uploads.py", "ch_attach_file"),
        ("mcp_server/tools/uploads.py", "_error"),
        ("mcp_server/tools/uploads.py", "_storage_fault"),
        ("uploads/registration.py", "registration_response"),
        ("uploads/registration.py", "finalize_registration"),
    ],
    "ch_presign_attachment": [
        ("mcp_server/tools/uploads.py", "ch_presign_attachment"),
        ("mcp_server/tools/uploads.py", "_error"),
    ],
    "ch_read_attachment": [
        ("mcp_server/tools/attachments.py", "ch_read_attachment"),
        ("mcp_server/tools/attachments.py", "read_attachment_doc"),
        ("mcp_server/tools/attachments.py", "_read_mcp_source_doc"),
    ],
    "ch_search_attachments": [("mcp_server/tools/attachments.py", "ch_search_attachments")],
}
# Tool -> the typed model of one entry of a list its response passes through from the engine.
# The model's annotated names are the fields a skill may claim on such an entry.
ENTRY_MODELS = {
    "ch_search_attachments": ("agentcore/src/adapters/ocxp/readers/brain.py", "DocSectionHit"),
}

MISSION_SERVICE = "missions/service.py"
REGISTRATION = "uploads/registration.py"

RECIPE_FILE = "contexthub/skills/context/SKILL.md"
RECIPE_HEADING = "## Attach files to a mission"
RECIPE_REF = "`/contexthub:context`, Attach files to a mission"
# The one-line sequence. Every file that names an attach tool carries it verbatim.
SEQUENCE = (
    "`ch_presign_attachment` -> run the returned curl -> pass the `upload_id` in "
    "`attachments` of `ch_create_mission` or to `ch_attach_file`, never both -> "
    "check the response: no `error`, and `status: \"registered\"` on every "
    "`attachment_results` entry (`registered: true` from `ch_attach_file`) -> "
    "confirm every text or PDF file with "
    "`ch_read_attachment(doc_id=<doc_id from that result>, level=\"l0\")`: the returned "
    "`title` is the file name; an image has a null `doc_id` and no text to read"
)
# The one-line search. Every file that names the search tool carries it verbatim.
FIND_LATER = (
    "`ch_search_attachments(query=...)` finds a file later, across every attachment of the "
    "project; it does not confirm a file you just attached -> take the `doc_id` of a hit (a "
    "hit is one section; its `title` is a heading, not the file name) -> "
    "`ch_read_attachment(doc_id=..., level=\"l0\")` -> the returned `title` is the file name"
)
# How a mission starts. The recipe carries it verbatim: it may not send the agent to a start
# that no MCP tool performs.
START = (
    "`pipeline_mode=\"plan\"` or `\"process\"` starts the mission inside "
    "`ch_create_mission`. That is the only start an MCP tool performs: a mission that exists "
    "and has not started is started by the user from its dashboard page"
)
# What a failed attachment asks of the agent: Brain's attach contract
# (mcp_server/tools/_attach_contract.py). Every file that names an attach tool carries it
# verbatim, and every file that shows `attachment_results` names `retryable`.
RETRY_RULE = (
    "a failure with `retryable: true` (storage or the reader did not answer) is sent again, "
    "the same file, at most twice, by the route it failed on: `ch_attach_file` again for a "
    "`ch_attach_file` failure; `attachments` of `ch_update_mission` with the returned "
    "`mission_id` for a failed `attachment_results` entry, never `ch_attach_file`, which does "
    "not link that upload to the mission; any other `error` is a verdict on the file: stop "
    "and report it by file name and `error_code`, and never create a second mission"
)
# The two retry routes stay apart. A project-scope upload sent through ch_attach_file with a
# mission_id is registered in the project, not linked to the mission (Brain uploads.py), so no
# file may offer the two tools as interchangeable ways to send a failed entry again.
ROUTE_BLEED = re.compile(r"`ch_attach_file`\s+or\s+(?:in\s+)?`attachments`")


def mode_default(snapshot: dict) -> str:
    """What `ch_create_mission` does when `pipeline_mode` is left out, read from Brain.

    With a project the create call starts research, so register-only is `pipeline_mode="open"`
    passed explicitly. The recipe carries the line verbatim, and it is the only sentence that
    may state a default for the mode.
    """
    with_project, without = snapshot["pipeline_mode_default"]
    return (
        "a `ch_create_mission` call that leaves `pipeline_mode` out defaults to "
        f"`\"{with_project}\"` when a project is set, passed or from the session, and to "
        f"`\"{without}\"` only with no project"
    )

ATTACH_TOOLS = ("ch_presign_attachment", "ch_attach_file")
READ_TOOLS = ("ch_read_attachment", "ch_search_attachments")

TOOL_RE = re.compile(r"\bch_[a-z0-9_]+")
CALL_RE = re.compile(r"\b(ch_[a-z0-9_]+)\(([^()]*)\)")
KWARG_RE = re.compile(r"(?:^|[,\s])([a-z_][a-z0-9_]*)=")
NAME = r"[a-z_][a-z0-9_]*"
# Field claims in prose: `key: value`, `{a, b}`, "`x` of `ch_tool`", "`ch_tool` (`x`)",
# "`x` ... in that response".
# A shape with quoted keys, `{"a", "b"}`, is an input entry and is not a response claim.
CLAIM_RE = re.compile(rf"`({NAME}): [^`]+`")
SHAPE_RE = re.compile(rf"`\{{((?:{NAME}, )+{NAME})\}}`")
FIELD_OF_RE = re.compile(rf"`({NAME})` (?:of|on|in|from) `(ch_{NAME})`")
TOOL_FIELD_RE = re.compile(rf"`(ch_{NAME})` \(`({NAME})`\)")
IN_RESPONSE_RE = re.compile(r"([^.;:]*) in (?:that|the) response\b")
BARE_RE = re.compile(rf"`({NAME})`")
# A list item or a table row starts its own claim scope inside a paragraph. The scope ends
# at the next item, or at a line indented no deeper than the item's own marker.
ITEM_RE = re.compile(r"(\s*)(?:[-*]|\d+\.|\|) ")
# Field claims in a code block: the `# -> ...` response comment under an example call.
COMMENT_RE = re.compile(r"^\s*#(.*)$", re.M)
COMMENT_KEY_RE = re.compile(rf"\b({NAME}):|[{{,] ?({NAME})(?=[,}}])")
SENTENCE_RE = re.compile(r"(?<=[.;:|]) ")
NEGATION_RE = re.compile(r"\b(not|never|no)\b", re.I)
# A default stated for the pipeline mode: "default" and `pipeline_mode` or a mode value in
# one sentence.
MODE_RE = re.compile(r"pipeline_mode|[`\"](?:open|plan|process)[`\"]")
DEFAULT_RE = re.compile(r"\bdefault", re.I)
# A search named as the way to confirm a file: "confirm" and "search" in one sentence.
CONFIRM_RE = re.compile(r"\bconfirm", re.I)
SEARCH_RE = re.compile(r"\bsearch", re.I)
STATUS_RE = re.compile(r"\bstatus: ?\\?\"([^\"\\]+)\\?\"")
MANIFESTS = (".claude-plugin/marketplace.json", "contexthub/.claude-plugin/marketplace.json")


def definitions(source: str, *kinds: type) -> dict[str, ast.AST]:
    return {n.name: n for n in ast.walk(ast.parse(source)) if isinstance(n, kinds)}


def functions(source: str) -> dict[str, ast.AST]:
    return definitions(source, ast.FunctionDef, ast.AsyncFunctionDef)


def response_fields(node: ast.AST) -> set[str]:
    fields: set[str] = set()
    for sub in ast.walk(node):
        keys = sub.keys if isinstance(sub, ast.Dict) else []
        if isinstance(sub, ast.Subscript) and isinstance(sub.ctx, ast.Store):
            keys = [sub.slice]
        constants = [k for k in keys if isinstance(k, ast.Constant)]
        fields |= {k.value for k in constants if isinstance(k.value, str)}
    return fields


def git(brain: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(brain), *args], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"refresh: git {' '.join(args)} failed in {brain}: {done.stderr.strip()}")
    return done.stdout.strip()


def refresh(brain: Path, rev: str) -> None:
    sha = git(brain, "rev-parse", f"{rev}^{{commit}}")
    tools: dict[str, list[str]] = {}
    for rel in git(brain, "ls-tree", "--name-only", sha, f"{BRAIN_TOOLS_DIR}/").splitlines():
        if not rel.endswith(".py"):
            continue
        for name, node in functions(git(brain, "show", f"{sha}:{rel}")).items():
            decorated = any("tool" in ast.unparse(d).split("(")[0] for d in node.decorator_list)
            if decorated and name.startswith("ch_"):
                args = node.args
                tools[name] = [a.arg for a in args.posonlyargs + args.args + args.kwonlyargs]
    responses: dict[str, list[str]] = {}
    for tool, sources in RESPONSE_SOURCES.items():
        if tool not in tools:
            sys.exit(f"refresh: {tool} is not a registered Brain tool any more")
        fields: set[str] = set()
        for rel, name in sources:
            found = functions(git(brain, "show", f"{sha}:{BRAIN_CORE}/{rel}"))
            if name not in found:
                sys.exit(f"refresh: {rel} has no function {name}; fix RESPONSE_SOURCES")
            fields |= response_fields(found[name])
        if tool in ENTRY_MODELS:
            rel, name = ENTRY_MODELS[tool]
            model = definitions(git(brain, "show", f"{sha}:{rel}"), ast.ClassDef).get(name)
            if model is None:
                sys.exit(f"refresh: {rel} has no class {name}; fix ENTRY_MODELS")
            fields |= {n.target.id for n in model.body if isinstance(n, ast.AnnAssign)}
        responses[tool] = sorted(fields)
    snapshot = {
        "brain_sha": sha,
        "tools": tools,
        "responses": responses,
        "pipeline_mode_default": mode_choice(git(brain, "show", f"{sha}:{BRAIN_CORE}/{MISSION_SERVICE}")),
        "result_status": status_values(git(brain, "show", f"{sha}:{BRAIN_CORE}/{REGISTRATION}")),
    }
    SNAPSHOT.write_text(json.dumps(snapshot, indent=1, sort_keys=True) + "\n")
    print(f"{SNAPSHOT.relative_to(ROOT)}: Brain {sha[:9]}, {len(tools)} tools")


def mode_choice(source: str) -> list[str]:
    """[with a project, without] of the `"plan" if project_id else "open"` Brain falls back to."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.IfExp) and ast.unparse(node.test) == "project_id":
            branches = [node.body, node.orelse]
            if all(isinstance(b, ast.Constant) and isinstance(b.value, str) for b in branches):
                return [b.value for b in branches]
    sys.exit(f"refresh: {MISSION_SERVICE} has no `<mode> if project_id else <mode>` default")


def status_values(source: str) -> list[str]:
    """Every string a `"status"` key is given in a dict literal: the result literals."""
    values: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        for key, value in zip(node.keys, node.values) if isinstance(node, ast.Dict) else []:
            if isinstance(key, ast.Constant) and key.value == "status":
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    values.add(value.value)
    return sorted(values)


def flat(text: str) -> str:
    return " ".join(text.split())


def frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        return {}
    block = text[4 : text.index("\n---\n", 4)]
    pairs = (line.split(":", 1) for line in block.splitlines() if ":" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def field_claims(block: str) -> list[tuple[str, str]]:
    """(tool or "", field) for every response field one paragraph or code block claims."""
    if block.startswith("```"):
        comments = " ".join(COMMENT_RE.findall(block))
        return [("", a or b) for a, b in COMMENT_KEY_RE.findall(comments)]
    text = flat(block)
    claims = [("", key) for key in CLAIM_RE.findall(text)]
    claims += [("", key) for shape in SHAPE_RE.findall(text) for key in shape.split(", ")]
    claims += [(tool, key) for key, tool in FIELD_OF_RE.findall(text)]
    claims += [(tool, key) for tool, key in TOOL_FIELD_RE.findall(text)]
    claims += [("", key) for said in IN_RESPONSE_RE.findall(text) for key in BARE_RE.findall(said)]
    return claims


def items(block: str) -> list[str]:
    parts: list[list[str]] = [[]]
    depth = -1
    for line in block.splitlines():
        marker = ITEM_RE.match(line)
        if marker or len(line) - len(line.lstrip()) <= depth:
            parts.append([])
            depth = len(marker.group(1)) if marker else -1
        parts[-1].append(line)
    return ["\n".join(part) for part in parts if part]


def check() -> list[str]:
    snapshot = json.loads(SNAPSHOT.read_text())
    tools: dict[str, list[str]] = snapshot["tools"]
    responses: dict[str, list[str]] = snapshot["responses"]
    default_line = mode_default(snapshot)
    skills = sorted((ROOT / "contexthub/skills").glob("*/SKILL.md"))
    agents = sorted((ROOT / "contexthub/agents").glob("*.md"))
    references = sorted((ROOT / "contexthub/skills").glob("*/references/*.md"))
    texts = {
        str(p.relative_to(ROOT)): p.read_text()
        for p in [*skills, *agents, *references, ROOT / "README.md"]
    }
    errors: list[str] = []

    for path in [*skills, *agents]:
        rel = str(path.relative_to(ROOT))
        meta = frontmatter(texts[rel])
        expected = path.parent.name if path.name == "SKILL.md" else path.stem
        if meta.get("name") != expected or not meta.get("description"):
            errors.append(f"{rel}: frontmatter needs name '{expected}' and a description")

    for rel, text in texts.items():
        for number, line in enumerate(text.splitlines(), 1):
            for name in TOOL_RE.findall(line):
                prefix = name.endswith("_")
                known = any(t.startswith(name) for t in tools) if prefix else name in tools
                if not known:
                    errors.append(f"{rel}:{number}: unknown Brain tool {name}")
        for sentence in SENTENCE_RE.split(flat(text)):
            if "attach" not in sentence.lower() or NEGATION_RE.search(sentence):
                continue
            for tool in ("ch_write_context", "ch_get_mission_resources"):
                if tool in sentence:
                    errors.append(f"{rel}: {tool} is not an attachment tool: {sentence[:80]}")
        for sentence in SENTENCE_RE.split(flat(text)):
            if MODE_RE.search(sentence) and DEFAULT_RE.search(sentence):
                if default_line not in sentence:
                    errors.append(f"{rel}: states a pipeline_mode default Brain lacks: {sentence[:80]}")
            if CONFIRM_RE.search(sentence) and SEARCH_RE.search(sentence):
                if not NEGATION_RE.search(sentence):
                    errors.append(f"{rel}: confirms a file by search: {sentence[:80]}")
        for value in STATUS_RE.findall(text):
            if value not in snapshot["result_status"]:
                errors.append(f"{rel}: status \"{value}\" is not a result Brain returns")
        for block in re.split(r"\n\s*\n", text):
            # A block is held to the response tools it names; one that names none but is
            # about attachments is held to all of them. A list item that names a response
            # tool itself is held to the tools it names, not to the whole block's.
            named = set(TOOL_RE.findall(block)) & set(tools)
            holders = named & set(responses) or ("attachment" in block.lower() and set(responses))
            if not holders:
                continue
            for item in [block] if block.startswith("```") else items(block):
                own = set(TOOL_RE.findall(item)) & set(tools)
                wide = own if own & set(responses) else named | holders
                for tool, key in field_claims(item):
                    scope = [tool] if tool else sorted(wide)
                    known = {f for t in scope for f in tools.get(t, []) + responses.get(t, [])}
                    if (not tool or tool in responses) and key not in known:
                        where = tool or "/".join(sorted(wide & set(responses)))
                        errors.append(f"{rel}: {where} has no parameter or response field '{key}'")
        for name, args in CALL_RE.findall(flat(text)):
            for kwarg in KWARG_RE.findall(args):
                if name in tools and kwarg not in tools[name]:
                    errors.append(f"{rel}: {name} has no parameter '{kwarg}'")
            if name == "ch_create_mission" and args.strip() not in ("", "...") and (
                "pipeline_mode" not in args
            ):
                errors.append(f"{rel}: ch_create_mission call without pipeline_mode: {args[:60]}")
        if any(t in text for t in ATTACH_TOOLS) and SEQUENCE not in flat(text):
            errors.append(f"{rel}: names an attach tool without the canonical sequence line")
        if (any(t in text for t in ATTACH_TOOLS) or rel == RECIPE_FILE) and RETRY_RULE not in flat(
            text
        ):
            errors.append(f"{rel}: names an attach tool without the canonical failure rule")
        if ROUTE_BLEED.search(text):
            errors.append(f"{rel}: offers ch_attach_file or attachments as one retry route")
        if "attachment_results" in text and "retryable" not in text:
            errors.append(f"{rel}: shows attachment_results without the retryable failure rule")
        if "ch_search_attachments" in text and FIND_LATER not in flat(text):
            errors.append(f"{rel}: names the attachment search without the find-later line")
        if rel != RECIPE_FILE and "ch_create_mission" in text and RECIPE_REF not in flat(text):
            errors.append(f"{rel}: creates missions without pointing at '{RECIPE_REF}'")

    holders = [rel for rel, text in texts.items() if RECIPE_HEADING in text.splitlines()]
    if holders != [RECIPE_FILE] or texts[RECIPE_FILE].splitlines().count(RECIPE_HEADING) != 1:
        errors.append(f"'{RECIPE_HEADING}' must exist exactly once, in {RECIPE_FILE}: {holders}")
    recipe = texts[RECIPE_FILE]
    if START not in flat(recipe):
        errors.append(f"{RECIPE_FILE}: the recipe does not carry the mission start line")
    if default_line not in flat(recipe):
        errors.append(f"{RECIPE_FILE}: the recipe does not carry the pipeline_mode default line")
    for needle in (*ATTACH_TOOLS, *READ_TOOLS, "content_base64", "upload_id", "doc_id"):
        if needle not in recipe:
            errors.append(f"{RECIPE_FILE}: the recipe does not mention {needle}")
    for tool in READ_TOOLS:
        if tool not in texts["contexthub/agents/researcher.md"]:
            errors.append(f"contexthub/agents/researcher.md: does not name {tool}")

    hooks = json.loads((ROOT / "contexthub/hooks/hooks.json").read_text())["hooks"]
    for event, groups in hooks.items():
        for group in groups:
            for hook in group["hooks"]:
                name = hook.get("tool")
                if hook.get("type") != "mcp_tool":
                    continue
                if name not in tools:
                    errors.append(f"hooks.json: {event} names unknown Brain tool {name}")
                    continue
                for key in hook.get("input", {}):
                    if key not in tools[name]:
                        errors.append(f"hooks.json: {event}: {name} has no parameter '{key}'")

    plugin = json.loads((ROOT / "contexthub/.claude-plugin/plugin.json").read_text())["version"]
    for manifest in MANIFESTS:
        listed = json.loads((ROOT / manifest).read_text())
        if [p["version"] for p in listed["plugins"] if p["name"] == "contexthub"] != [plugin]:
            errors.append(f"{manifest}: version differs from plugin.json {plugin}")
    return errors


if __name__ == "__main__":
    if sys.argv[1:2] == ["--refresh"] and len(sys.argv) in (3, 4):
        refresh(Path(sys.argv[2]), (sys.argv[3:] or ["HEAD"])[0])
        sys.exit(0)
    found = check()
    print("\n".join(found) if found else "check_skills: ok")
    sys.exit(1 if found else 0)
