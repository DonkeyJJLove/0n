# Zależności i migracja: założenia, kod, dowody

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Status projektu: PROPOSED_DESIGN. Dołączony indeksator jest działającym narzędziem odczytu lokalnych źródeł. Nie wykonano migracji repozytorium ani wdrożenia; istniejący ownerzy pozostają właścicielami swoich kontraktów.

## Narzędzie do pracy z rzeczywistymi plikami

`tools/index_sources.py` używa wyłącznie biblioteki standardowej Pythona 3.10+. Czyta wskazane zakresy i zapisuje jeden raport JSON. Nie importuje ani nie wykonuje skanowanych plików, nie przenosi ich i nie kopiuje ich treści do raportu. Raport zawiera ścieżki, rozmiary, stat, SHA-256 rzeczywiście odczytanych bajtów, definicje AST, kandydatów importów i heurystycznie wydobyte linki plikowe Markdown.

Przykład w PowerShell, po rozpakowaniu pakietu:

```powershell
python .\tools\index_sources.py `
  --root "C:\Users\OPERATOR\PycharmProjects\ai_platform" `
  --include LION `
  --include cyber_lion `
  --include browser_broker `
  --include tools `
  --source-ref "local-working-tree:UNVERIFIED" `
  --output "C:\Users\OPERATOR\lion_source_index.json"
```

`--include` można powtarzać; przyjmuje ścieżki względem `--root`, z separatorem `/`. Bezwzględne ścieżki, segmenty `..` i symlinki są odrzucane lub jawnie pomijane. Korzeń ma być rzeczywistym katalogiem. Domyślny limit pliku wynosi 16 MiB; można go zmienić przez `--max-bytes`. Pliki poza rozszerzeniami `.py`, `.md`, `.json`, `.yaml`, `.yml`, `.toml` są pomijane, natomiast objęty zakresem podkatalog `LION/evidence` jest hashowany niezależnie od rozszerzenia. Pliki za duże, nieczytelne, nieobecne i zmieniające się w czasie odczytu trafiają do `gaps`. Symlinki nie są rozwijane. Stan wyjściowy jest zawsze częściowym lokalnym readbackiem względem repozytorium; kompletność wybranego zakresu jest dodatkową, odrębną informacją.

`--source-ref` jest etykietą podaną przez operatora i pozostaje `USER_SUPPLIED_UNVERIFIED`. Odwołanie zawierające hash commita nie dowodzi, że robocze pliki odpowiadają temu commitowi. Do takiego dowodu potrzebny jest odrębny odczyt Git i porównanie. AST dowodzi obecności deklaracji w odczytanym tekście; nie dowodzi wykonania importu ani wywołania funkcji. Narzędzie nie rozstrzyga import resolution, dynamic calls, prawdziwości założeń, zgodności implementacji ani tożsamości logicznej artefaktu.

`inventory_digest` wiąże uporządkowane ścieżki względne, hashe bajtów, rozmiary, zakres i jawne luki. Nie zależy od bezwzględnej lokalizacji, czasu uruchomienia, dat plików ani treści etykiety `source-ref`. Stat pozostaje poza tym digestem. Raport zawiera `inventory_digest_basis`, więc digest można niezależnie przeliczyć. Osobne definicje AST i linki są pochodnymi kandydatami, a nie kanonicznymi relacjami. Odczyt jest sekwencyjny i ma detekcję części zmian równoległych; nie stanowi atomowego snapshotu działającego systemu.

Zalecany output znajduje się poza `--root`. Istniejący plik wewnątrz root jest chroniony przed nadpisaniem, nawet jeżeli użytkownik poda go jako output. Narzędzie zapisuje wyłącznie wskazany JSON i jego chwilowy plik atomowego zapisu. Symlink wskazany jako plik output jest odrzucany.

Minimalne testy:

```text
python -m unittest discover -s tools -p test_index_sources.py -v
```

Sześć testów obejmuje odczyt AST bez wykonania kodu, dowody binarne, kandydatów linków, przenośność digestu, wykrycie zmiany bajtów, brakujący zakres, nadmierny rozmiar, zły Python, odmowę odczytu, symlinki oraz próbę wyjścia poza root i nadpisania źródła. Przykład `results/source_index_sample.json` powstał na dostępnej lokalnej kopii `analysis/repo/cyber_lion` z etykietą `local-readback:d367e47cf4f72e450cc212908b2cdfed14ceb805`; nie jest pełnym indeksem repozytorium ani potwierdzeniem stanu komputera MOON.


## Wniosek konstrukcyjny

Jednostką trwałą jest tożsamość logiczna artefaktu, a każda jego realizacja ma niezmienny digest rewizji. Wielościan jest typowanym modelem interfejsów i przestrzeni wewnętrznej. Repozytoryjna ścieżka jest adresem materializacji, nie tożsamością logiczną. Kod, dokumentacja i dowody mogą pozostać w obecnych katalogach; powłoka artefaktu spina je przez referencje. Pierwszy krok to sidecar nad istniejącym architecture_projection, nie fizyczna reorganizacja wszystkich plików.

Ważne rozróżnienie: graf relacji wyjaśnia, dlaczego obiekty tworzą całość; samo sąsiedztwo w renderingu 3D niczego nie łączy. Wiązanie ma dwa jawne końce typu (artifact_id, revision_digest, facet_id, port_id), umowę i własną tożsamość. Można je reprezentować jako artefakt relacji. Obiekty mogą być złożone niezależnie od odległości na ekranie.

## Model tożsamości i źródeł

- `artifact_id`: stabilny identyfikator pojęciowy; nie UUID wytwarzany ponownie przy każdym odczycie pliku.
- `revision_digest`: niezmienna rewizja manifestu artefaktu; zawiera referencje do danych i kontraktów, nie własny końcowy digest.
- `facet_id`, `port_id`: stabilne logiczne identyfikatory; kolejność ścian, orientacja kamery i współrzędne layoutu nie zmieniają tożsamości portów.
- `instance_id`: odrębny identyfikator uruchomienia/rezydencji. Broker, fabryka i cała aplikacja mogą mieć wspólny deskryptor, różne kontrakty capability i różne instancje.
- `source_binding`: repozytorium, exact commit/tree, względna ścieżka, mode, blob OID. Oddzielny `bytes_sha256` po odczycie bajtów; OID Git nie jest automatycznie hashem samych bajtów.
- `anchor`: symbol kwalifikowany lub sekcja/zakres dokumentu + digest treści kotwicy. Numery linii służą lokalizacji; ref/blob/digest wiążą znaczenie z konkretną wersją.
- `semantic_owner_ref`: wskazuje jednego istniejącego primary ownera; sidecar nie zostaje drugim ownerem.
- `epistemic_class`, `valid_time`, `recorded_at`, `source_vector`: projekcje odróżniają status i epokę.

Przeniesienie pliku: tożsamość logiczna zachowana, nowy locator, relacja `RELOCATED_TO` lub nowa rewizja bindingu. Zmiana semantyki: nowa rewizja. Podział A na B,C: nowe IDs B,C + `EXTRACTED_FROM` wskazujące konkretną rewizję A; stary A może stać się fasadą/kompozycją po testach równoważności. Scalanie analogicznie `COMPOSED_FROM`; nie ma arbitralnego kasowania rodziców. Automatyczne podobieństwo AST/nazwy jest kandydatem mapowania, nie dowodem zachowania tożsamości.

## Typowany graf zależności

Jeden graf może mieć wiele warstw, ale rodzaj krawędzi musi pozostać jawny. Odróżniamy kierunek znaczeniowy krawędzi od kierunku propagacji impactu. Przykładowy szkielet:

`Assumption <-FORMALIZES- Contract <-IMPLEMENTS- Symbol <-EXERCISES- TestSpec <-EXECUTES- TestRun -PRODUCES-> Evidence`

Dodatkowo `Evidence -SUPPORTS/REFUTES-> Claim`, a `Claim -ABOUT-> Contract/Symbol/Behavior`. TestSpec nie jest dowodem wyniku; TestRun wiąże faktyczne uruchomienie, parametry i środowisko; Evidence przechowuje bajty wyniku. Normatywny kontrakt, pochodzenie źródła i dowód zachowania pozostają różnymi typami węzłów.

| Relacja | Dopuszczalne końce | Znaczenie i reguła wpływu |
|---|---|---|
| `FORMALIZES` | Contract -> Assumption/Requirement | Wskazanie normatywnej przesłanki. Zmiana zakresu/znaczenia przesłanki oznacza NEEDS_REVIEW kontraktu. |
| `IMPLEMENTS` | Symbol/Module -> Contract | Implementacja zachowania. Zmiana kontraktu wymaga ponownego sprawdzenia zgodności implementacji; zmiana symbolu wymaga nowej atestacji realizacji kontraktu. |
| `EXERCISES` | TestSpec -> Contract/Symbol | Zakres sprawdzany przez test, nie potwierdzenie poprawności. Zmiana zakresu celu unieważnia zastosowanie poprzedniego wyniku do nowej rewizji. |
| `EXECUTES` | TestRun -> TestSpec | TestRun wskazuje dokładną definicję testu, testowany source vector, seed/input, toolchain i environment. |
| `PRODUCES` | TestRun/Execution -> Evidence/ArtifactRevision | Pochodzenie wyniku. Nie zmieniamy przeszłego wyniku po zmianie generatora. |
| `SUPPORTS`, `REFUTES` | Evidence -> Claim | Argument za/przeciw twierdzeniu w scope/czasie. Nie propagujemy automatycznie wartości TRUE/FALSE do wszystkich sąsiadów. |
| `ABOUT` | Claim -> Revision/Behavior/Source | Przedmiot twierdzenia; nie dowód. |
| `REQUIRES` | Consumer -> Capability/Contract | Silna zależność; niedostępność wymaganej rewizji blokuje tylko zależną ścieżkę. |
| `IMPORTS`, `CALLS`, `CONSUMES` | Code -> Code/Contract/Data | Krawędzie techniczne; statyczna analiza i obserwacja runtime mają osobne klasy dowodu. |
| `DERIVED_FROM` | Projection/GeneratedArtifact -> Inputs | Zmiana wejścia lub generatora unieważnia aktualność wyprowadzonej projekcji. |
| `CONTAINS` | Composite -> Child | Organizacja mikroświata; samo zagnieżdżenie nie dziedziczy authority ani wyniku walidacji. |
| `EXPOSES` | PublicFacet -> InternalPort | Delegacja interfejsu przez granicę kompozycji; każda zmiana mapowania wymaga nowej rewizji powłoki. |
| `CONNECTED_BY` | Endpoint -> LinkArtifact | Relacja runtime/kontraktowa dwóch portów; ważna tylko dla związanych rewizji/epoch/lease. |
| `SUPERSEDES`, `EXTRACTED_FROM`, `COMPOSED_FROM` | NewRevision -> OldRevision(s) | Lineage i migracja. Stara treść pozostaje dostępna jako historyczna. |
| `RELOCATED_TO` | Locator -> Locator | Samo przeniesienie ścieżki nie oznacza zmiany semantyki. Wymaga sprawdzenia importów, string paths i konsumentów. |
| `OWNED_BY` | Concept/Contract -> OwnerRef | Rozstrzyga odpowiedzialność; nie tworzy uprawnienia wykonawczego. |

Każda krawędź wymaga co najmniej `edge_id`, `relation_kind`, `source_revision_ref`, `target_revision_ref`, `scope`, `evidence_refs`, `epistemic_class`, `source_vector`, `invalidation_policy_ref`. Relacje istniejące fizycznie/zaobserwowane powinny mieć observation id; relacje planowane mają stan PROPOSED. Relacja nie może wskazywać wyłącznie zmiennych nazw branchy.

## Mechanizm propagacji zmiany

1. Przyjąć zmianę względem dokładnego bazowego grafu i zbioru rewizji. Rozróżnić zmienione bajty, przeniesienie, zmianę publicznego kontraktu, zmianę normatywnej przesłanki, nowe dowody, zmianę stanu instancji i zmianę samego widoku.
2. Wybrać seed impactu na podstawie rzeczywiście zmienionych pól/anchorów. Znaczeniowa równoważność opisu zaproponowana przez model musi pozostać propozycją; gdy nie jest potwierdzona, wybieramy szerszy scope review.
3. Propagować tylko po krawędziach, których predykat wrażliwości pasuje do zmiany. Przykład: rotacja kamery -> rendering; zmiana jednostki limitu facet -> kontrakt i konsumenci; nie każda zmiana pliku dotyka wszystkich symboli.
4. Używać skończonej kolejki worklist, zbioru odwiedzonych (node, revision, reason) i monotonicznego stanu wpływu w danym przebiegu. Cykliczne relacje wiedzy osiągają punkt stały; nie uruchamiają nieskończonej rekursji.
5. Wynik jest `ImpactSet` z przyczyną i ścieżką dotkniętych zależności, `RequiredChecks`, `UnresolvedBindings` i kandydatem migracji. Nie jest automatyczną modyfikacją wszystkich osiągalnych węzłów.
6. Regenerować zależne projekcje i wykonać odpowiednie testy na kandydacie. Akceptacja nowej rewizji wymaga związania wyniku z tą właśnie rewizją.

Nie trzeba unieważniać historycznego faktu „test T na rewizji R1 przeszedł”, gdy powstaje R2. Zmienia się `applicability_to(R2)=UNPROVEN/STALE`, a wynik dotyczący R1 pozostaje niezmieniony. Analogicznie uszkodzony dowód dostaje nową relację RETRACTS/INVALIDATES; nie podmieniamy jego bajtów ani historii. Sam brak dowodu nie jest dowodem fałszu; automatyczne propagowanie FALSE byłoby błędem epistemicznym.

Praktyczne stany można mieć w oddzielnych osiach:
- content: PRESENT / MISSING / CORRUPT;
- currentness: CURRENT / STALE / UNKNOWN / SUPERSEDED (zgodne z semantic_relevance);
- impact: UNAFFECTED / NEEDS_REVIEW / NEEDS_TEST / BLOCKED_DEPENDENCY;
- claim: SUPPORTED / REFUTED / CONFLICTING / UNKNOWN;
- lifecycle: zachować istniejące BeanInstance/Mosaic, nie składać ich w jeden enum.

## Cykle wiedzy a wykonanie

Graf wiedzy dopuszcza cykle, sprzężenie zwrotne i wielokrotne perspektywy. Cykl `A supports B supports A` nie produkuje niezależnego dowodu: zachować `root_ref` i śledzić wspólne korzenie. Relacje kompozycji strukturalnej muszą odróżniać zawieranie od zwykłego odnośnika, aby powłoka nie zawierała samej siebie przez zagnieżdżenie.

Plan konkretnej skończonej materializacji jest DAG zależności prac lub jawnie zdefiniowaną maszyną stanów. Iteracje procesu zostają rozwinięte do generacji `(node, generation)` z limitem kroków, kosztem i warunkiem stopu. W projekcji DAG cykl zależności w tej samej generacji jest błędem planu. Cykl komunikacyjny w brokerach wymaga hop limit/deduplikacji; nie dziedziczy semantyki cyklu uczenia.

Nie należy mówić, że cały żywy system zawsze jest DAG: long-running brokers i protokoły mają poprawne pętle; DAG dotyczy ustalonego przebiegu zależności lub jego rozwinięcia czasowego.

## LION/ vs kod vs evidence

- Założenia, standardy i projekty w `LION/` stają się źródłami Requirement/Assumption/ContractDeclaration, z rozróżnieniem normatywności, projektu i historii. Typ ustala klasyfikacja i owner, nie sam katalog.
- Implementacje w `cyber_lion`, `browser_broker`, `tools` i repozytoriach peerów dostają CodeBinding do rzeczywistych symboli, importów, callsites i kontraktów. Kod produkcyjny pozostaje kodem również wtedy, gdy pochodzi ze starej generacji.
- `LION/evidence` dostaje indeks EvidenceArtifact zachowujący oryginalne bytes, misję/generację, producenta, źródłową epokę, root_ref i klasę dowodową. Proponowana migracja to INDEX_NOT_RELOCATE. Nie przepisujemy receiptów i historycznych odnośników pod nową taksonomię.
- Projekcje i wygenerowane grafy pozostają odtwarzalne; zapis generator+source vector+parameters+digest. Trzy widoki wygenerowane z jednego źródła nie są trzema niezależnymi świadkami.
- FactoryDecision/AnalysisProposal wiąże zmianę abstrakcji z argumentem, impact setem, alternatywami i falsyfikatorem. „Suma abstrakcji” jest zestawem wersjonowanych założeń i relacji, nie pojedynczym skalarem.

## Istniejący owner i rola w nowym mechanizmie

| Owner | Potwierdzony zakres | Integracja wielościenna |
|---|---|---|
| `contracts/bean.py::BeanSpec` | Specyfikacja capability: inputs, outputs, interfaces, constraints, budgets, evidence, lineage, implementation_digest; frozen. Nie przenosi grantów. | Powłoka artefaktu referencjonuje spec_digest; ściany capability/interfejsu są projekcjami pól, nie drugimi kontraktami. |
| `contracts/bean.py::BeanInstance` | Konkretna instancja, spec/implementation/runtime_identity digests, mission, generation, evidence i osobne authority_grant_refs. | Mikroświat instancji odróżniony od definicji komórki. |
| `contracts/bean_composition.py::CompositionContract` | Wiązania Bean, capability, interface_bindings, dependency_edges, budżety i obserwowalność. | Relacje „trzymania się za ręce” wiążą porty i istniejący composition digest. Potrzebna typowana forma relacji jako sidecar/adaptacja. |
| `contracts/mosaic.py::MosaicCell` | Czasowa organizacja z etapami FORM/ATTEST/OPERATE/OBSERVE/RECONCILE/DISSOLVE i dowodami etapów. | Grupa artefaktów korzysta z tego lifecycle. Złożona aplikacja może eksponować zewnętrzne porty przez istniejącą kompozycję. |
| `contracts/communication_envelope.py` | Ścisły zamknięty zestaw pól; identity, conversation/mission/correlation/causation, payload schema/ref/digest; authority/effect NONE. | Nowy typ payloadu/sidecar na metarelacje. Nie dopisywać dowolnych pól do kanonicznej koperty. Delivery, cognitio i efekty zostają osobne. |
| `contracts/semantic_relevance.py` | SemanticAtom, EvidenceInstance(root_ref), SemanticDelta(base_graph_digest), RelevanceGraph i consumer projections. | Semantyczna warstwa przesłanek, zmian i projekcji; currentness i niezależność źródeł. Zabronione granty/runtime_admission w delcie. |
| `architecture_projection/*` | Właściciele mapowani w semantic_owners; package_07 proponuje sidecar metadrzewa i reconciliację CodeDerived/DocumentDerived. | Naturalne miejsce indeksu źródło-symbol-kontrakt-test-dowód i impact analysis. Pełne aktualne implementacje nie zostały tu odczytane; integracja pozostaje planem. |
| `sbom::artifact_identity_adapter.py` | Wcześniejszy ledger: pełny odczyt, identyfikacja rzeczywistych bajtów artefaktu. | Dostawca identity dla materializacji; nie zastępuje logical ID/spec/instance i nie nadaje authority. |

Owner map ma `BeanFactory` primary `cyber_lion/TARGET_ARCHITECTURE.md#bean-factory`; wcześniejszy ledger wskazuje, że anchor #bean-factory nie występuje w odczytanym źródle. To konkretna luka discoverability do naprawy podczas integracji, nie dowód braku kontraktów.

## Migracja przyrostowa

M0: wykorzystać istniejący census i read ledger, wybrać jedną rodzinę artefaktów; uzupełnić tylko brakujące źródła producentów/konsumentów/testów tej rodziny. Nie restartować globalnego audytu.
M1: zbudować sidecar opisujący bez przenoszenia wybrane założenie LION, jeden kontrakt, symbol implementacji, definicję testu i historyczny rezultat. Deterministyczny identyczny digest dla tego samego source vector.
M2: dodać typowane ściany/porty i dwa brokerskie endpointy jako deskryptory; golden conformance koperty i digestu. Na tym etapie nie tworzyć drugiej kolejki ani schedulera.
M3: wykazać scenariusze impactu: zmiana layoutu; zmiana dokumentu bez semantyki; zmiana kontraktu; zmiana kodu; zerwana referencja; zależność cykliczna; jeden korzeń dowodu podwójnie zacytowany.
M4: wydzielić jeden moduł za kompatybilną fasadę; utrzymać logical IDs, alias starych importów i mapę relocation. Sprawdzić wszystkich rzeczywistych konsumentów oraz dynamiczne ścieżki znalezione poza AST. Zmiana import graph bez wymiany ownera.
M5: dopiero gdy powyższe działa, przenosić lub scalać następne rodziny. Każda fala ma exact delta, testy, odczyt wyniku, rollback i checkpoint. Historyczne evidence nadal identyfikowane pod oryginalnym source bindingiem.

## Minimalne falsyfikatory mechanizmu

1. Zmiana jednego kontraktu oznacza zależne test results jako nieadekwatne do nowej rewizji, zachowując historyczne wyniki i niedotknięty moduł.
2. Cykl wiedzy kończy worklist i nie zwiększa liczby niezależnych root_ref.
3. Podział artefaktu bez przeniesienia ograniczenia na granicę części nie przechodzi walidacji kompozycji.
4. Usunięcie endpointu lub zmiana rewizji portu unieważnia stare aktywne wiązanie; brak niejawnego rebindu do „najnowszego”.
5. Przeniesienie pliku zachowuje logical ID i historyczne źródło, ale aktualizuje locator; uszkodzony import wykrywa test konsumenta.
6. Zmiana geometrii prezentacji nie nadaje nowych funkcji ani authority. Zmiana parametru, który ma znaczenie kontraktowe, tworzy nową rewizję i impact set.

## Zakres odczytu i luki

Ponownie pełny odczyt lokalnych kopii: `bean.py`, `bean_composition.py`, `mosaic.py`, `communication_envelope.py`, `semantic_relevance.py`; RAG 05/11/13/15; `on_meta/contracts.py`, `on_meta/memory.py`, `ON_MIGRATION_WAVES_R1.json`. Odczyt sekcji i ledger FULL z wcześniejszej analizy dla `ON_ARCHITEKTURA_PRODUKCYJNA_I_EWOLUCYJNE_METADRZEWO_R1.md`; lokalny digest 90329905944af6a94db98697cf53db35aa2251fbec89ef86abeb673e9a17cf29.

Repozytoryjne kontrakty lokalne wiąże wcześniejszy ledger do ai_platform HEAD d367e47cf4f72e450cc212908b2cdfed14ceb805, TREE b92133d258b6fbf2c7f1d16d992e08d2a3609a0c. Projekt package_07 ma osobną bazę PR #456 HEAD 3aaaf2e97a71193cab604d0b033e9a2f46d931cb, TREE 28d47bac687fbcd14d78957640fa5d54e13e5f7d i jest PROPOSED_NOT_APPLIED. Nie sklejać tych stanów. `semantic_owners` odczytany jako mapowanie ma własny baseline ae1be9ba0a966f53e83e743ce518e11549a07299; ścieżki mapowania nie są samodowodem bieżącego wdrożenia.

Nie odczytano tu pełnego LION/evidence ani implementacji architecture_projection; nie wolno twierdzić, że wykonano dokładną mapę wszystkich zależności lub że pokazany mechanizm jest już zintegrowany. Wynik pozwala zaprojektować i zbudować samodzielny test mechanizmu oraz wskazuje wąski zakres dalszej integracji.
