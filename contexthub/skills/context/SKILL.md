---
name: context
description: Read, write, list, or delete documents in ContextHub for any content type -- mission docs, project docs, SOPs, artifacts, context, sessions. Also the one recipe for attaching files (md, json, text, images, PDFs) to a mission so its research agents can read them. Use when you need to attach/upload a doc or file to a mission, save a note or plan in ContextHub, list or read stored context documents, or remove one. Also use when the user says "attach this to the mission", "upload these files to the mission", "save this doc", "add to project docs", "write to context", or "what docs are on this mission".
---

# Context Document Management

ContextHub stores documents (mission docs, project docs, SOPs, artifacts, etc.) in a server-side content store with automatic metadata + Bedrock KB indexing. Manage them with the generic `ch_*_context` MCP tools.

## Core rule

Two stores, two jobs. Pick by who must read the file:

- **A file the mission's research agents must read** (md, json, text, code, image, PDF) is an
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
`ch_attach_file`) -> confirm every text or PDF file with
`ch_read_attachment(doc_id=<doc_id from that result>, level="l0")`: the returned `title` is
the file name; an image has a null `doc_id` and no text to read

1. **Small text file (md, json, text; at or under 64 KB decoded), new mission.** Base64-encode
   it and pass it inline:
   `ch_create_mission(..., pipeline_mode=<mode>, attachments=[{"filename", "mime_type",
   "content_base64"}])`.
2. **Larger file (up to 10 MB), or any image or PDF, new mission.** Call
   `ch_presign_attachment(filename, mime_type, size_bytes, project_id=<project>)`. With no
   mission yet the upload is project scope, so `project_id` is required. Run the returned
   `curl` yourself, replacing its `file=@/path/to/your/local/file` placeholder with the local
   path. Then pass `{"filename", "mime_type", "upload_id"}` in `attachments` of
   `ch_create_mission`. The presign alone attaches nothing.
3. **Existing mission, in any status.** `ch_attach_file(filename, mime_type, mission_id=<mission>,
   content_base64=...)` for a small file, or `ch_presign_attachment(..., mission_id=<mission>)`,
   the curl, then `ch_attach_file(filename, mime_type, mission_id=<mission>, upload_id=...)`.
   A mission still in draft also takes the same entries through
   `ch_update_mission(mission_id=<mission>, attachments=[...])`.
   The agents are handed the mission's files when a run is dispatched, so a file attached
   while the mission is running is handed to them only on the next dispatch.
4. **One finalize per upload.** An `upload_id` goes into `attachments` of one create or update
   call OR into `ch_attach_file`, never two of them. The one exception is a `retryable: true`
   failure, which the failure rule in step 5 sends again.
5. **Check the response before anything else.** The fields to read:
   - `ch_create_mission` and `ch_update_mission` return `attachment_results`, one
     `{attachment_id, doc_id, filename, status, version_id, error, error_code, retryable,
     unreadable}` per file. Every entry must show `status: "registered"`. Keep each `doc_id`:
     step 7 reads the file by it.
   - `error: "ATTACHMENT_REGISTRATION_FAILED"` at the top of the response: the mission exists
     (its `mission_id` is in the response) and nothing was started. The `message` names the
     first failed file and each failed entry carries its own `error`. Handle each failed entry
     as the failure rule below says, re-attaching to that same mission (step 3). Do not create
     a second mission.
   - `error: "PIPELINE_START_FAILED"` with `dispatch_error_code: "attachments_unavailable"`:
     the files are registered but Brain could not check that they are readable, so it started
     nothing. STOP and report the `mission_id` and the error to the user. Do not upload the
     files again and do not create a second mission.
   - `ch_attach_file` returns `registered: true` and the `doc_id`. An `error` in that
     response (for example `error: "UNREADABLE_ATTACHMENT"`, a text or PDF file with no
     readable text) means the file is not attached; handle it as the failure rule below says.
- Failure rule, for `ch_attach_file` and for every failed `attachment_results` entry: a failure
     with `retryable: true` (storage or the reader did not answer) is sent again, the same file, at
     most twice, by the route it failed on: `ch_attach_file` again for a `ch_attach_file` failure;
     `attachments` of `ch_update_mission` with the returned `mission_id` for a failed
     `attachment_results` entry, never `ch_attach_file`, which does not link that upload to the
     mission; any other `error` is a verdict on the file: stop and report it by file name and
     `error_code`, and never create a second mission. A non-null `unreadable` on a registered file
     is the reason the reader tools cannot open it; sending it again does not change that, so
     report the file by name with that reason.
   A mission that runs without its attachments researches the wrong thing, so never go on
   past a failed entry.
6. **Know how the mission starts.** `pipeline_mode="plan"` or `"process"` starts the mission
   inside `ch_create_mission`. That is the only start an MCP tool performs: a mission that
   exists and has not started is started by the user from its dashboard page.
   - With `"plan"` or `"process"` Brain registers the files and then starts the run. It
     refuses the start when a registration failed or when its own readable check could not
     complete (the two errors above). A file that can never be read does not stop the start
     and is not named in the create response, so step 7 is what finds it, while the run is
     already going. Step 7 does not hold the run back.
   - With `"open"` the mission is only registered, so steps 5 and 7 come before any research.
     Then give the user the `dashboard_url` of `ch_create_mission`: they start the mission
     on that page.
   - Always pass `pipeline_mode`. Without it the mode depends on the project:
     a `ch_create_mission` call that leaves `pipeline_mode` out defaults to `"plan"` when a
     project is set, passed or from the session, and to `"open"` only with no project.
   - A mission created with files passes them in `attachments` of that same
     `ch_create_mission` call, or is created with `pipeline_mode="open"`, gets its files
     (step 3) and is then started by the user; any other order starts the research without
     the files.
   - After a failed registration (re-attached with step 3) or a failed start, report the
     `mission_id`: the user starts that mission from its dashboard page. Never create a
     second mission to get a run.
7. **Confirm every text or PDF file by its own doc_id.** One read per file, with the `doc_id`
   its result returned: `ch_read_attachment(doc_id=<doc_id from that result>, level="l0")`.
   - The read returns the document: the file name as `title`, plus its `sections` (`level`
     goes from `"l0"` outline to `"l3"` full text). A file is confirmed when the read of its
     own `doc_id` returns its name.
   - On `error: "NOT_FOUND"`, or a non-null `unreadable`, do not read again: tell the user by
     file name that the file is registered but not confirmed readable, with the reason, and
     never state that the research has read it.
   - Never confirm by search: the search covers the whole project, so it can return an older
     file with the same name.
8. **Images are not read this way.** An image is stored as bytes with a caption; it has no
   text document, its `doc_id` is null and no reader tool opens it. That is by design, not a
   failed attachment.
9. **Finding a file later.**
   `ch_search_attachments(query=...)` finds a file later, across every attachment of the
   project; it does not confirm a file you just attached -> take the `doc_id` of a hit (a hit
   is one section; its `title` is a heading, not the file name) ->
   `ch_read_attachment(doc_id=..., level="l0")` -> the returned `title` is the file name
   - `ch_search_attachments` returns `hits`, one `{doc_id, slug, title, order, text, score}`
     per matching section, so several hits can share one `doc_id` and a hit can belong to
     another mission's file. Hit `text` is an excerpt: read the section in full with
     `ch_read_attachment(doc_id=..., level="l2", section=<slug>)`.
   - Both reader tools need a project (the session project, or `project=<project>`). The
     doc_id is the only key: the `attachment/...` path is a label, never an input to any
     tool.
10. **`ch_write_context` is not part of this.** It writes notes into the mission folder; the
    research agents are not given those as files to read.

```
ch_presign_attachment(filename="catalogue.md", mime_type="text/markdown",
                      size_bytes=181204, project_id="<project-uuid>")
# -> {upload_id, curl, ...}; run the curl with file=@./catalogue.md
ch_create_mission(title="...", description="...", project_id="<project-uuid>",
                  pipeline_mode="plan",
                  attachments=[{"filename": "catalogue.md", "mime_type": "text/markdown",
                                "upload_id": "<upload_id>"}])
# -> attachment_results: [{filename: "catalogue.md", status: "registered", error: null,
#                          doc_id: "<doc_id>"}]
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
  not an input. Use the recipe above, then read the file by the `doc_id` its result returned.
- **Falling back to `ch_create_memo`** because you didn't find a doc-write tool -- use `ch_write_context`. Memos are findings/alerts, not documents.
- **Writing raw to S3** -- bypasses metadata + KB indexing; the doc won't be searchable or properly tagged.
- **Forgetting `confirm=True`** on a recursive delete -- the tool refuses without it.
- **Treating `detail="summary"` as a bandwidth saver** -- it fetches the full doc then strips the body client-side; it only reduces tokens shown to the model, not transfer.
- **Guessing `content_type`** -- call `ch_list_context_types` if unsure.
