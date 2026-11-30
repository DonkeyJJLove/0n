# R14: implemented functional-space API

All operations use the existing loopback HTTP server, token validation, same-origin checks and RoutingBroker. The client cannot replace the configured source root. Conflicts preserve HTTP 409; malformed arguments are rejected. No new scheduler or model provider is introduced.

Base path: `/api/functional-spaces/<operation>`. POST requires the existing Studio token. GET is restricted to read-only operations. The corresponding broker capabilities are `core.functional_spaces.<operation>` and expose their arguments/effects through the existing provider catalog.

| Operation | Arguments | Effect |
| --- | --- | --- |
| list | none | Read functionality and scope definitions |
| get | id | Read one definition |
| save | definition, expected_revision | Save definition with CAS |
| index-sources | paths | Observe explicitly selected files in the configured root |
| bootstrap-broker | none | Idempotently register real Broker/UI/source membership and capture |
| preview | scope_id, expected_revision? | Read bounded graph without saving |
| capture | scope_id, expected_revision?, expected_digest?, snapshot_role?, intent?, lifecycle? | Persist immutable manifest and source versions |
| snapshots | scope_id?, functionality_id? | Read saved snapshot index |
| snapshot | snapshot_id | Read exact immutable manifest |
| snapshot-source | snapshot_id, artifact_id | Read exact archived UTF-8 source |
| compare | before_id, after_id | Compare pinned snapshots |
| compendium | snapshot_id | Derive source-linked compendium |
| project | snapshot_id | Create read-only scene perspective without cloning identities |
| memberships | artifact_id | Read latest captured membership per scope |
| changes.plan | snapshot_id, changes, title? | Prepare existing SourceWorkspace plans |
| changes.list | snapshot_id? | Read bounded bundle index |
| changes.get | id | Read bundle and receipts |
| changes.execute | id, expected_revision | Execute pinned owner plans sequentially |
| changes.reconcile | id, expected_revision | Reconcile owner receipts and current pre/postimages |
| changes.restore | id, expected_revision | Restore recorded effects with postimage checks |

Definitions use `kind=FUNCTIONALITY` or `kind=SCOPE`. A scope requires `functionality_id`, nonempty `seeds` of canonical artifact IDs (or `{artifact_id,role}`) and an optional profile `{relation_kinds,direction,max_depth,max_nodes,exclude_ids}`. Direction is IN/OUT/BOTH. Save returns `{definition}`; snapshot operations return `{snapshot}`. Internal `kind` of registry records remains separate from the definition's public kind.

Snapshots contain member artifact/version/digest, independent frozen source pins, reasons, accepted relations, boundary edges, candidate/proposed edges, registry/source version vectors and coverage. A source body is stored once as a separate immutable registry artifact; the manifest references it. Rewriting an existing immutable snapshot or source version through the generic registry is rejected.

The source resolver matches explicit source root and whole-file path. It does not merge by basename or SHA and preserves an existing owner's metadata. Ambiguous identities are reported. Rootless historical descriptors remain unresolved until a source owner supplies their namespace.

Historical Help uses the existing `/api/self-model/subject`, `/api/self-model/project` and `/api/help/*` surfaces with:

```json
{"kind":"FUNCTIONAL_OBJECT","id":"canonical artifact or relation ID","snapshot_id":"operational-snapshot:...","snapshot_digest":"exact digest"}
```

The server resolves the object from the immutable snapshot rather than trusting a client-supplied artifact body or reading the latest file. Incorrect digest/revision conflicts are rejected. The result reports PINNED_FUNCTIONAL_SNAPSHOT, not current runtime execution.

Communication binds can select `{kind:"PROJECT",source:"FUNCTIONAL_SNAPSHOT",snapshot_id,expected_digest}`. A scope preview carries the immutable source digest and a separately qualified communication projection digest. It preserves all selected identities, exact version pins, graph endpoints and boundary references while explicitly omitting duplicated owner-specific payload/metadata. Full source bodies require separate RAG inclusion. The existing 95 KB scope and plan limits still apply; larger contexts fail explicitly.

Change bundles coordinate up to 16 replace_text source plans. They preserve SourceWorkspace's root binding, SHA, syntax validation, journals, receipts and restore semantics. They are not a global atomic transaction. An interrupted/uncertain result must be reconciled with the owner journal. Partial execution and partial restoration can resume without repeating confirmed effects. A foreign postimage blocks restoration.
