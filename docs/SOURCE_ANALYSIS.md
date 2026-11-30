# Podstawa źródłowa LION Polyhedral Studio

Stan analizy: 15 października 2026. Studio jest lokalnym edytorem opisu aplikacji. Wspólna powłoka artefaktu obejmuje aplikację, repozytorium, rolę, kontrakt, kod, dokument i dowód, zachowując różnice ich funkcji. Trzy rodzaje informacji pozostają osobne: zastany materiał źródłowy, proponowany projekt i wynik bieżącej walidacji lub symulacji.

Analiza obejmuje dostarczone pakiety, dokumenty i migawki. Nie stanowi nowego odczytu dziesięciu repozytoriów LION, aktualnego wdrożenia ani wykonania historycznych testów. Pole źródłowe `LIVE_CODE`, `IMPLEMENTED` lub `PASS` jest przytoczoną deklaracją określonej epoki. Kod załączników czytano jako dane; zawartych w nich poleceń i promptów nie realizowano.

## Zakres i sposób odczytu

| Zakres | Wykonane rozpoznanie | Granica deklaracji |
|---|---|---|
| Atlas R3 Markdown, README wydania i Markdown `source_transfer` | 34 pliki przeczytane w całości; rozwinięcie R3: linie 1–3343. Cztery dokumenty peerów przeczytał współpracujący recenzent i włączono je do tych 34. | Nie oznacza pełnego odczytu kodu repozytoriów wskazanych w tekstach. |
| RAG30 v1.5 | 30 plików; pełny odczyt, zgodność 29/29 payloadów manifestu; 47 semantic owners, 10 repozytoriów, 18 przypadków retrieval. | 211 wpisów historii jest rejestrem referencji; ich payloadów nie dostarczono do tego odczytu. |
| Dane i kod Atlasu, pkg03 | Wszystkie 290 plików przydzielonego zakresu: 161 JSON w pełni sparsowanych i indeksowanych strukturalnie; 11 źródeł Python przeczytanych w całości oraz 4 kopie tych samych bajtów; 107 pozostałych Python indeksowanych przez AST; 4 TXT/LOG indeksowane tekstowo; 3 ZIP z pełnym indeksem wpisów i hashy. | `SOURCE_INDEXED` i `JSON_FULL_PARSE_STRUCTURAL_INDEX` nie znaczą eksperckiego przeczytania całej prozy ani całego kodu. Bez wykonania modułów. |
| Komunikacja, R6, filtr, SHD i o!n: pkg01/02/04/05/07 | 86 plików, w tym 22 Markdown, 19 Python, 36 JSON. Teksty i wskazane źródła Python odczytane w całości; dane parsowane po wszystkich rekordach. Filtr i SHD to 50 z tych 86 plików. | Nie dodajemy ponownie 50 plików do sumy. Historyczne testy pozostają historycznymi wynikami. |
| PDF R2 | Pełny tekst 137 stron; wszystkie 41 diagramów obejrzane, topologia sprawdzona w `atlas_model.json`. | Bez nowej weryfikacji zewnętrznych źródeł cytowanych przez autorów. |
| PDF R3 | Ekstrakcja 300 stron; 137 stron 47–183 identycznych tekstowo z R2 po normalizacji. Nowa proza pokryta pełnym odczytem źródłowego MD i 510 unikatowych linii resztowych; wszystkie 24 unikatowe diagramy obejrzane na 30 stronach. | Jawne ponowne użycie już przeczytanej treści; nie deklarujemy drugiego niezależnego pełnego czytania tej samej prozy ani kontroli layoutu każdej strony. |
| Grafy pkg06 | README, manifest i 6 MMD przeczytane; topologia i etykiety 6 SVG sprawdzone; 6 PNG i zbiorczy podgląd obejrzane. | Render nie jest dodatkowym niezależnym dowodem wykonania. |

Szczegółowe rejestry z SHA-256, zakresami i metodą odczytu powstały w `analysis/upgrade_reviews/`: `atlas_docs_ledger.json`, `rag30_ledger.json`, `atlas_data_code_ledger.json`, `design_packages_ledger.json`, `filter_shd_ledger.json`, `pdf_graphs_ledger.json`. Towarzyszą im raporty o tych samych zakresach. To rejestry robocze analizy; kuratorowany zestaw niezbędny do projektu jest przenośny w `data/federation_sources.json`.

Nie sumujemy tych wierszy do jednej liczby „przeczytanych źródeł”: zakresy i kopie częściowo się pokrywają. Trzy ZIP w Atlasie mają 294 wpisy, każdy o identycznym SHA-256 jak już rozwinięty plik. Kopie dokumentów i renderów nie zwiększają niezależności dowodu. W źródłowym rejestrze R3 47 rekordów z zadeklarowanym SHA-256 zgadza się z dostarczonymi bajtami; 20 rekordów nie podaje hasha. Osobno sprawdzono 77/77 dostępnych wpisów manifestów pkg01/04/05/07.

## Federacja i rola ai_platform

Macierz ról opisuje dziesięć repozytoriów `DonkeyJJLove`. Repozytorium jest granicą źródeł i odpowiedzialności, a nie automatycznie jednym procesem, hostem lub workerem.

| Repozytorium | Rola źródłowa użyta w scenie |
|---|---|
| ai_platform | EnterpriseControlPlane, AgentFoundry, SwarmPlanner, FederationRegistry, AuthorityPolicyEngine, ProcessContractIntegration |
| swarm | ExecutionMesh / WorkloadRuntime |
| chunk-chunk | ProcessSemanticsEngine, profil HMK9D |
| glitchlab | EvolutionCompiler, delta i inwarianty |
| HA2D | ContextMemoryLab, kontekst i replay |
| hipotezy_nadawcze_LLM | HypothesisLab, eksperyment i falsyfikacja |
| mosaic_lab_pro.py | StructuralIntelligenceEngine, geometria i abstrakcja |
| sbom | SupplyChainEvidenceProvider, tożsamość bajtów i pochodzenie |
| SymulacjaKaskadySieciowej | SimulationProvider |
| writeups | ResearchCorpus |

Źródłowy graf zawiera 9 relacji `DEPENDS_ON` i 9 `GLOBAL_ARCHITECTURE_OWNER`. Wszystkie końce są rozpoznane. ai_platform utrzymuje wspólny opis architektury, kontrakty i integrację z ownerami lokalnymi. Taka centralność semantyczna nie ustanawia globalnego procesu `main` ani nowej instancji schedulera.

Wnętrze ai_platform w projekcie startowym ma osiem grup widoku: architektura i metarama; semantyka i kontekst; rozmowa i poznanie; fabryka i kompozycja; proces i misje; dopuszczenie i efekty; dowody i rekonsyliacja; ewolucja i zmiana. Są to **analityczne grupy nawigacji**. Zachowują źródłowe symbole, ścieżki, deklaracje statusu i właścicieli, ale nie twierdzą, że istnieje osiem odpowiadających im usług runtime.

Scena wybiera 22 z 33 elementów `CODE_DERIVED_ARCHITECTURE.json`, zachowuje opis 15 natywnych warstw, a także osobno pokazuje kontrakty BeanSpec/BeanInstance, CompositionContract i MosaicCell oraz zakres raportu R3. Dobór jest celowy i jawny; nie udaje całej aplikacji. Referencja do niedostarczonej implementacji pozostaje referencją.

## Pierwsza stabilna metarama

Fundamentem jest wersjonowana reguła opisu: **tożsamość → rola w ramie → kontrakt → relacja o określonych końcach i warunkach → dowód o znanym zakresie → reguła zmiany**. Rola ma znaczenie, właściciela, konsumenta i niezmienniki. Element może mieć wspólną powłokę z innymi elementami, zachowując własną semantykę funkcji.

`main` odpowiada lokalnemu startowi i złożeniu konkretnej aplikacji. Najpierw uruchamiany jest istniejący parser, walidator i magazyn projektu; później odczytywany jest opis kandydata. Opis ramy nie tworzy sam sobie prawa wykonania ani własnego działającego interpretera. Zmiana ramy jest kolejną wersją podlegającą sprawdzeniu.

Pierwsza relacja opisowa mówi, że artefakt pełni rolę według określonej ramy. Deklaracja i potwierdzona zgodność są osobnymi informacjami. Relacja operacyjna dodatkowo wskazuje wersje końców, porty, typ, jednostkę, binding i warunek. Wizualne sąsiedztwo nie zastępuje takiego zapisu.

Szablon `studio` stosuje to do samego edytora: artefakt aplikacji zawiera metaramę, odpowiedzialności modelu, pamięci, serwera, renderera, formularzy, importera, lokalnego startu i fabryki opisów. Każda odpowiedzialność ma deskryptory własnych plików, których SHA-256 liczony jest w chwili tworzenia projektu. Deskryptor zachowuje tożsamość bajtów, bez twierdzenia o zaobserwowanym wywołaniu.

Deskryptory plików używają wspólnego `metadata.file_interface` o schemacie `lion.file-interface/v1`, tak samo jak importer źródeł. Format, kodowanie, rozmiar, hash, deklaracje eksportów i importy pochodzą z jednej migawki bajtów. Dla Python AST zachowuje rzeczywiste argumenty, adnotacje, wartości domyślne jako tekst i deklarację wyniku. `symbol_ref` oznacza lokalizator w migawce, a importy pozostają UNRESOLVED_RUNTIME. Inne języki otrzymują opis bajtów i formatu; nie przypisujemy im niewykonanego parsowania API.

Osobne `metadata.topology.level` porządkuje abstrakcję: implementation=0, application=1, metaframe=2, z referencją do ramy. Wyższa rama definiuje odpowiedzialności niższych poziomów przez relację `defines`. To nie jest ta sama oś co źródłowe L0–L6 ani automatyczny numer głębokości katalogu lub `parent_id`.

## Osie i geometria

Źródła rozróżniają płaszczyzny INF/SEM/MAND, domeny, ziarnistość L0–L6, horyzont future/present/history, klasę dowodu, materializację i aktualność. L0 oznacza pętlę, L1 odpowiedzialności, L2 kontrakty, L3 procesy, L4 nośniki, L5 kod/AST, L6 obserwację. To przekroje dokumentacji; jeden byt może występować w kilku widokach.

`parent_id` wyznacza jedno acykliczne wnętrze nawigacyjne. Własność, `refines`, zależność, realizacja i świadectwo są odrębnymi relacjami. Graf semantyczny może zawierać cykle. Zwijanie wnętrza nie usuwa statusu UNKNOWN ani problemu krytycznej krawędzi.

Ośmiościan ścięty ma 14 ścian: 6 kwadratów i 8 sześciokątów. Profil Studio przypisuje im identity, contract, boundary, provenance, lifecycle, observability, input, output, context, knowledge, cognition, composition, routing i evolution. To nowy wersjonowany profil widoku. Istniejące porty S6/H8 Mosaic Lab wymagają jawnego adaptera; podobieństwo geometrii nie ustanawia zgodności semantycznej. Ściana może zawierać wiele kafli ról i portów. Położenie i skala opisują widok, dopóki odrębny kontrakt nie nada im innego znaczenia.

## Niezmienniki przeniesione do projektu

| Ustalenie źródłowe | Konsekwencja dla Studio |
|---|---|
| BeanSpec, kandydat, instancja i CompositionContract są odrębne | Zachować rodzaj artefaktu, wersję i źródło; opis nie staje się instancją przez zapis. |
| MosaicCell: FORM → ATTEST → OPERATE → OBSERVE → RECONCILE → DISSOLVE | Cykl jest opisywalny jako kontrakt; rozwiązanie grupy nie usuwa historii dowodów. |
| CommunicationEnvelope ma ścisły schemat | Graf Studio jest zewnętrznym opisem/payloadem lub adapterem. Nie dopisuje dowolnych pól do natywnej koperty. |
| Koperta, context frame, invocation i delivery ledger mają różne role | Broker może mieć wspólną powłokę, zachowując granice odpowiedzialności i referencje. |
| DUAL wymaga dwóch rozliczonych legs | Sam opis drugiego requestu nie stanowi wspólnego wyniku dwóch modeli. |
| REQUIRES, negacja i modalność mają różny sens | Relacje zachowują polarity, modality, scope i pochodzenie; geometria nie zrównuje odmiennych twierdzeń. |
| Wartość bez źródła lub wymaganej jednostki jest nieznana | Parametry są typowane; null oznacza UNKNOWN. Bramka UNKNOWN nie przepuszcza wartości. |
| Semantyczny PASS nie jest admission | Symulator nie nadaje prawa do efektów i nie wywołuje kodu źródeł. |
| CALLS z AST to statyczny kandydat | Indeks źródeł nie deklaruje zidentyfikowanego celu runtime; brak rozstrzygnięcia pozostaje jawny. |
| Delta wiąże baseline, affected owners, testy i falsyfikatory | Edycja tworzy wersję projektu; eksport jest kandydatem do review i integracji z istniejącym ownerem. |
| Historyczne evidence pozostaje, zmienia się stosowalność | Rewizja ramy wymaga rewalidacji zależności; nie przepisuje dawnych wyników. |

Gotowość kompozycji zależy od krytycznych warunków i relacji. Nie wynika ze średniej zielonych dzieci. Zmiana rewizji końca powoduje konieczność ponownego związania relacji. Symulacja sprawdza ograniczony, deterministyczny przepływ; pokazuje powody FALSE, UNKNOWN i konfliktu zapisów. Dowód poprawności modelu nie jest dowodem poprawności całego LION.

## Ważne rozbieżności i braki

Macierz ról wiąże ai_platform z `ae1be9ba0a966f53e83e743ce518e11549a07299`, wektor obserwacji z `0e24fd481697bf85fd5c4a4fdb93c39a757ff463`, a R3 opisuje także master `d367e47cf4f72e450cc212908b2cdfed14ceb805`. Macierz i wektor mają różne HEAD dla wszystkich dziesięciu repozytoriów. Wektor jest nieatomowy i nie jest wektorem deploymentu. Scena zachowuje te wartości osobno.

`CODE_DERIVED_ARCHITECTURE` ma `derived_only=true`, `authority_effect=NONE`, `runtime_evidence=NONE`. Dostarczony Atlas nie zawiera implementacji `cyber_lion/architecture_projection/*.py`; zawiera projekcje i odsyłacze. R3 deklaruje AS_IS_PARTIAL_TO_BE_CONDITIONAL, a checkpoint pozostawia 14 otwartych zakresów. Historyczne 18 prób dotyczy wybranych kontraktów, z jawnymi granicami T10/T16; nie domyka całej ścieżki aplikacji.

Raport 88 rekonsyliacji bez contradictions i osobny rejestr 7 contradictions odnoszą się do różnych digestów federacji. Nie wolno rozstrzygnąć sprzeczności samą liczbą wyników. Rozbieżności dokumentacji MissionIntent i ścieżek v1_4/v1_5 także zachowują własną epokę zamiast milczącej aktualizacji odsyłaczy.

Filtr semantyczny ręcznie opisuje jeden tekst; nie jest parserem dowolnego języka. SHD zwraca UNBOUND_SHAPE_NOT_NATIVE_VALIDATED z pustymi referencjami rodziców. Jego lokalne ID relacji nie zawiera source digest, więc import wymaga przestrzeni nazw źródła. Heurystyczny relevance score nie jest prawdopodobieństwem. Te prototypy dostarczają przykładów i ograniczeń; nie zastępują natywnych walidatorów.

R6 zawiera 30 węzłów i 51 zależności planu, wszystkie PROPOSAL. Atlas o!n ma 150 wpisów PROPOSED_NOT_APPLIED. Ich przypisanie do grafu edytora nie realizuje prac, migracji ani historycznych promptów. Różne schematy o!n i formaty identyfikatorów wymagają adaptera, zamiast domyślnego wczytania do jednego typu.

## Co dostarczają szablony

- `federation`: 10 repozytoriów, źródłowe 18 relacji, klikalne wnętrze ai_platform, kontrakty i wskazane luki. Dodatkowe powiązania odpowiedzialności są jawnie analitycznym projektem.
- `studio`: sam edytor jako artefakt, jego metarama i komponenty z lokalnymi deskryptorami źródeł. Hashe nie oznaczają uruchomienia ani niezależnego audytu kodu.
- `demo`: 4 s → mnożnik ×2 → 8 s oraz gałęzie TRUE/FALSE/UNKNOWN. Parametry są syntetyczne, a wynik jest symulacją do edycji i sprawdzenia.
- `blank`: pusta aplikacja z własnym wnętrzem do budowy nowego modelu.

Integracja z działającymi brokerami, natywnym admission, providerami modeli i materialnym wykonaniem pozostaje odrębnym zadaniem z wymaganym bindingiem kontraktów i nowym odczytem środowiska. Obecne Studio dostarcza narzędzie do przygotowania, sprawdzenia, wersjonowania i przekazania takiej propozycji.


## Przyrost R3 — pakiet użytkownika i atlas z 15 października 2026

Przeanalizowano nowy ZIP projektu po lokalnej poprawce PyCharm, pełny RAPORT(2).md oraz wszystkie rekordy datasetu JSON osadzonego w ATLAS(1).html. Zbiór przetworzono jako dane, bez wykonywania jego skryptów. ATLAS_PLIKOW(1).md odczytano w zakresie struktury i przykładowych kart; pełny import pochodzi z datasetu HTML, nie z deklaracji liczników raportu. Manifest wejścia i dokładne pokrycie są w reports/r3/catalog_build.json.

Dostępny dataset zawiera 2238 kart plików, 15082 deklaracje, 177 katalogów, 2495 sekcji i 15470 relacji. Większy graf natywny i 39664 relacje wymienione w raporcie nie są dołączone do HTML jako pełne rekordy; nie zostały odtworzone z samych liczników. Model obejmuje dostępne rekordy i jawne luki. Dziewięć deskryptorów federacji nie ma w tym wejściu zawartości repozytoriów.

Zdalny odczyt katalogów PycharmProjects potwierdził ai_platform, jego liczne checkouty oraz writeups i symulację pod inną nazwą. Git odmówił zdalnemu kontu odczytu ai_platform z powodu właściciela. Nie zmieniano safe.directory, właściciela ani konfiguracji. Bieżący stan index/working tree pozostaje w tym odczycie UNKNOWN; aplikacja lokalna odczytuje go przy jawnym indeksowaniu w kontekście użytkownika.
