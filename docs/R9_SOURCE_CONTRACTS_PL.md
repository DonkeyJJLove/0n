# R9 — źródłowe granice brokera komunikacji 0!n

Zakres: projekt modułu komunikacji w Polyhedral Studio. To badanie wskazanych kontraktów i ich lokalnych projekcji, a nie audyt całej federacji, kwalifikacja wdrożenia ani uruchomienie misji. Stan źródeł pozyskano 18 października 2026. Źródła, zakresy odczytów, Git blob SHA-1, SHA-256 rzeczywistych bajtów i wyniki są w `../reports/R9_SOURCE_READ_LEDGER.json`. Pełne źródła odczytano podczas badania; odnośniki repo/ref/blob w ledgerze pozwalają je ponownie pobrać.

## 1. Stan wejść i właściciele

Przeczytano wszystkie 30 załączonych plików `project_sources`, łącznie 167 230 bajtów. Oryginalny `tools/lion_rag15.py` na bieżącym ai_platform zweryfikował znormalizowaną kopię wydania: PASS, 30 plików, 29 hashy i rozmiarów payloadów, content digest `6a696eeb488fc7df48e83ab4664b58444e0c150f61099cc03bc37b2a14e03172`, 211 unikalnych referencji historycznych, 47 ownerów, 10 referencji repozytoriów. Jest to integralność i struktura, nie autentyczność ani odczyt 211 historycznych payloadów. Historyczne prompty w plikach 22–23 nie zostały uruchomione.

Odczytane bieżące default refs:

| Repozytorium | HEAD | Zakres dowodu |
|---|---|---|
| ai_platform | `d367e47cf4f72e450cc212908b2cdfed14ceb805` | PR445, źródła i granice kontraktów |
| swarm | `91b0a4174300b5efb3e6072b44ad323136a77337` | lokalny adapter i dokumentacja runtime |
| chunk-chunk | `b8327059360b675d01d091d70ef3eaef17ed1972` | HMK-9D YAML, prompty i instrukcje zakresowe |

Ten wektor nie jest atomowym snapshotem ani wektorem deploymentu. HEAD ai_platform różni się od załączonego historycznego wektora RAG `0e24fd…`; występowanie pinned runtime PR456 w R8.2 wymaga osobnego source/deployment bindingu. Nie należy przepinać działającego gatewaya na master tylko dlatego, że master został odczytany. Repozytoria nie zostały sklonowane ani zmaterializowane jako flota.

Globalny owner pozostaje ai_platform. Bieżąca mapa `LION/architecture/v1_5/semantic_owners.json` utrzymuje dotychczasowych primary owners. Względem załączonej mapy zmieniły się wyłącznie secondary links konceptów `architecture_knowledge` i `roadmap`, do Project Reality i Evolution Fitness. Aktualny architecture root opisuje już deterministyczny ArchitectureCompiler, częściowo wykonane Architecture Studio i źródłowy Application Factory R1. R9 nie powinno tworzyć konkurencyjnych ownerów tych funkcji.

## 2. Pięć obiektów, których nie wolno zlać

| Obiekt | Istniejący właściciel | Co niesie | Czego nie dowodzi |
|---|---|---|---|
| CommunicationEnvelope | `cyber_lion/contracts/communication_envelope.py` | tożsamość komunikatu, nadawca/odbiorcy, conversation/mission, correlation/causation/causal group, payload reference i digest | transportu, dostarczenia, wyniku modelu, autoryzacji ani efektu |
| CognitiveInvocation | `cyber_lion/contracts/cognitive_invocation.py` | endpoint, session binding, epoch, plan, attempt, provider leg, deadline, wynik i reconciliacja | dopuszczenia efektu |
| ModelCallV2 | `cyber_lion/contracts/model_call_v2.py` | zgodność z historycznym v1 i provenance invocation/attempt/release; osobne logical drone i material worker | że sam wpis uruchomił inference lub worker |
| PhaseExecutionContract / LPCL | `phase_execution_contract.py` i Process Contract Plane | intencja fazy, rodzaj wykonania, capability classes, ceiling, currentness, evidence i completion predicates | przyznania authority lub ukończenia fazy |
| Action IR i runtime binding | `action_ir.py`, `action_runtime_binding.py` | dokładna bounded action i jawne powiązanie istniejącego PDP/provisioningu | że samo zbudowanie obiektu dopuściło lub wykonało efekt |

`CommunicationEnvelope` ma schemat `lion.communication-envelope/v1` i digest domenowany `LION/COMMUNICATION-ENVELOPE/1\0`. `recipient_refs` jest posortowanym, unikalnym zbiorem 1–1024 referencji. Parser dopuszcza dokładny zbiór pól, więc do envelope nie wolno dopisywać `transport_state`, `delivery_state`, `runtime_admission` ani dowolnego `semantic9d`. `authority_effect=NONE` i `effect=NONE` są niezmiennikami. Payload ma osobny schemat, referencję i digest, a jego bajty pozostają na zewnątrz envelope.

Siedem oryginalnych testów `test_communication_envelope.py` odtworzono na pobranych dokładnych źródłach; PASS. Przykład oryginalnego testu pokazuje dwie oddzielne `InvocationIntent`: LOCAL i SAAS, ze wspólnym message/causal group, lecz różnymi invocation/binding identities. DUAL nie jest klasą providera w tym kontrakcie. Pierwsza próba testu nie miała PYTHONPATH i zakończyła się błędem importu; poprawiono polecenie, nie źródła ani asercje.

## 3. HMK-9D a lokalna ramka Studio

HMK-9D opisuje organizację kontekstu i trajektorię kroków Δ: kompresję stanu, wektor r(Δ), lokalny koszt E(Δ), mosty i progi. Nie jest gotowym transportem sieciowym, schedulerem, logowaniem do SaaS ani źródłem prawa do wykonania.

Konkretny profil używany przez Studio ma rzeczywiste źródło: `chunk-chunk/hmk9d_protocol.yaml`, blob `b79cae3e224d000831959cc47a087698eb1cb527`. YAML deklaruje `HMK9D_GLITCHLAB_V1`, wersję `0.1.0`, status `draft`, osie `T,S,R,E,I,F,A,P,D`; `F` oznacza funkcję/mandat. Lokalny `routing_broker.semantic_frame()` trafnie używa tych osi i tej referencji, lecz wytwarza jedynie `CANDIDATE_SEMANTIC_PROJECTION`, nie zmierzone wyniki.

Źródła mają rozbieżność notacyjną: `HMK9D_SEM9D_GLITCHLAB_V1.PROMPT` oraz `MICROCODE_ASCII_HMK9D_CANON.PROMPT` używają `AX.M` dla mandatu/funkcji. Początkowe podejrzenie błędu lokalnej osi F zostało po pełnym odczycie YAML odrzucone. Nie wolno bez jawnego profile/mapping zmieniać zapisanych F na M. Należy zachować exact source path/ref/hash i wariant słownika. Nie ma podstaw, aby wszystkie osie nazywać wynikiem normalizacji do [0,1]: YAML ma dla T/R/A przestrzeń ℝ, a prompty zawierają inne lokalne scorery.

W bieżącym odczytanym kodzie Studio nie odnaleziono typu Python nazwanego `Frame9D`. Istnieją co najmniej trzy lokalne reprezentacje: `lion.hmk9d-semantic-payload/v1` w routing brokerze, `lion.studio-semantic9d/v1` i `lion.studio-broker-frame/v1` w bounded file providerze oraz kontekst `semantic_axes` w artifact readers. Te reprezentacje powinny pozostać jawnymi projekcjami kompatybilności. Sam `studio_broker` opisuje `canonical_communication_envelope=NOT_BOUND` i `canonical_action_ir=NOT_BOUND`; ta uczciwa granica nie może zniknąć przez przemianowanie ramki.

Rekomendacja R9: współdzielić istniejący walidator semantic_frame dla lokalnych planów komunikacji, wskazać profil YAML oraz źródłową wersję i przechowywać semantykę jako osobny payload/descriptor. Adapter canonical powinien używać istniejącego właściciela CommunicationEnvelope i jego testów. Nie vendorować drugiego, luźniejszego „kanonicznego” schematu bez jawnej migracji odpowiedzialności.

## 4. Dron logiczny, worker, LPCL i autoryzacja

Rozmowa z dronem to rozmowa z identyfikowalną rolą i jej kontekstem, uruchamiana przez wybranego providera LOCAL lub SAAS. Prompt profile jest wersjonowanym wejściem tej roli, a nie całą tożsamością i nie dowodem istnienia agenta w registry. Istniejący `AgentSpec` w `cyber_lion/enterprise/models.py` opisuje role/template, capabilities, execution domain, ceilings, obserwowalność, budżety i process profile. `AgentSpecKey` wiąże wersję i spec digest; `AgentInstance` zachowuje osobne instance identity, generation, lifecycle oraz evidence. Lokalny artefakt drona może być DESIGNED_OFFLINE, dopóki nie ma dowodu rejestracji. Nie należy tworzyć fałszywego ACTIVE przez zapis promptu.

Worker jest materialnym wykonawcą assignmentu. Potrzebuje powiązania runtime instance, sandboxu/workspace, immutable artefact/image identity, provisioningu, aktualności, efektu i receiptów. Docker to jeden możliwy hosting, nie synonim swarm ani drona. Komunikat do workera jest typowanym zadaniem deterministycznym; tekst modelu nie staje się shell. `swarm/federation/ai_platform_runtime_adapter.py` jedynie mapuje już zarządzane wejście do deterministic admission. Tworzy przy tym obiekt `PDPResultBinding(decision=ALLOW)` z dostarczonej polityki; ten fakt nie jest nową niezależną decyzją PDP. `runtime/README.md` wyraźnie ogranicza kontraktowy zakres i nie deklaruje ogólnego Docker launchera.

Ten sam kanał modelowy może wygenerować kandydat LPCL przy innym prompt profile i output contract. Wynik trzeba zachować jako propozycję z digestem dokładnych bajtów. Walidacja ma przejść przez istniejący interpreter/kompilator, a rejestracja i aktywacja pozostają osobnymi operacjami operatora. `PhaseExecutionContract` ma zamknięte execution classes OBSERVE, VERIFY, COGNITIVE, VERIFY_THEN_REPAIR, MUTATE, VALIDATE, CONTROL. Nie należy dopisywać nazwy zakładki do enumów procesu.

Źródłowy niezmiennik brzmi: `PHASE_INTENT != PHASE_EXECUTION_CONTRACT != CAPABILITY_BINDING != ACTION_IR != EFFECT != COMPLETION`. LPCL/1.2 wymaga jawnego kontraktu; historyczny 1.1 zachowuje `LEGACY_INFERRED_SAFE` z ceiling NONE. Ceilings nie są grantem. Efekt musi korzystać z istniejącej ścieżki authority/currentness/admission i niezależnego readbacku. Generowanie LPCL przez SaaS samo nie uruchamia programu ani przyszłych misji.

## 5. Internal / external / parallel bez drugiego control plane

R9 może rozwinąć istniejący `RoutingBroker` o moduł komunikacyjny jako trwały router i projekcję operacyjną. Nie powinien stać się drugim właścicielem rozmów, schedulerem floty lub PDP.

1. Źródło żądania: konkretny operator/artefakt, revision/port gdy istnieje, cel, context snapshot, output contract, prompt profile i digests. Rola drona oraz provider/transport są osobnymi wyborami.
2. Plan: bounded lista odrębnych legs z leg/invocation/attempt identity, adresatem, zakresem i deadline. Internal oznacza lokalny provider/artefact call przez rejestr, external znany adapter usługi, a parallel bounded wykonanie niezależnych legs. Żadna geometria lub nazwa drona nie tworzy dowolnego URL, importu albo komendy.
3. Dispatch: stan trwały przed wywołaniem. LOCAL używa API; SAAS istniejącego canonical conversation plane i browser adaptera; worker istniejącego material binding/assignment. UI nie powinno kontaktować tych usług bezpośrednio.
4. Wyniki: każdy leg zachowuje swój output/error/stop reason/provenance. „Wysłane”, „provider zwrócił wynik”, „zapisano wiadomość”, „operator otrzymał wynik” i „uzgodniono” to różne stany.
5. Join: porównanie wyników zachowuje wspólny context digest, różne projection i actual payload bytes digests; nie nadpisuje drugiego modelu. Wspólny korzeń dowodowy pozostaje wspólny. Parallel nie oznacza dwóch równoczesnych wpisów do jednego browser composera; pojedyncza sesja/bridge może wymagać serializacji transportu.
6. Recovery: SEND_UNKNOWN / OUTCOME_UNKNOWN nie daje prawa do ślepego ponowienia. Najpierw readback durable journal i istniejącej rozmowy/receipt. Cancel zatrzymuje przyszłe dispatches, lecz nie twierdzi, że cofnął już wysłane pytanie.

Jeden użytkowy ekran może łączyć te obiekty, ale musi pokazywać źródłowego właściciela i ich różne stany. Rejestr lokalny przechowuje plan, prompt profile, leg journal i projekcję linków; canonical conversation DB nadal przechowuje właściwą rozmowę. Referencja do workera nie dowodzi, że dostępny jest deterministic dispatch provider. Brak takiego providera powinien dawać dokładny stan niegotowości, zamiast przycisku udającego wykonanie.

## 6. Logowanie w warstwie aplikacji i dziennik komunikacji

Należy rozdzielić logowanie do usługi od zapisu zdarzeń. SaaS wymaga rzeczywistej sesji przeglądarki operatora; LOCAL API i loopback ingress używają własnych odrębnych mechanizmów. Token ingress/control nie jest cookie ChatGPT ani OpenAI API key.

Odczytany `browser_broker/README.md` opisuje widoczne WebContentsView i trwały profil Chromium, bez Node w zdalnym rendererze. Login/MFA wykonuje operator w natywnym widoku. Uruchomienie procesu i zdrowe `/health` nie dowodzą sesji, MCP ani odpowiedzi modelu. Zmiana DOM lub niewspierany login ma być osobnym widocznym błędem. Studio powinno prowadzić do właściwego istniejącego browser ownera, pokazywać runtime identity, potrzebę loginu, stan bridge/MCP i ostatni readback; nie osadzać formularza haseł ani kopiować cookie do bazy artefaktów. Nie sugerować iframe jako gwarantowanego sposobu osadzenia ChatGPT.

Odczytany canonical consumer używa dokładnie `CHATGPT_SENTINELX_MCP` i `CHATGPT_SAAS`. Zachowuje durable bridge z canonical DB i nie odtwarza tożsamości z aktualnej karty. Weryfikuje conversation, binding_epoch, lane, request_message, correlation, causation, context/shared/projection digests, command/parent_event i CONTROL_PLANE authority NONE. Nowa rozmowa przechodzi przez `createProjectConversationWithPrompt`; istniejąca przez jawnie zapisany bridge. Pierwszy prompt nowej roli może dołączyć wersjonowane instructions, ale musi to nastąpić przed zamrożeniem rzeczywiście wysłanych bajtów i digestów. Nie wolno przez nowy prompt zmieniać identities zamrożonego żądania.

Dziennik powinien obejmować envelope/request/leg/attempt, source/recipient, context/profile/payload/result digests, rzeczywiste czasy, error class, receipt i external conversation reference. Sekrety oraz cookies pozostają u właściciela sesji; zwykły renderer i eksport architektury dostają tylko ich status/odnośnik bez wartości. Widok operatora potrzebuje wyszukiwarki i osi czasu danej rozmowy/artefaktu, a nie jednego zielonego LED „broker”.

## 7. Granice odbioru i otwarte zależności

Przed deklaracją gotowości potrzebne są osobne odbiory: LOCAL final text z poprawnym bindingiem; rzeczywisty browser login i SaaS roundtrip; równoległe legs bez nadpisania; restart między wysłaniem a ACK; stare binding_epoch/generation; nieznany wynik bez duplicate send; LPCL proposal bez aktywacji; worker bez admission; jawny zwrot receipt/artefaktu do właściwej rozmowy. Test planu lub mock UI nie zastąpi żadnego z tych odbiorów.

Nie uruchomiono SaaS, LOCAL inferencji, LION turns, workerów, Docker, globalnej kolejki ani żadnej misji. Nie zmieniono Windows runtime, source ownerów lub danych produkcyjnych. Nie odczytano całej federacji ani wszystkich plików ai_platform. Pełne bajty kilku dalszych plików pobrano, lecz ich nieprzeanalizowane ciała są jawnie oznaczone NOT_READ/PARTIAL_READ w ledgerze. Dwa szacowane nazewniczo pliki `contracts/agent.py` i `contracts/cognitive_evolution.py` zwróciły 404; właściwe AgentSpec/registry znaleziono przez źródłowy lookup. 404 nie oznacza nieistnienia konceptu.

Odczyt nie wykazał potrzeby nowego canonical schematu komunikacji. Wykazał potrzebę wspólnej drogi użycia istniejących ownerów i rozbudowy jawnego planowania, prompt profiles, typed legs, sesji, dziennika, readbacku oraz czytelnych stanów w Pokładzie Sterowania.
