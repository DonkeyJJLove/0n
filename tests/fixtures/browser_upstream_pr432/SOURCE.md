# Exact upstream source fixtures

These files are unmodified source snapshots read from the pinned operator installation at desktop/release-pr432-9fb08233-r1/browser_broker/src on MOON. The release source pin manifest already identifies the same files. Tests verify their SHA256 before loading the class or main entrypoint.

| File | Bytes | SHA256 |
| --- | --- | --- |
| canonical-conversation-consumer.cjs | 26423 | 8e54b08c36546414897e470c11c09c7e3d2468ca67ed98057f850a35be850fe1 |
| conversation.cjs | 2527 | 5a49df7923e2536a914bebd7da8e1252fbd53c2bb90790379cabc14b637fdab9 |
| main.cjs | 22995 | bbfe06a6829d202b60584f7ec9f4a4f8d531593f14a0f244830e356c829cac8e |

The fixture executes the actual Consumer validation, turn lookup, browser dispatch orchestration and bridge/evidence persistence methods. Before compiling the verified source in memory, the test applies the same single literal correction as the production builder: bridge creation uses candidate.binding_context_digest for context_snapshot_digest, while the frozen USER context stays unchanged. Its new relay and lookup helpers come from production code. The external browser, MC and canonical delivery adapters are controlled test boundaries. The ingress fixture uses durable temporary SQLite and the captured HTTP create/get/events/complete contract, including public omission of private metadata. No test result here claims a real SaaS inference or production connection.

R16.2 additionally executes the full pinned main after the production builder's exact source transformations. Controlled Electron/module boundaries verify hidden startup, retained SaaS renderer and project navigation, paused transport, duplicate-start visibility, and explicit operator session opening. This is a startup composition test, not a real Electron process or SaaS inference.
