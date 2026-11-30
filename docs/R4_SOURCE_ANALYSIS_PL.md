# Badanie protokołów, LPCL i granic wykonania dla Studio R4

Data: 2026-10-16. Zakres: źródłowy odczyt załączników, wersjonowane `project_sources` oraz wskazane niżej pliki GitHub pobrane z dokładnych commitów. Nie jest to obserwacja aktywnego runtime ani uruchomienie istniejącej misji LION.

## Wniosek konstrukcyjny

R4 realizuje najnowsze doprecyzowanie operatora przez oddzielne obiekty: RoutingBroker (niezależny routing funkcji deterministycznych i modeli), CoreAPI (kompilator powierzchni poleceń), StudioBroker (provider lokalnego efektu plikowego) oraz klienta Studio. Symulacja jest wywołaniem providera przez broker; provider plikowy nie definiuje całego brokera.

Intencja użytkownika łączy cztery potrzebne warstwy: opis artefaktu, semantykę procesu, planowanie i materialny skutek. Powinny współpracować przez typowane relacje, zachowując różne znaczenia swoich stanów. 14 ścian artefaktu i 9 osi HMK opisują odrębne przestrzenie: ściana jest rolą interfejsu, oś jest parametrem semantycznej perspektywy. Nie zachodzi relacja jeden do jednego między ich identyfikatorami.

Studio może być samodzielną aplikacją z własnym, opisanym Core API i lokalnym brokerem. Pierwszy użyteczny przyrost może wykonywać rzeczywiste zmiany plików w należącym do niego sandboxie, z pinem planu, kontrolą preimage i trwałym receiptem. Taki provider nie staje się automatycznie globalnym LION PDP, oryginalnym Mission Control ani materialnym workerem MD001. Integracja z tamtymi właścicielami musi pozostać jawnie opisana i powiązana z ich kontraktami.

## HMK-9D: rzeczywista definicja

Źródło główne: `DonkeyJJLove/chunk-chunk@b8327059360b675d01d091d70ef3eaef17ed1972:hmk9d_protocol.yaml`, pobrane przez GitHub connector. Odczytane bajty w `analysis/studio_r4/canonical_sources/hmk9d_protocol.yaml`. `meta.id=HMK9D_GLITCHLAB_V1`, `version=0.1.0`, `status=draft`.

Kontrakt abstrakcyjny: kompresor `F:S→Σ`, polityka `g:Σ→A`, zachowanie `H(s)=g(F(s))`. W tym modelu „policy” jest wyborem zachowania, nie implementacją zewnętrznego PDP ani nadaniem authority.

| Oś | Nazwa źródłowa | Domyślna metryka | Zakres |
|---|---|---|---|
| T | czas | lead_time_ms | ℝ |
| S | sens | semantic_coherence_score | [0,1] |
| R | relacja | relation_tension_index | ℝ |
| E | energia_poznawcza | cognitive_load_score | [0,1] |
| I | tozsamosc | identity_clarity_score | [0,1] |
| F | funkcja | mandate_strength_score | [0,1] |
| A | abstrakcja | abstraction_level | ℝ |
| P | przewidywanie | prediction_confidence | [0,1] |
| D | decyzja_token | commit_hardness | [0,1] |

Porządek jest dokładnie `[T,S,R,E,I,F,A,P,D]`. To nie 9 współrzędnych przestrzennych ani 9 wymiarów kontroli uprawnień.

Mosty ze źródła: `PLAN_PAUSE`, `CORE_PERIPH`, `SILENCE_EXHALE`, `VILLAGE_CITY`, `EDGE_PATIENCE` z trybami `EDGE`/`PATIENCE`, `LOCUS_MEDIUM_MANDATE`, `HUMAN_AI`, `THRESHOLD_TRANSITION`, `SEMANTICS_ENERGY`.

Źródłowe instrukcje microcode: `CHUNK_SEG`, `APPLY_BRIDGE`, `ACCUM_ENERGY`, `ENTER_GATE`, `COMMIT_IF_OK`, `FEEDBACK_UPDATE`, `EMIT_STEP_EVENT`. Opisują abstrakcyjną maszynę; ich obecność w YAML nie dowodzi uruchomienia VM. `COMMIT_IF_OK` nie zastępuje kontroli efektu w providerze. Delta mostu może wyprowadzić niektóre osie poza deklarowany przedział; ewentualny clamp/normalizacja wymaga jawnej decyzji adaptera Studio, a nie przypisania tej reguły źródłu.

`microcode.vm.event_envelope` definiuje `step_id`, `process_id`, `bridge_id`, `delta_vector_9d`, `state_before_9d`, `state_after_9d`, `energy_local`, `egdb_refs` (`event_id`, `run_id`, `sha`, `mosaic_id`). Zdefiniowane tematy to `hmk9d.step@v1` oraz `hmk9d.diagnostics@v1`.

Kontrakt `contracts/process_semantics.py` z tego samego commitu potwierdza ścisłe osie, `runtime_identifier_policy=INTERNAL_ONLY`, `authority_effect=NONE`, `execution_effect=NONE`. Samodzielny kod stdlib odczytany do `analysis/studio_r4/canonical_sources/process_semantics.py`.

Załączony `LION_ARCHITEKTURA_KOMUNIKACJI_HOLOMOZAIKOWEJ_R2_PAKIET(6)/LION_ARCHITEKTURA_KOMUNIKACJI_HOLOMOZAIKOWEJ_R2.md`, sekcje „Czym dokładnie jest HMK-9D” i „Projekt wspólnej koperty”, potwierdza tę separację. Projektowany `lion.holomosaic-routing-frame/v0.1-CANDIDATE` jest nazwany niewdrożonym złożeniem, nie istniejącym API.

## Canonical CommunicationEnvelope: dokładne pola

Źródło dostarczone w świeżym pakiecie:
`LION_R3_ZRODLA_MODELE_DOWODY_20261014(4)/LION_ATLAS_R3_WORK/inputs/source_transfer/ai_platform/cyber_lion/contracts/communication_envelope.py`.

Schemat `lion.communication-envelope/v1` ma dokładnie 17 pól:

`schema_id`, `envelope_id`, `sender_ref`, `recipient_refs`, `conversation_ref`, `mission_ref`, `correlation_ref`, `causation_ref`, `causal_group_ref`, `payload_schema_ref`, `payload_ref`, `payload_digest`, `created_at`, `authority_effect`, `effect`, `envelope_digest`.

`communication_envelope_from_mapping()` odrzuca dodatkowe oraz brakujące klucze. HMK powinno być odrębnym referencjonowanym payloadem, nigdy dodatkowymi polami tej koperty.

- Identyfikatory: `^[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}$`.
- `conversation_ref`, `mission_ref`, `causation_ref`, `causal_group_ref` dopuszczają null.
- `recipient_refs`: 1–1024 unikalnych, leksykograficznie posortowanych referencji.
- Digests: dokładnie 64 małe znaki szesnastkowe, bez prefiksu `sha256:`.
- `created_at`: kanoniczny UTC ISO8601 z końcowym `Z`.
- `authority_effect=NONE`, `effect=NONE`.
- `envelope_digest = SHA256(b"LION/COMMUNICATION-ENVELOPE/1\0" + canonical_json(payload_without_digest))`, z sortowaniem kluczy, separatorami `,`/`:`, `ensure_ascii=False`, `allow_nan=False`.
- Samoprzyczynowanie `causation_ref == envelope_id` jest zabronione.

Odrębny schema Studio może osadzić lub referencjonować taką kopertę oraz jej payload. Musi jawnie identyfikować się jako adapter Studio; nie powinien sugerować istnienia nowego globalnego protokołu transportowego LION.

## LPCL: da się użyć rzeczywistego kompilatora

Dokument `project_sources/11-10_LPCL_AND_MISSION_CONTROL.md` wymaga sprawdzenia prawdziwego parsera i obu ingressów, a nie parsowania pozornego przez liczenie `PHASE`.

Pobrano z `DonkeyJJLove/ai_platform@d367e47cf4f72e450cc212908b2cdfed14ceb805`:

| Plik | Git blob SHA1 |
|---|---|
| cyber_lion/process_language/canonical_run.py | 2b3956594712f6a9e7717c91addd6693f28ff377 |
| cyber_lion/contracts/process_ir.py | 67ed81ecbdf97c7dc6eba42a7a6e246f02d1bac6 |
| cyber_lion/contracts/phase_execution_contract.py | 8751438ed73a4b849865adfaa24305862edeba58 |
| cyber_lion/process_language/fleet_mission.py | df7af295446a16827cc5331161f4243b1985e99a |

Te cztery moduły wymagają jedynie stdlib i wzajemnych importów. Zostały włączone do prywatnego `lion_studio._vendor.lion_canonical`. Jedyną zmianą implementacji jest relokacja trzech importów w `canonical_run.py`, z widocznym nagłówkiem modyfikacji. Pozostałe pliki są bajtowo zgodne. Test weryfikuje SHA256 oraz Git blob SHA1 źródeł po cofnięciu relokacji importów. Repo ma Apache-2.0; pełny LICENSE dołączono. Root `NOTICE` zwracał 404 przy odczycie z tego commitu.

Adapter `lion_studio.lpcl.compile_program(source)` wykonuje prawdziwe `compile_canonical_run`, eksportuje dokładny digest źródła UTF-8, oddzielny semantic ProcessIR digest, FleetMissionIR i pełne `PhaseExecutionContract`. `default_program()` jest rzeczywistym LPCL 1.2 z trzema fazami: odczyt modelu, materializacja kandydata, weryfikacja. Nazwy capability `STUDIO_*` są zadeklarowanymi potrzebami lokalnego produktu, nie twierdzeniem o wpisach w globalnym rejestrze LION.

Ograniczenia adaptera: 256 KiB źródła, do 200 faz, brak NUL i niepoprawnego UTF-8, `TERMINATION=COMPLETE_ON_DONE`, niepuste `LINEAGE`, nieefektowe flagi źródła. LPCL 1.1 zachowuje rzeczywistą ścieżkę `LEGACY_INFERRED_SAFE`; interfejs eksportu identyfikuje ją odrębnie.

Ważny szczegół składni potwierdzony testem: predykat należy pisać inline `COMPLETION=CANDIDATE=OBSERVED`. Osobna linia `CANDIDATE=OBSERVED` po `COMPLETION=` zostaje przez upstream parser odczytana jako nowy klucz, przez co kontrakt nie ma completion.

Rezultat `CANONICAL_COMPILED` nie znaczy `TASK_READY`, zarejestrowanej misji ani wykonania. Preflight używa pustego rejestru capabilities, daje `WAITING_FOR_CAPABILITIES`, a `runtime_binding=UNBOUND`. Źródłowe `authority_closure=PASS` jest syntaktyczną oceną obecności deklaracji, nie decyzją PDP; adapter zapisuje tę uwagę w ostrzeżeniu. Nie odczytano ani nie przetestowano panelowego runtime ingressu `tools/lion_mission_control_v3.py`. Tym samym nie ogłaszamy naprawienia oryginalnego panelu czy jego end-to-end przejścia.

Przeprowadzono 8 testów izolowanej kompilacji: poprawny IR i kontrakty, dokładne source bytes przy komentarzach/CRLF, odrzucenie brakujących kontraktów, nieznanych pól, niespójnych ról i action class, ograniczeń źródła i deklaracji efektów, zgodność 1.1 oraz integralność pinned vendor.

## Authority, broker i obserwacja

`project_sources/13-12_AUTHORITY_ACTION_RUNTIME.md` rozdziela propozycję, decyzję authority, runtime admission, wykonanie, raport wykonawcy, obserwację i reconciliację. `project_sources/17-16_FAILURE_RECOVERY_AND_OBSERVABILITY.md` wymaga rozliczenia nieznanego skutku przed retry. Idempotency key sam nie daje exactly-once.

Z załączników wynika spójny kierunek odbioru:

1. Związać source vector i revision modelu; utrwalić immutable plan z digestem.
2. Zbudować semantyczny payload 9D i adresować go do jawnego brokera/providera.
3. Rozróżnić symulację od admission lokalnego providera lub od zewnętrznego LION admission.
4. Przed mutacją porównać preimage hash, scope, generation/fence, binding i budżet.
5. Zapisać nowe bytes; utrwalić receipt z after hash; odczytać wynik.
6. Retry po utracie potwierdzenia zacząć od rekonsyliacji zapisanych bytes i ledgeru.
7. Nie rozszerzać scope i nie aktywować samodzielnie kolejnej misji.

Przy fizycznym providerze plików Studio sensowna granica to `APPLICATION_OWNED_SANDBOX`. Wynik to rzeczywisty lokalny skutek w tym zakresie, nie wdrożenie docelowej federacji. Operacje code candidate, Git commit, PR, merge i deployment pozostają różnymi efektami.

## Mission Control i samoopis

`project_sources/22-21_MISSION_PROGRAM_DESIGN.md` wymaga trwałego identyfikatora misji, celu, exact source vector, ownera, peerów, wejść/wyjść, kontraktów, dostępności providera, klas efektu, parsera, guardów, evaluatorów, budżetu, testów, readbacku i recovery. Trzeba osobno pokazać stan modelu procesu i stan dowodów jego wykonania.

`project_sources/14-13_PROVENANCE_MEMORY_AND_EVIDENCE.md` definiuje claim ze scope, czasem i klasą źródła; identyczny korzeń dowodu nie tworzy niezależnych obserwacji. `project_sources/16-15_EVOLUTION_AND_HOMEOSTASIS.md` wymaga zachowania wyników negatywnych i generacji.

Wiedza i szybka baza powinny dlatego przechowywać opis, source refs, relacje, epistemic status, obowiązującą revision, generation, zależności i lineage. Indeks SQL jest projekcją przyspieszającą odczyt, a immutable zapis i hash chronią źródło rekonstrukcji. Nie należy wnioskować fizycznej odległości, energii CPU ani uprawnień z geometrycznej odległości/koloru obiektu.

Samoopis Studio powinien wskazywać swoje moduły, API/CLI, protokół adaptera, bazę i providery jako zwyczajne artefakty z relacjami. Zmiana samoopisu to zapis modelu. Zmiana faktycznych bajtów aplikacji to osobny plan i skutek; nie zachodzi przez zapis opisu.

## Rozbieżności i historyczność źródeł

- Załączony R2 i ON R1 rozróżniają master `d367e47…` od draft PR456 `3aaaf2e…`; nie wolno łączyć obu w jedno aktualne drzewo.
- `upload/LION_RECON_2026-10-15(1).md` opisuje historyczny stan 11 handoffów i nieaktywny Electron; raport nie jest bieżącą obserwacją 2026-10-16. Nie wyprowadzamy z niego aktualnego zdrowia brokera.
- R6 implementation plan jest oznaczony `PROJECT_PROPOSAL / NOT_LPCL / NOT_AUTHORITY / NOT_STARTED`. Jego węzły W01–W12 nie są enumami schedulera.
- „9D protocol” w wypowiedzi użytkownika może oznaczać docelową ramkę komunikacji; źródłowo HMK pozostaje semantycznym draftem. Rozwiązaniem jest wersjonowany adapter z osobnym kontraktem transportu, a nie zmiana znaczenia istniejących typów.
- Futurystyczne LPCL/Mission Control w Studio są uzasadnione jako interfejs pracy nad programami, konfiguracją, symulacją i receipts lokalnego brokera. Nie oznaczają przejęcia progress cursor oryginalnego scheduler'a ai_platform.

## Uzupełnienie: pozostałe rodziny załączników

Odczyt protokołowy uzupełniono o dokumenty integracyjne i odpowiednie przekroje obu atlasów. Poniższa tabela opisuje wpływ każdej rodziny materiału na przyrost aplikacji, nie pełny audyt każdej linii wszystkich repozytoriów.

| Rodzina wejść | Ustalenie istotne dla upgrade | Konsekwencja dla produktu |
|---|---|---|
| LION_POLYHEDRAL_ARTIFACT_R1(6).zip + instrukcja R3.1 | Istniejący editor ma już SQLite projektów i katalogu oraz rozdzielone document/catalog revisions. Instrukcja opisuje bazę R3.1, nie nowe runtime. | Utrzymać format i historię, dodać indeksy oraz warstwy opisu; nie uzasadniać nowej bazy nieprawdziwym twierdzeniem, że poprzednia wersja nic nie zapisywała. |
| ON_ARCHITEKTURA_EWOLUCYJNA_PROJEKT_R1_PAKIET(4) | Metadrzewo łączy repo/plik/ref i role architektury; status SOURCE_BOUND_DESIGN_R1/NOT_DEPLOYED. Core, adaptery, Mission Control i runtime mają osobnych ownerów. | Core API może generować inspekcyjną powierzchnię poleceń z modelu; wygenerowana definicja nie nadaje callable provider, dopóki nie istnieje jawny binding. |
| LION_WYKRESY_ARCHITEKTURY_EWOLUCYJNEJ_20261014(9) | Sześć wykresów; pętle ontologii, fabryki, misji i samoewolucji mają osobne granice. MMD i render SVG/PNG są tymi samymi perspektywami. | Modelować pętle jako osobne obiekty oraz rozliczane generacje; nie liczyć trzech formatów grafiki jako trzech dowodów. |
| LION_SHD_FEDERATION_RESEARCH_DESIGN_R1(10) | TARGET_ARCHITECTURE jest DESIGN_ONLY. REQUIRES/PRECEDES, negacja i alternatywy to wąska gramatyka; niezrozumiany tekst daje DEFER. Native parent-validation i modelowy benchmark pozostają niepotwierdzone. | Opis semantyczny i ręczne/algorytmiczne modelowanie mają działać jako typed IR. Nie obiecywać ogólnego NLU ani latentnej kontroli modeli. Source spans, falsyfikator, scope/cutoff i lineage muszą pozostać dostępne. |
| LION_SEMANTIC_PRE_MODEL_FILTER_R1(9) | Ręcznie zakodowany kompilator konkretnej heurystyki wiąże 19 literalnych fragmentów; interpreter typed IR operuje na 9 klasach, 22 węzłach i 15 relacjach. PASS_LIMITED/ESCALATE nie są PDPResult. | Ewentualne użycie filtra jest osobnym adapterem proponującym projekcję. Zachować UNKNOWN/RECONSTRUCT i odróżnić przygotowane bajty od faktycznie wysłanych. |
| LION_R3_ZRODLA_MODELE_DOWODY_20261014(4) | Dostarcza rzeczywiste kontrakty, historyczny transfer źródeł i modele dowodowe; część jest pinned master, część materiałem starszej epoki. | Wznowić od oryginalnych klas dla envelope/IR zamiast przepisać nazwy dokumentów na rzekome nowe API. Każdy adapter zachowuje source identity. |
| LION_AUTONOMOUS_IMPLEMENTATION_R6 + RECON 2026-10-15 | R6 to propozycja, nie LPCL uruchomiony. RECON ma historyczne obserwacje Windows, hostów i nierozliczonych handoffów. | Mission Control Studio pokazuje osobno plan, lokalny run, provider i receipt. Nie przejmuje starych requests ani cudzych progress cursors. |
| Communication R2(6) | HMK9D jest draftem semantycznym, canonical envelope jest strict, transport i effect ledgers są osobne. | Osobny payload 9D, adresowanie do brokerów i niezależny ślad provider outcome. |
| Atlas R2 (137 stron) + Architektura w działaniu R3 (300 stron) | L0–L6 to skala rozwinięcia dokumentacji, F/P/H to horyzonty czasu; piętnaście native architecture layers stanowi jeszcze inny wymiar. R3 zachowuje wszystkie strony R2 i rozszerza je, więc korzenie dowodów są wspólne. | Nie utożsamiać abstraction rank z katalogiem Git, native layer, czasem lub poziomem zagnieżdżenia. Relacje defines/realizes/refines i containment powinny pozostać odrębne. |

Odczytane w atlasie R2 fragmenty: „Trzy osie i granica dowodu”, „Siedem poziomów a piętnaście warstw”, „Carrier-last i problem samoodniesienia”, rozdzielenie Git/Mission Control/pamięci. W R3: orientacja i genealogia tomu, LPCL/PhaseExecutionContract, CommunicationEnvelope, granice model–receipt–obserwacja oraz końcowe ograniczenia. Instrukcja R3.1: zakres wydania, dwie istniejące bazy, wersje schematów i historyczny charakter testów.

Duplikaty PDF są rozpoznane przez zespół po SHA256 w `analysis/studio_r4/pdf_coverage.json`: kopie R2(3)/(4) mają ten sam hash `592459765bb85962b69de2a19b8d74af04d8d352b8bc459f092f6ada680827c2`; R3(2)/(3) mają `5586acda466f8069f4395a8051b47ef2618d0d48c9fff08980bed057fc5a42b5`. Ponowny plik nie jest nowym niezależnym dowodem.

## Przegląd implementacji Core API i niezależnego brokera

Przeprowadzono odczyt `core_api.py`, `routing_broker.py`, `studio_broker.py` oraz ich testów. Nie zmieniano tych modułów w ramach przeglądu; właściciele otrzymali konkretne defekty i wdrożyli poprawki.

| Ustalenie | Znaczenie | Odbiór po poprawce |
|---|---|---|
| Publiczne simulate/execute dopuszczały null digest przez prywatne `_plan(..., None)` | Można było pominąć dokładny pin recenzowanego planu. | Osobna walidacja wymaganego 64-hex w obu publicznych metodach; reprodukcja z null daje ValueError, zero plików i zero runs. |
| Routing nazywał COMPENSATED/RECOVERY_REQUIRED providera COMPLETED | Pipeline mógł kontynuować po nieudanym materialnym celu. | Osobne routing_status=DELIVERED i provider_outcome=COMPENSATED; run/pipeline FAILED; reprodukcja zatrzymuje się po pierwszym kroku. |
| Relację kontrolną można było pominąć przy wywołaniu generated port | Geometryczna bramka nie musiała zostać oceniona. | Powiązane incoming dataflow/exposes wymagają jawnego relation_id, kontroli endpointu, kontraktu, revision i gate. Project digest wiąże także parametry. |
| Niepoprawny kształt projektu wywoływał AttributeError w capabilities | Błędny dokument mógł zerwać odpowiedź HTTP bez diagnostyki. | compile_registry odrzuca błędy modelu przez ValueError; reprodukcje artifacts=[7] i metadata=[] zwracają CORE_PROJECT_INVALID. |
| Pipeline ograniczał tylko pojedyncze wyniki | Suma 50 wyników mogła przekroczyć deklarowany budżet odpowiedzi. | Dodano limit zsumowanego trace; duże wyniki pozostają w osobnych child runs i dalsze kroki nie są wywoływane. |

Osobno zgłoszono i poprawiono normalizację własnego semantic9d routing payloadu: fałszywe `schema=lion.communication-envelope/v1` jest odrzucane jako BROKER_9D_SCHEMA, a `authority_effect=ALLOW` jako BROKER_9D_CANNOT_AUTHORIZE_EFFECTS. Reprodukcja obu przypadków potwierdziła ValueError. Wynik jest zawsze kandydacką projekcją z authority_effect/execution_effect NONE.

Lokalny sandbox jest ograniczeniem kontraktu aplikacji, nie hypervisorem ani ochroną przed złośliwym administratorem tego samego hosta. Kontrole ścieżek, symlinków, hardlinków i reparse points są sensowne, ale nie należy przedstawiać ich jako niezależnej domeny zaufania lub zweryfikowanej izolacji kontenerowej. Readback w tym samym providerze to jawna lokalna obserwacja, nie niezależny obserwator całej federacji.

## Źródła odczytane do tej analizy

Główne sekcje RAG: `project_sources/03-02_ROUTING_AND_SOURCE_MAP.md`, `05-04_ARCHITECTURE_AS_IS.md`, `06-05_FEDERATION_AND_DEPENDENCIES.md`, `07-06_SEMANTIC_LANGUAGE.md`, `09-08_COMMUNICATION_AND_CONVERSATIONS.md`, `11-10_LPCL_AND_MISSION_CONTROL.md`, `12-11_FACTORY_BEANS_AND_MOSAIC.md`, `13-12_AUTHORITY_ACTION_RUNTIME.md`, `14-13_PROVENANCE_MEMORY_AND_EVIDENCE.md`, `16-15_EVOLUTION_AND_HOMEOSTASIS.md`, `17-16_FAILURE_RECOVERY_AND_OBSERVABILITY.md`, `22-21_MISSION_PROGRAM_DESIGN.md`, `24-23_EVOLUTION_EXECUTION_PROMPT.md`.

Załączniki: najnowszy communication R2(6), ON R1(4), źródła R3(4), autonomous R6, recon 2026-10-15; wspierający odczyt bieżących `src/lion_studio/model.py` i `src/lion_polyhedral/model.py` potwierdza 14 lokalnych ról ścian. Pełne pokrycie pozostałych załączników jest zadaniem zespołu, nie twierdzeniem tej wąskiej analizy protokołowej.
