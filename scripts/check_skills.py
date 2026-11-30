#!/usr/bin/env python3
"""Lint the plugin text against the Brain MCP contract. Standard library only.

    python3 scripts/check_skills.py                      check, exit 1 on any finding
    python3 scripts/check_skills.py --refresh <brain>    rewrite the tool snapshot from a
                                                         contexthub-brain checkout

The snapshot (scripts/brain_mcp_tools.json) holds, generated from the Brain source:
  tools      every Brain MCP tool -> its parameters
  responses  the attachment-flow tools -> the field names their responses can carry
A skill may name only tools, parameters and response fields that are in the snapshot.
"""

from __future__ import annotations

import ast
import json
import re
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
        ("uploads/registration.py", "registration_response"),
        ("uploads/registration.py", "finalize_registration"),
    ],
    "ch_presign_attachment": [("mcp_server/tools/uploads.py", "ch_presign_attachment")],
    "ch_read_attachment": [
        ("mcp_server/tools/attachments.py", "ch_read_attachment"),
        ("mcp_server/tools/attachments.py", "read_attachment_doc"),
        ("mcp_server/tools/attachments.py", "_read_mcp_source_doc"),
    ],
    "ch_search_attachments": [("mcp_server/tools/attachments.py", "ch_search_attachments")],
}

RECIPE_FILE = "contexthub/skills/context/SKILL.md"
RECIPE_HEADING = "## Attach files to a mission"
RECIPE_REF = "`/contexthub:context`, Attach files to a mission"
# The one-line sequence. Every file that names an attach tool carries it verbatim.
SEQUENCE = (
    "`ch_presign_attachment` -> run the returned curl -> pass the `upload_id` in "
    "`attachments` of `ch_create_mission` or to `ch_attach_file`, never both -> "
    "check the response: no `error`, and `status: \"registered\"` on every "
    "`attachment_results` entry (`registered: true` from `ch_attach_file`) -> "
    "read every text or PDF file back with `ch_read_attachment`; an image has no text to read"
)
ATTACH_TOOLS = ("ch_presign_attachment", "ch_attach_file")
# Defined in Brain but not registered as a tool (decorator commented out in tools/missions.py).
# Five skill files still build on it; whether to re-enable it or rewrite them is an open decision.
UNREGISTERED = {"ch_create_mission_with_plan"}
READ_TOOLS = ("ch_read_attachment", "ch_search_attachments")

TOOL_RE = re.compile(r"\bch_[a-z0-9_]+")
CALL_RE = re.compile(r"\b(ch_[a-z0-9_]+)\(([^()]*)\)")
KWARG_RE = re.compile(r"(?:^|[,\s])([a-z_][a-z0-9_]*)=")
NAME = r"[a-z_][a-z0-9_]*"
# Field claims in prose: `key: value`, `{a, b}`, "`x` of `ch_tool`", "`ch_tool` (`x`)".
# A shape with quoted keys, `{"a", "b"}`, is an input entry and is not a response claim.
CLAIM_RE = re.compile(rf"`({NAME}): [^`]+`")
SHAPE_RE = re.compile(rf"`\{{((?:{NAME}, )+{NAME})\}}`")
FIELD_OF_RE = re.compile(rf"`({NAME})` (?:of|on|in|from) `(ch_{NAME})`")
TOOL_FIELD_RE = re.compile(rf"`(ch_{NAME})` \(`({NAME})`\)")
# Field claims in a code block: the `# -> ...` response comment under an example call.
COMMENT_RE = re.compile(r"^\s*#(.*)$", re.M)
COMMENT_KEY_RE = re.compile(rf"\b({NAME}):|[{{,] ?({NAME})(?=[,}}])")
SENTENCE_RE = re.compile(r"(?<=[.;:|]) ")
NEGATION_RE = re.compile(r"\b(not|never|no)\b", re.I)
MANIFESTS = (".claude-plugin/marketplace.json", "contexthub/.claude-plugin/marketplace.json")


def functions(path: Path) -> dict[str, ast.AST]:
    nodes = ast.walk(ast.parse(path.read_text()))
    return {n.name: n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def response_fields(node: ast.AST) -> set[str]:
    fields: set[str] = set()
    for sub in ast.walk(node):
        keys = sub.keys if isinstance(sub, ast.Dict) else []
        if isinstance(sub, ast.Subscript) and isinstance(sub.ctx, ast.Store):
            keys = [sub.slice]
        constants = [k for k in keys if isinstance(k, ast.Constant)]
        fields |= {k.value for k in constants if isinstance(k.value, str)}
    return fields


def refresh(brain: Path) -> None:
    tools: dict[str, list[str]] = {}
    for path in sorted((brain / BRAIN_TOOLS_DIR).glob("*.py")):
        for name, node in functions(path).items():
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
            found = functions(brain / BRAIN_CORE / rel)
            if name not in found:
                sys.exit(f"refresh: {rel} has no function {name}; fix RESPONSE_SOURCES")
            fields |= response_fields(found[name])
        responses[tool] = sorted(fields)
    snapshot = {"tools": tools, "responses": responses}
    SNAPSHOT.write_text(json.dumps(snapshot, indent=1, sort_keys=True) + "\n")
    print(f"{SNAPSHOT.relative_to(ROOT)}: {len(tools)} tools, {len(responses)} with responses")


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
    return claims


def check() -> list[str]:
    snapshot = json.loads(SNAPSHOT.read_text())
    tools: dict[str, list[str]] = snapshot["tools"]
    responses: dict[str, list[str]] = snapshot["responses"]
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
                if not known and name not in UNREGISTERED:
                    errors.append(f"{rel}:{number}: unknown Brain tool {name}")
        for sentence in SENTENCE_RE.split(flat(text)):
            if "attach" not in sentence.lower() or NEGATION_RE.search(sentence):
                continue
            for tool in ("ch_write_context", "ch_get_mission_resources"):
                if tool in sentence:
                    errors.append(f"{rel}: {tool} is not an attachment tool: {sentence[:80]}")
        for block in re.split(r"\n\s*\n", text):
            # A block is held to the response tools it names; one that names none but is
            # about attachments is held to all of them.
            named = set(TOOL_RE.findall(block)) & set(tools)
            holders = named & set(responses) or ("attachment" in block.lower() and set(responses))
            if not holders:
                continue
            for tool, key in field_claims(block):
                scope = [tool] if tool else sorted(named | holders)
                known = {f for t in scope for f in tools.get(t, []) + responses.get(t, [])}
                if (not tool or tool in responses) and key not in known:
                    where = tool or "/".join(sorted(holders))
                    errors.append(f"{rel}: {where} has no parameter or response field '{key}'")
        for name, args in CALL_RE.findall(flat(text)):
            for kwarg in KWARG_RE.findall(args):
                if name in tools and kwarg not in tools[name]:
                    errors.append(f"{rel}: {name} has no parameter '{kwarg}'")
        if any(t in text for t in ATTACH_TOOLS) and SEQUENCE not in flat(text):
            errors.append(f"{rel}: names an attach tool without the canonical sequence line")
        if rel != RECIPE_FILE and "ch_create_mission" in text and RECIPE_REF not in flat(text):
            errors.append(f"{rel}: creates missions without pointing at '{RECIPE_REF}'")

    holders = [rel for rel, text in texts.items() if RECIPE_HEADING in text.splitlines()]
    if holders != [RECIPE_FILE] or texts[RECIPE_FILE].splitlines().count(RECIPE_HEADING) != 1:
        errors.append(f"'{RECIPE_HEADING}' must exist exactly once, in {RECIPE_FILE}: {holders}")
    recipe = texts[RECIPE_FILE]
    for needle in (*ATTACH_TOOLS, *READ_TOOLS, "content_base64", "upload_id", "doc_id"):
        if needle not in recipe:
            errors.append(f"{RECIPE_FILE}: the recipe does not mention {needle}")
    for tool in READ_TOOLS:
        if tool not in texts["contexthub/agents/researcher.md"]:
            errors.append(f"contexthub/agents/researcher.md: does not name {tool}")

    plugin = json.loads((ROOT / "contexthub/.claude-plugin/plugin.json").read_text())["version"]
    for manifest in MANIFESTS:
        listed = json.loads((ROOT / manifest).read_text())
        if [p["version"] for p in listed["plugins"] if p["name"] == "contexthub"] != [plugin]:
            errors.append(f"{manifest}: version differs from plugin.json {plugin}")
    return errors


if __name__ == "__main__":
    if sys.argv[1:2] == ["--refresh"] and len(sys.argv) == 3:
        refresh(Path(sys.argv[2]))
        sys.exit(0)
    found = check()
    print("\n".join(found) if found else "check_skills: ok")
    sys.exit(1 if found else 0)
