# LION Polyhedral Studio — implementation contract v2 (R2.1)

Account names in historical Windows paths use the placeholder OPERATOR. Substitute the profile directory for the installation being examined.

This is a local, offline project editor. It does not run imported code or grant runtime admission. Keep existing R1 package and tests compatible. Python 3.11+, standard library, browser UI without CDN. Polish UI.

## Ownership

Root: server.py, store.py, run_studio.py, install_upgrade.py, docs, packaging, API/storage tests.
prototype_review: src/lion_studio/model.py and tests/test_studio_model.py.
geometry_review: src/lion_studio/web/index.html, app.js, style.css and optional renderer.js.
metaframe_review: src/lion_studio/seeds.py, data/federation_sources.json, docs/SOURCE_ANALYSIS.md (aggregate analysis), tests/test_studio_seeds.py if meaningful.
dependency_design: src/lion_studio/importers.py, tests/test_studio_importers.py; read-only source scanner + candidate materializer.

## JSON document (all IDs stable strings)

```
{
 schema: "lion.polyhedral.studio/v2", project_id: "uuid", name: "Projekt", revision: 0,
 frame: {id:"lion.frame.design",version:"2.0",description:"",assumptions:[], metadata:{}},
 artifacts: [{
   id:"a", name:"Artefakt", kind:"component", parent_id:null, revision:1,
   description:"", owner_ref:"", position:[0,0,0], size:1,
   axes:{evidence:"DECLARED",materialization:"DESIGN",currentness:"UNVERIFIED",plane:"SEM",detail:"L1",temporal:"PRESENT",domain:""},
   metadata:{}, sources:[{path:"",repo:"",ref:"",sha256:"",status:"SOURCE_SNAPSHOT",pointer:""}],
   parameters:{value:{type:"number",value:3,unit:"",description:"",origin:"DECLARED"}},
   tiles:[{id:"tile1",face:"output",role:"producer",label:"Wyjście",description:"",ports:[
     {id:"out",name:"Wartość",direction:"out",type:"number",unit:"",parameter:"value",capacity:0,schema_ref:""}
   ]}]
 }],
 relation_types:[{id:"dataflow",label:"Przepływ",description:""}],
 relations:[{
   id:"r",name:"Relacja",kind:"dataflow",
   source:{artifact_id:"a",tile_id:"tile1",port_id:"out"},
   target:{artifact_id:"b",tile_id:"tile2",port_id:"in"},
   source_revision:1,target_revision:1,contract_ref:"",description:"",group_id:null,
   polarity:"positive",modality:"declared",critical:false,
   axes:{evidence:"DECLARED",materialization:"DESIGN",currentness:"UNVERIFIED"},
   bindings:[{source_parameter:"value",target_parameter:"input",transform:"identity",factor:1,offset:0}],
   gate:{op:"all",args:[]},sources:[],metadata:{}
 }],
 groups:[{id:"g",name:"Grupa",description:"",artifact_ids:[],relation_ids:[]}],
 metadata:{}
}
```

Kinds are extensible strings, suggested: application, composition, repository, role, component, broker, factory, specification, candidate, instance, evidence, hypothesis, document, contract, code, model. Custom metadata preserved. `axes` are independent declarations, never automatic deployment claims. Sources preserve exact epochs and native IDs. A repository may have multiple role artifacts. `parent_id` is single acyclic geometric containment, NOT semantic ownership/refines. Other semantic edges may form cycles.

14 face keys in order: identity, contract, boundary, provenance, lifecycle, observability (6 squares), input, output, context, knowledge, cognition, composition, routing, evolution (8 hexagons). No inference that these equal native S/H semantics. Geometry mapping is a versioned view profile. A face can have zero/multiple tiles. Multiple ports per tile. Face selection edits role assignments, not native authority. Geometry from specs/geometry_profile.json (inspect file).

Parameter types: number, integer, boolean, string, object, array, any. Null value = UNKNOWN. bool is not a number. Nonfinite floats invalid. Unknown extension keys preserve. Unit mismatch invalid for dataflow unless explicit scale binding with `unit_conversion:{from,to}` matching port units (no silent conversion).

Semantic relation endpoints need only artifact_id; tile_id/port_id optional. dataflow needs existing output/inout to input/inout typed ports. `exposes` uses same-direction ports between direct parent/child. Cross-scope dataflow produces boundary warning; must use public delegation for faithful execution; simulator blocks cross-scope edges. Capacity 0 = unbounded. Revision mismatch is STALE warning, simulator blocks stale edge. validate must detect duplicate IDs, cycles, dangling refs, bad gates/types/directions/units/capacity, gate depth/size limits, group refs. No validation of truth implied.

Gates: `{op:"all"|"any",args:[gate,...]}`, `{op:"not",arg:gate}`, `{op:"eq"|"ne"|"lt"|"lte"|"gt"|"gte"|"in",left:{artifact_id:"a",parameter:"value"},right:{value:4,type:"number",unit:""}}`, `{op:"literal",value:true|false|null}`. Missing value/type/unit -> UNKNOWN, Kleene all/any/not. No eval. `all []` true. Max depth16/nodes256. Types and unit compatibility checked before compare. `gate_kind` optional semantic/compatibility/admission_reference; admission reference never authorizes effects.

## Python model API

`normalize_workspace(data)->dict` deepcopy/defaults; never silently repair invalid semantic input.
`validate_workspace(data)->list[dict]` issues `{severity:"error"|"warning",code,path,message}`. Robust against malformed input; max500 artifacts,2000 relations.
`migrate_workspace(data)->dict` accepts current or R1 mosaic fixture (inspect examples/mosaic_fixture.json), retains original provenance/acceptance as metadata, migrated state DESIGN.
`evaluate_gate(gate, values)->dict` where values nested `{artifact_id:{parameter:{type,value,unit}}}`, result `{state:"TRUE"|"FALSE"|"UNKNOWN",reason}`.
`simulate_workspace(data,request=None)->dict` returns `{status,values,trace,blocked,diagnostics,steps}`. Deterministic bounded synchronous propagation, max_steps1..100(default20), only dataflow/exposes and bindings, no source execution; no live claims. Competing writes -> explicit conflict, no last-writer silently; cycles cannot hang. Result is not auto-written to project.

## Seeds/import API

`seeds.new_project(template="federation")->dict` supports federation, studio, demo, temporal, blank; each new ID UUID. Federation source claims with pointers from parsed attachments, meaningful ai_platform internals, independent dimensions and unresolved gaps. Demo working small numeric pipeline / true-false-UNKNOWN gates. Temporal is a declared research/build/validation scenario, not measured runtime.
`importers.scan_sources(root: str, project: dict, limit=150)->dict` return `{project,report}` with candidate descriptors for files/Python symbols/imports and hashes. Bounded read-only, excludes .git/.venv/node_modules/cache; no symlink escape/no codeexecution; max10MB/file,max50MBtotal. Nodes under one source composition; inferred edges clearly STATIC_CANDIDATE, unresolved imports listed. Paths retained as refs; do not move source.
`importers.materialize(project,artifact_ids=None)->dict[str,str]` maps SAFE relative paths to textual candidate descriptor JSON, explanatory Markdown, optional nonexecuting Python skeleton. No paths/identifiers from user used unchecked. Root server packages ZIP. Sources untouched; preserve hypotheses/falsifiers in metadata.

## HTTP API (root)

GET `/api/state` -> `{project,projects:[{id,name,revision,updated_at}],token,events:[...],geometry,version:"3.1"}`. Project default from current selection in server. Use explicit project ID in save/load. GET `/api/project?id=...` returns `{project,events}`. GET `/api/events?project_id=...` -> `{events}`. GET `/api/export?project_id=...&format=json|assistant|materialize` -> download JSON or ZIP. GET `/api/health`.
All POST require `X-Lion-Token` from state. JSON body, max8MB. POST `/api/project` `{project,expected_revision,actor:"user",reason:"..."}` optimisticsave -> `{project,events,validation}`; conflict409. POST `/api/new` `{template:"federation"|"demo"|"blank",name?}` -> `{project,events,projects}`. POST `/api/validate` `{project}` -> `{issues,valid}`. POST `/api/simulate` `{project,max_steps:20}` returns model simulation. POST `/api/import` `{document:object}` -> migrated candidate `{project,issues}` NOT saved; UI saveas via `/api/import/save` `{document,name?}` -> createsnewproject. POST `/api/scan` `{project,root,limit:150}` -> `{project,report,issues}` NOT autosaved. POST `/api/restore` `{project_id,revision,expected_revision,reason}` -> compensating newrevision (undo) `{project,events}`. HTTP errors `{error,issues?}`. Backend transactional SQLite project/revision/events, append-only hashchain of design events; actor is declaredlabel. UI can local undo before save + server historyrestore.

All editing accessible via forms; advanced JSON editing for full graph and gate/metadata. Clear validation + unsaved marker + server conflict; never silently discard edits. Initial project federation. Topbar projectselect/New/Save/Validate/Simulate/Import/Export/Assistant package. Sidebar hierarchy, central canvas and scopebreadcrumb, inspector node/relation/face controls, bottom log/results. Relations visible with semantic direction, selecting edge opens it; form can create link without dragging. Search/filter axes at minimum search+kind/evidence. Show external refs and limitations honestly.

## User-directed topology and self-description extension

Template `studio` describes this application, its versioned frame, responsibilities and current file bytes. The application itself uses the same artifact model. Source bindings are generated by reading local files; they do not assert that the displayed source revision is running in a separate deployment.

Artifact `metadata.topology.level = {id, rank, frame_ref}` is an explicit abstraction level; greater rank means higher abstraction. Compare ranks only inside the same frame. This is independent of geometric containment and documentation L0–L6. Relation `metadata.topology` has `level_relation` peer/defines/realizes/refines, `distance:{metric,value,unit,method,source_ref}`, `strength:{value,unit,meaning,source_ref}`, and `dynamics:{mode,law,time_unit}`. Missing measurements are UNKNOWN. Dynamic laws are descriptions, not executable expressions. Canvas coordinates never silently become semantic distance.

File descriptions use `metadata.file_interface` with schema `lion.file-interface/v1`, source path and bytes SHA-256, content type, encoding/language, explicit exports/imports and contract refs. Python signatures come from AST; inferred source interfaces stay STATIC_CANDIDATE. A path/bytes-derived symbol reference is a locator, not proof of stable logical identity after a move. Exact details and declarative JSON Schema: `docs/FILE_INTERFACE_AND_TOPOLOGY.md`, `specs/file_interface.schema.json`.

Semantic UI edits increment artifact revision; moving display geometry does not. Existing relations keep their pinned revisions and become STALE until explicitly rebound. Every saved project revision is independently retained in the transactional store.

## R2.1 temporal extension

`metadata.timing` on artifacts and relations is optional and independent from
`metadata.topology`. `temporal.validate_timing` participates in workspace
validation. POST `/api/schedule` accepts `{project,duration_overrides?}` and returns
the pure `analyze_schedule` result. This extension was introduced in R2.1; the document
schema remains `lion.polyhedral.studio/v2`. Full field and result contract:
`TEMPORAL_CONTRACT.md`. Assistant exports include baseline `schedule.json`;
unsaved what-if overrides are never silently persisted or represented as the
baseline. Dataflow and timing analyses are separate operations.

## R3.1 catalog scope navigation

Runtime API version is `3.1`; existing project document schema remains v2.
`POST /api/architecture/navigate` reads an explicit catalog revision and returns
one immediate scope plus a cumulative `lion.navigation-draft/v1` design overlay.
Navigation does not write catalog revisions. Design and source Git containment
are separate coordinates. Context and aggregate records are view-only; entering
a boundary follows its catalog identity. Exact field, paging, aggregation and
merge contracts: `docs/NAVIGATION_R31_PL.md` and
`specs/navigation-draft.schema.json`.

Catalog import/update/navigate/merge-view accept at most 64 MiB JSON. Other
POST operations keep their 8 MiB limit. Drafts remain part of the saved project;
the referenced catalog revision is required to reopen unloaded scopes. Explicit
merge-view applies accumulated edits with optimistic catalog revision checking.
# Rozszerzenie R4

Dokument projektu pozostaje `lion.polyhedral.studio/v2`. R4 dodaje osobne, wersjonowane kontrakty opisu i algorytmu oraz generowany katalog CoreAPI. Broker routingu jest niezależnym komponentem i może działać jako osobny proces. Geometria kontraktu oznacza jawne przypisanie roli ściany/kafla/portu do funkcji, typu, kontraktu, relacji i bramki. Widok kamery sam nie tworzy takiego przypisania.

Symulacje modelu, czasu, generacji i algorytmu przechodzą przez broker. Wynik providera, poprawne dostarczenie przez broker, materialny efekt i readback są rozliczane oddzielnie. Wygenerowane polecenie wymaga przypięcia aktualnego katalogu i rewizji. Provider plikowy wykonuje tylko dokładny plan w swoim worktree. LPCL jest kompilowany źródłowym, przypiętym kompilatorem; wykonanie misji federacyjnej pozostaje osobnym bindingiem. Szczegóły: `docs/STUDIO_R4_PL.md` i `docs/CORE_API_AND_ROUTING_R4_PL.md`.

## R8: source, documentation, structure and object actions

This section describes the R8 implementation and extends the historical contracts above. The project document remains `lion.polyhedral.studio/v2`. The default editable installation is `C:\Users\OPERATOR\PycharmProjects\0!n`; the actual source root is configured by the routing broker, never supplied as an arbitrary browser request. Existing model features and historical revisions remain available.

All durable workspace aggregates use the same `workspace/studio.sqlite3`: projects, catalogs, artifact identities, knowledge, documentation links, source plans/preimages/receipts, routing, service events and manual SaaS turns. Their owners and schemas remain distinct. Source and documentation files remain in Git's working tree. A source write does not silently rebase a pinned model or documentation link; the UI reports the change and the next observation must be explicit. Rollback of an installation restores managed code and does not restore the database automatically.

The Studio session/Origin/Host protections continue to apply. POST uses the existing `X-Lion-Token` client. Source, documentation, services and object operations route through registered providers; their successful responses include `routing_receipt`. A routing receipt is not itself proof of the provider's functional correctness, an external model invocation or a completed mission.

### Source API and reversible effects

`SourceWorkspace(workspace, source_root).dispatch(operation, arguments)` owns a fixed source-root scope independently of `StudioBroker`, whose writable worktrees remain candidate-generation scope. Source reads never import inspected Python modules or execute their source.

| HTTP | Inputs | Result |
|---|---|---|
| GET `/api/source/info`, `/roots` | None | Configured source scope and limits |
| GET `/api/source/list` | `path`, `q`, `offset`, `limit` | Current-directory listing, read-only reasons and bounded file/tree pins |
| GET `/api/source/read` | `path`, optional `max_bytes` | UTF-8 text, SHA-256, declarations/sections/imports/calls or a directory manifest |
| GET `/api/source/analyze` | `path` | Read and bounded static impact candidates; Studio may add a source projection |
| POST `/api/source/analyze` | `{path, symbol?: {qualified_name,line}}` | Same analysis with an explicitly selected symbol and prioritized projection scope |
| POST `/api/source/plan` | `{kind,path,expected_sha256,symbol?,content?,dependencies?}` | Immutable plan ID/digest, preview, source preimages and impact |
| POST `/api/source/execute` | `{plan_id,plan_digest}` | Exact planned effect, durable receipt and verified readback |
| POST `/api/source/restore` | `{receipt_id,receipt_digest}` | Compensating restoration after current-state checks |
| GET `/api/source/plans`, `/receipts` | `offset`, `limit` | Scoped history; receipts also expose recovery states |

Source plan `kind` is exactly one of `replace_text`, `delete_file`, `delete_tree`, `delete_symbol`. `replace_text` supplies the complete replacement UTF-8 text of an existing file. `delete_symbol` supplies the qualified name and line from the actual read; it supports Python declarations and ATX Markdown sections. The original file SHA is required except that `delete_tree` uses the returned tree digest. The source root itself cannot be deleted. Protected paths, secrets, binary/non-UTF-8 content, linked paths and operations outside the configured source root are rejected or shown read-only.

Optional `dependencies` is a list of up to 16 distinct `{path,sha256}` file pins, disjoint from effect targets. The broker checks the target and dependency snapshots before effects and verifies dependencies again after the effect. File plans are bounded to 128 files, 4 MiB combined contents/dependencies and 1 MiB per file; traversal also has an entry budget. `preview.diff` is a **bounded preview**, at most 262,144 characters; `preview.diff_truncated=true` means it is incomplete. No endpoint promises an unlimited full diff or automatic caller rewrite.

An applied receipt records the material source result. Repeated execute/restore requests can return the original idempotent receipt with `current_matches_recorded_postimage`; that field distinguishes a historical receipt from current byte equality. Recovery may report `COMPENSATED` or `NEEDS_REVIEW`. The implementation supports cooperative editor saves using atomic replacement and retains detected foreign versions in conflict quarantine. It does not claim universal atomic compare-and-swap against an unrelated in-place writer holding an already-open file descriptor. Stop simultaneous automatic writes to affected files during execution. Windows/NTFS behavior requires operator acceptance.

`source_model.project_source_reading()` projects actual source reads into v2 artifacts: declarations, typed input/output ports, signature contract, body/docstring and call sites. Unresolved imports/calls are static candidates. Synthetic fragments carry `source_workspace.fragment=true` and `deletable=false`. Source-derived relation gates are `FALSE`; the projection is not an executable runtime call graph. Identity uses source-root namespace, path, qualified name and occurrence; line/SHA are version locators rather than identity by themselves.

### Documentation API

`docs/model` is the tracked documentation entry point. `DocumentationModel.status()` is the actual consumer of `docs/model/architecture.index.json`. Reading the index does not import links or execute its contents. `KnowledgeStore` remains the owner of descriptions and model algorithms; documentation links reference existing exact knowledge revisions instead of creating a parallel description store.

| HTTP | Inputs | Result |
|---|---|---|
| GET `/api/documentation/status` | None | Index read, canonical directory, supported profiles and limitations |
| GET `/api/documentation/list` | `query`, `offset`, `limit` | Searchable heads of versioned source/document links |
| POST `/api/documentation/link` | `{id?,source_path,doc_path,symbol?,artifact_id?,contract_refs?,knowledge_ref?,expected_revision}` | New immutable link revision in SQLite |
| GET or POST `/api/documentation/audit` | `id?`, `offset?`, `limit?` | Current byte/signature comparison against recorded pins |
| GET `/api/documentation/history` | `id`, `offset`, `limit` | Preserved link revisions |
| POST `/api/documentation/materialize-plan` | `{doc_path,expected_doc_hash?,expected_source_hash?}` | Finite JSON→Python proposal; no file effect |
| POST `/api/documentation/reconcile-plan` | `{link_id,expected_revision?}` | Python AST→proposed signature observation and lineage; no file effect |

The document path must be under `docs/model`. Links pin exact source/document bytes, optionally a Python signature, artifact/contract references, an existing `{id,revision}` knowledge record and a local HEAD observation. HEAD is a checkout observation, not proof that current bytes are committed. `audit` reports source/doc drift, missing symbols and newer knowledge heads without deleting previous evidence. Contract references are explicit declarations, not independently validated runtime bindings. Byte/signature agreement is not behavioral equivalence.

Materialization accepts `lion.function-spec/v1` with explicit typed numeric inputs/output and only `identity`, `add`, `scale`, `affine`. It replaces an existing synchronous top-level Python function without decorators; identifiers, finite numeric parameters and field combinations are validated. It does not compile arbitrary prose or execute generated code. Python type annotations are not runtime input validation. Reconciliation updates only `observed_signature` and `lineage`, preserving the declared operation/parameters. Changed documentation since its link pin blocks reconciliation until explicitly rebound.

Both directions return `PREVIEW`, `source_plan_args`, before/after hashes and dependency pins. They do not write files. The shared explorer passes those exact arguments to `/api/source/plan`; execution remains a separate operation. Doc→code pins the spec as a dependency, while code→doc pins the observed source. Documentation inputs are bounded to 256 KiB, source reads to 1 MiB, stored link heads to 5,000 and list/history pages to 200.

### Structural geometry API

POST `/api/geometry/analyze` accepts `{project,options}` and returns `lion.structural-layout/v1`, `profile`, `metrics`, `proposed_positions`, `pins`, `legend`, `coverage` and a copied `project`. `options` supports profile `dependency_layers/v1`, `apply`, `selected_ids`, `focus_id`, `relation_kinds`, spacing values and `respect_pins`. Analysis is bounded to 450 artifacts and 2,000 relations in the supplied slice.

X encodes longest directed source→target paths after SCC condensation; Y separates families/SCC members and Z separates weak components. Measurements distinguish graph layers, containment levels, hops, view units and degrees. Declared abstraction is separately `metadata.topology.level={id,rank,frame_ref}`; strength requires a numeric value, unit, meaning and source reference. Missing or unreachable values are `UNKNOWN`/null. Proposed ideal distance is a declared layout heuristic, not physical or semantic truth. No collision, physics or runtime-authority guarantee is made.

Default `apply=false` only measures. Explicit `apply=true` modifies a copy's positions, respecting protected positions and navigation context. The UI rejects a result if its input project changed, and applies an undoable local view edit that requires normal project saving. It does not write source files or invent semantic relationships from coordinate changes.

### Project/catalog lifecycle

GET `/api/projects?include_archived=true` returns projects with lifecycle flags plus `default_project_id`. POST `/api/projects/archive` and `/restore-archive` accept `{project_id,expected_revision}`. POST `/api/architecture/archive` and `/restore-archive` accept `{catalog_id,expected_revision}`; GET catalog listing supports `include_archived=true` and `archived_only=true`.

Archive/restore append revisions, preserve history and have `source_effect=NONE`. Normal lists hide archived models. Normal save and historical-content restoration reject archived objects until explicit lifecycle restoration. The current default project cannot be archived before another active default is selected using `/api/registry/default-project`. Registry record withdrawal is separately `TOMBSTONE`; sketch deletion and material source deletion are also separate scopes.

### Services, object LPCL and SaaS handoff

GET `/api/services/status` and POST `/api/services/check` observe health. POST `/api/services/start` or `/ensure` accepts only `{service_ids:[...]}`. One to eight selected services including dependencies are bounded to one attempt each; script/arguments are read from operator-owned `workspace/services.json`, not from the HTTP request. `configs/services.example.json` is the actual example. Health endpoints are literal loopback HTTP; starts use existing Python scripts beneath configured source root, the current interpreter and an argument list without a shell. Missing start configuration remains explicit. There is no indefinite restart loop, remote host power control or reconstruction of missing external Mission Control/gateway components.

POST `/api/core/object/actions` accepts `{project,artifact_id}` or `{project,relation_id}` and returns actual command capabilities, callability, connection/effects and `registry_digest`. POST `/api/core/object/plan` adds `{command_id,registry_digest,arguments?,relation_context_id?}` and returns a pinned `lion.studio-object-action-plan/v1`: canonical LPCL source/compilation, exact `execution_request`, request/plan digests and `runtime_effect=NONE`. Local model validation, model/time simulation and artifact-process compilation can be offered offline; external commands require their own provider. LPCL is an observation intent, not automatic provider execution. Execution is explicitly POST `/api/core/dispatch` with the exact request. The object menu rejects a changed project before and after asynchronous planning. The LPCL panel compares its source and the current command-registry digest before dispatch; it does not claim every unrelated view change invalidates that registry.

A context-menu item with `kind=port` opens the LPCL argument editor through `LionControlDeck.openObjectActions({project,artifact_id|relation_id,command_id,registry_digest})`. It does not automatically request a plan with empty arguments. The editor preserves the captured project/digest, offers the action's `incoming_relation_ids` and forwards explicit JSON arguments plus the selected `relation_context_id` when the user prepares a plan. Editing arguments, command or relation invalidates an old executable plan. The UI also blocks archiving the current dirty project before an archive request; this leaves its unsaved draft intact.

Manual SaaS endpoints are GET `/api/runtime/saas/turns` (up to 50 summaries, `total`, `has_more`), GET `/api/runtime/saas/turn?turn_id=...`, POST `/api/runtime/saas/prepare` with `{message,context?,session_ref?}`, and POST `/api/runtime/saas/complete` with `{turn_id,request_digest,response}`. Preparation stores `WAITING_FOR_OPERATOR_REPLY`; completion stores `OPERATOR_RESPONSE_RECORDED`, context/request/response hashes and operator-pasted provenance. These are database effects in the common SQLite. They do not invoke ChatGPT, assert an observed external session, execute pasted responses or replace a separately configured live model/gateway transport.

Operator guide: `docs/UPGRADE_R8_PL.md`. Core/ownership explanation: `docs/ARCHITECTURE_CORE_R8_PL.md`. Documentation entry point: `docs/model/README.md`.


## R9: finite communication plans

The independent RoutingBroker owns the CommunicationHub, which persists exact plans, immutable prompt profiles and per-leg attempt records in the same workspace database. The canonical conversation owner remains upstream. A source artifact/port is a declared address, never proof of ownership or an execution grant.

The request format is `lion.studio-communication-plan/v1`; results are `lion.studio-communication-run/v1`. One to four legs select MODEL, DRONE, LPCL, INTERNAL or WORKER. LOCAL and SAAS are provider routes, logical drones are versioned cognitive profiles, and the optional `lion.studio-worker-compute/v1` adapter performs no-effect deterministic computations. The HMK-9D payload is a separately qualified local semantic projection.

Planning sends nothing. Initial execution admits each leg durably, and observation never resubmits it. An explicit continuation may attempt transport only for an exact canonical request whose preceding attempt was proven not admitted. Unknown sends are reconciled. Browser UI observations do not attest authentication or conversation binding. LPCL output is an unvalidated proposal; transferring it to the existing panel neither registers nor activates a mission.

See `docs/R9_BROKER_ARCHITECTURE_PL.md`, `docs/R9_OPERATOR_PL.md`, and `reports/STUDIO_R9_ACCEPTANCE.json` for the implemented boundaries and measured acceptance scope.
