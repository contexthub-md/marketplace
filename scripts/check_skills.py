#!/usr/bin/env python3
"""Lint the plugin text against the Brain MCP contract. Standard library only.

    python3 scripts/check_skills.py                      check, exit 1 on any finding
    python3 scripts/check_skills.py --refresh <brain>    rewrite the tool snapshot from a
                                                         contexthub-brain checkout

The snapshot (scripts/brain_mcp_tools.json) maps every Brain MCP tool to its parameters.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = Path(__file__).with_name("brain_mcp_tools.json")
BRAIN_TOOLS_DIR = "backend/api/features/core/mcp_server/tools"

RECIPE_FILE = "contexthub/skills/context/SKILL.md"
RECIPE_HEADING = "## Attach files to a mission"
RECIPE_REF = "`/contexthub:context`, Attach files to a mission"
# The one-line sequence. Every file that names an attach tool carries it verbatim.
SEQUENCE = (
    "`ch_presign_attachment` -> run the returned curl -> pass the `upload_id` in "
    "`attachments` of `ch_create_mission` or to `ch_attach_file`, never both -> "
    "every `attachment_results` entry shows `readable: true`"
)
ATTACH_TOOLS = ("ch_presign_attachment", "ch_attach_file")
# Defined in Brain but not registered as a tool (decorator commented out in tools/missions.py).
# Five skill files still build on it; whether to re-enable it or rewrite them is an open decision.
UNREGISTERED = {"ch_create_mission_with_plan"}
READ_TOOLS = ("ch_read_attachment", "ch_search_attachments")

TOOL_RE = re.compile(r"\bch_[a-z0-9_]+")
CALL_RE = re.compile(r"\b(ch_[a-z0-9_]+)\(([^()]*)\)")
KWARG_RE = re.compile(r"(?:^|[,\s])([a-z_][a-z0-9_]*)=")


def refresh(brain: Path) -> None:
    tools: dict[str, list[str]] = {}
    for path in sorted((brain / BRAIN_TOOLS_DIR).glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decorated = any("tool" in ast.unparse(d).split("(")[0] for d in node.decorator_list)
            if decorated and node.name.startswith("ch_"):
                args = node.args
                tools[node.name] = [a.arg for a in args.posonlyargs + args.args + args.kwonlyargs]
    SNAPSHOT.write_text(json.dumps(tools, indent=1, sort_keys=True) + "\n")
    print(f"{SNAPSHOT.relative_to(ROOT)}: {len(tools)} tools")


def flat(text: str) -> str:
    return " ".join(text.split())


def frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        return {}
    block = text[4 : text.index("\n---\n", 4)]
    pairs = (line.split(":", 1) for line in block.splitlines() if ":" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def check() -> list[str]:
    tools: dict[str, list[str]] = json.loads(SNAPSHOT.read_text())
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
            if "ch_write_context" in line and "attach" in line.lower():
                errors.append(f"{rel}:{number}: ch_write_context is not how files are attached")
            if "ch_get_mission_resources" in line and "attach" in line.lower():
                errors.append(f"{rel}:{number}: ch_get_mission_resources does not list attachments")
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
    listed = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    if [p["version"] for p in listed["plugins"] if p["name"] == "contexthub"] != [plugin]:
        errors.append(f".claude-plugin/marketplace.json: version differs from plugin.json {plugin}")
    return errors


if __name__ == "__main__":
    if sys.argv[1:2] == ["--refresh"] and len(sys.argv) == 3:
        refresh(Path(sys.argv[2]))
        sys.exit(0)
    found = check()
    print("\n".join(found) if found else "check_skills: ok")
    sys.exit(1 if found else 0)
