---
name: context
description: Read, write, list, or delete documents in ContextHub for any content type -- mission docs, project docs, SOPs, artifacts, context, sessions. Also the one recipe for attaching files (md, json, text, images, PDFs) to a mission so its research agents can read them. Use when you need to attach/upload a doc or file to a mission, save a note or plan in ContextHub, list or read stored context documents, or remove one. Also use when the user says "attach this to the mission", "upload these files to the mission", "save this doc", "add to project docs", "write to context", or "what docs are on this mission".
---

# Context Document Management

ContextHub stores documents (mission docs, project docs, SOPs, artifacts, etc.) in a server-side content store with automatic metadata + Bedrock KB indexing. Manage them with the generic `ch_*_context` MCP tools.

## Core rule

Two stores, two jobs. Pick by who must read the file:

- **A file the mission's research agents must read** (md, json, text, image, PDF) is an
  ATTACHMENT. Follow "Attach files to a mission" below. Nothing else reaches the agents.
- **A note or document you keep in ContextHub** (a plan, notes, a project doc) goes through
  `ch_write_context`. It lands in the mission or project docs folder and the KB, and is NOT in
  the list of files the research agents are given.

Never write to S3 directly and never fall back to `ch_create_memo`: raw S3 bypasses the metadata
sidecar, frontmatter and KB indexing, and a memo is not a document.

## Attach files to a mission

The sequence, in one line:
`ch_presign_attachment` -> run the returned curl -> pass the `upload_id` in `attachments` of
`ch_create_mission` or to `ch_attach_file`, never both -> check the response: no `error`, and
`status: "registered"` on every `attachment_results` entry (`registered: true` from
`ch_attach_file`) -> read every text or PDF file back with `ch_read_attachment`; an image has
no text to read

1. **Small text file (md, json, text; at or under 64 KB decoded), new mission.** Base64-encode
   it and pass it inline:
   `ch_create_mission(..., attachments=[{"filename", "mime_type", "content_base64"}])`.
2. **Larger file (up to 10 MB), or any image or PDF, new mission.** Call
   `ch_presign_attachment(filename, mime_type, size_bytes, project_id=<project>)`. With no
   mission yet the upload is project scope, so `project_id` is required. Run the returned
   `curl` yourself, replacing its `file=@/path/to/your/local/file` placeholder with the local
   path. Then pass `{"filename", "mime_type", "upload_id"}` in `attachments` of
   `ch_create_mission`. The presign alone attaches nothing.
3. **Existing mission.** `ch_attach_file(filename, mime_type, mission_id=<mission>,
   content_base64=...)` for a small file, or `ch_presign_attachment(..., mission_id=<mission>)`,
   the curl, then `ch_attach_file(filename, mime_type, mission_id=<mission>, upload_id=...)`.
   A mission still in draft also takes the same entries through
   `ch_update_mission(mission_id=<mission>, attachments=[...])`.
4. **One finalize per upload.** An `upload_id` goes into `attachments` of one create or update
   call OR into `ch_attach_file`, never two of them, and only once.
5. **Check the response before anything else.** The fields to read:
   - `ch_create_mission` and `ch_update_mission` return `attachment_results`, one
     `{attachment_id, filename, status, version_id, error}` per file. Every entry must show
     `status: "registered"`.
   - `error: "ATTACHMENT_REGISTRATION_FAILED"` at the top of the response: the mission exists
     (its `mission_id` is in the response) and nothing was started. The `message` names the
     first failed file and each failed entry carries its own `error`. STOP, report the file
     and the error to the user, then re-attach it to that same mission (step 3). Do not create
     a second mission.
   - `error: "PIPELINE_START_FAILED"` with `dispatch_error_code: "attachments_unavailable"`:
     the files are registered but Brain could not read them back, so it started nothing.
     Report it and start the mission again later; do not upload the files again.
   - `ch_attach_file` returns `registered: true`. An `error` in that response (for example
     `error: "UNREADABLE_ATTACHMENT"`, a text or PDF file with no readable text) means the
     file is not attached: STOP and report it with its `message`.
   A mission that runs without its attachments researches the wrong thing, so never go on
   past a failed entry.
   What this check gates depends on `pipeline_mode`. With `"open"` nothing runs until you
   start it, so steps 5 and 6 come before any research. With `"plan"` or `"process"` the
   pipeline starts inside `ch_create_mission`: Brain itself refuses to start it on a failed
   registration or an unreadable file (the two errors above), and step 6 then confirms the
   files while the run is already going. It does not hold the run back.
6. **Confirm every text or PDF file by reading it.** No attach response returns the doc_id
   the reader needs, so the proof is a search and a read, one file at a time:
   `ch_search_attachments(query=...)` -> take the `doc_id` of a hit (a hit is one section;
   its `title` is a heading, not the file name) ->
   `ch_read_attachment(doc_id=..., level="l0")` -> the returned `title` is the file name
   - Search with a phrase from the file. `ch_search_attachments` returns `hits`, one
     `{doc_id, slug, title, order, text, score}` per matching section, so several hits can
     share one `doc_id` and none of them carries the file name.
   - Read each distinct `doc_id` with `ch_read_attachment` at `level="l0"`. It returns the
     document: the file name as `title`, plus its `sections` (`level` goes from `"l0"`
     outline to `"l3"` full text). A file is confirmed when a read returns its name.
   - If no read returns the file name, wait a moment and search once more with another
     phrase. If there is still none, tell the user by file name that the file is registered
     but not confirmed readable, and never state that the research has read it.
7. **Images are not read this way.** An image is stored as bytes with a caption; it has no
   text document and no reader tool opens it. That is by design, not a failed attachment.
8. **The reader tools work per project.** Both need a project (the session project, or
   `project=<project>`). The search covers every attachment in the project, not one mission,
   so a hit can belong to another mission's file: only the `title` a read returns says which
   file a doc_id is. The doc_id is the only key: the `attachment/...` path is a label, never
   an input to any tool.
9. **`ch_write_context` is not part of this.** It writes notes into the mission folder; the
   research agents are not given those as files to read.

```
ch_presign_attachment(filename="catalogue.md", mime_type="text/markdown",
                      size_bytes=181204, project_id="<project-uuid>")
# -> {upload_id, curl, ...}; run the curl with file=@./catalogue.md
ch_create_mission(title="...", description="...", project_id="<project-uuid>",
                  pipeline_mode="plan",
                  attachments=[{"filename": "catalogue.md", "mime_type": "text/markdown",
                                "upload_id": "<upload_id>"}])
# -> attachment_results: [{filename: "catalogue.md", status: "registered", error: null}]
ch_search_attachments(query="<a phrase from catalogue.md>")
# -> {hits: [{doc_id: "<doc_id>", title: "<a section heading>", text: "..."}]}
ch_read_attachment(doc_id="<doc_id>", level="l0")
# -> {title: "catalogue.md", sections: [...]}; the file name came back, so it is confirmed
```

## The tools

| Tool | Use for |
|------|---------|
| `ch_list_context_types` | Discover valid `content_type` values (mission, project, sop, artifact, context, session, ...) -- includes dynamic provider types. Call when unsure. |
| `ch_write_context(content_type, path, content, ...)` | Create/overwrite a document. Runs metadata sidecar + frontmatter + KB index. |
| `ch_read_context(content_type, path, detail=)` | Read a document. `detail="summary"` strips the body (token-saving). |
| `ch_list_context(content_type, path=, recursive=)` | List documents of a type, optionally under a path prefix. |
| `ch_delete_context(content_type, path, recursive=, confirm=)` | Delete a document. Recursive deletes REQUIRE `confirm=True`. |

## Path convention

Paths are namespaced by the entity ID under the content type:

- Mission note: `content_type="mission"`, `path="{mission_id}/docs/your-file.md"`
- Project doc: `content_type="project"`, `path="{project_id}/docs/your-file.md"`
- SOP / artifact / context: `content_type="sop"` (etc.), `path="..."`

Pass `mission_id` / `project_id` as params too -- they enrich the sidecar metadata. Markdown files get Obsidian frontmatter injected automatically.

## Workflow

1. **Unsure of the type?** Call `ch_list_context_types`.
2. **Write:** read the source content (e.g. with `Read`), then `ch_write_context(content_type, path, content, mission_id=..., project_id=...)`.
3. **Verify:** `ch_list_context` or `ch_read_context` to confirm it landed.

## Examples

```
# Save a plan as a note in a mission's docs folder
ch_write_context(content_type="mission",
                 path="<mission-uuid>/docs/10x-memory-plan.md",
                 content="<file contents>",
                 mission_id="<mission-uuid>", project_id="<project-uuid>")

# List a mission's docs
ch_list_context(content_type="mission", path="<mission-uuid>/docs/", recursive=True)

# Read one (summary = metadata only, no body)
ch_read_context(content_type="mission", path="<mission-uuid>/docs/plan.md", detail="summary")
```

## Performance: fast vs verified write

`ch_write_context` defaults to `wait_for_index=True, verify_access=True` -- it blocks until KB indexing is verified (can take ~30s, and may report `indexed: false` if indexing lags). For bulk writes or when you don't need immediate KB searchability, pass **both** `wait_for_index=False` AND `verify_access=False` for the fast async path.

## Common mistakes

- **Saving a file with `ch_write_context` when research agents must read it** -- that is a note,
  not an input. Use the recipe above, then read the file back with `ch_read_attachment`.
- **Falling back to `ch_create_memo`** because you didn't find a doc-write tool -- use `ch_write_context`. Memos are findings/alerts, not documents.
- **Writing raw to S3** -- bypasses metadata + KB indexing; the doc won't be searchable or properly tagged.
- **Forgetting `confirm=True`** on a recursive delete -- the tool refuses without it.
- **Treating `detail="summary"` as a bandwidth saver** -- it fetches the full doc then strips the body client-side; it only reduces tokens shown to the model, not transfer.
- **Guessing `content_type`** -- call `ch_list_context_types` if unsure.
