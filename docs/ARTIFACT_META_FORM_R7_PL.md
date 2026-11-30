# Metaforma artefaktu 0!n — kontrakt architektoniczny R7

Wersja dokumentu: R7, 18 października 2026. Ten kontrakt określa znaczenie wspólnej reprezentacji obiektów, badań i zmian systemu. Zachowuje model projektu `lion.polyhedral.studio/v2`, publiczne funkcje dotychczasowego Studio oraz rozdział opisu, wykonania i obserwacji. Nie ustanawia nowego globalnego protokołu LION. Powiązania z konkretną implementacją R7 są zestawione w końcowej sekcji; wymagania wykraczające poza nią pozostają projektem.

## 1. Cel i pierwszeństwo ciągłości funkcji

Metaforma ma umożliwiać przejście od istniejącego lub zamierzonego przedmiotu do identyfikowalnego opisu, od opisu do sprawdzalnej kompozycji i od wyniku działania do następnego odczytu. Wartością systemu jest skuteczność całego obiegu, nie liczba deskryptorów, brył ani generacji. Rozbudowa jest poprawna dopiero wtedy, gdy zachowuje potrzebne funkcje i dane oraz daje użyteczny, mierzalny przyrost.

Priorytetem R7 jest utrzymanie istniejących zastosowań: modeli i rewizji, nawigacji, katalogów, samoopisu, symulacji, czasu, algorytmów, LPCL, routingu, kontrolowanego efektu plikowego i adapterów runtime. Zachowanie nazwy funkcji bez zachowania jej kontraktu nie jest zgodnością. Refaktor, migracja trwałości lub nowy interfejs muszą mieć dowód odczytu starych danych i przejścia reprezentatywnego przepływu użytkowego.

## 2. Obiekt, reprezentacja i stopień realizacji

Obiekt jest przedmiotem pytania lub działania w jawnej ramie. Może być rzeczą, tekstem, funkcją, procesem, relacją, ideą albo całą aplikacją. Reprezentacja jest dostępną postacią informacji o nim. Odczyt wiąże tę reprezentację z metodą, profilem i źródłami. Artefakt jest jednostką modelu posiadającą tożsamość, wersje i kontrakty. Instancja runtime jest konkretną realizacją w czasie. Projekcja wybiera informacje potrzebne w danym widoku.

Odczytany tekst idei istnieje już jako dokument; opisywana w nim aplikacja może być dopiero celem. Status odczytu tekstu nie awansuje realizacji do stanu wykonanego. Analogicznie źródło funkcji nie jest śladem wywołania, a receipt brokera nie jest niezależnym dowodem poprawności domenowej wyniku. Te rozróżnienia muszą przetrwać import, zapis, projekcję i eksport.

„Dowolny obiekt” oznacza otwartą klasę przedmiotów modelowania. Implementacja odczytuje tylko reprezentacje obsługiwane przez jawne adaptery. Niewspierany rodzaj otrzymuje rozpoznawalny brak obsługi; system nie introspektuje automatycznie arbitralnych instancji Python ani nie uruchamia ich metod w celu uzyskania opisu.

## 3. Rodzaje materiału i ich zobowiązania

| Rodzaj | Co reprezentuje | Co jest potrzebne do przyjęcia silniejszego twierdzenia |
|---|---|---|
| Idea / hipoteza | Zamierzenie albo sprawdzalna teza ze wskazanym zakresem | Falsyfikator, warunki, wyniki i jawne źródło wsparcia |
| Kod | Konkretne bajty oraz ich statyczna struktura | Test zachowania i konfiguracja wykonania, jeśli twierdzenie dotyczy działania |
| Kontrakt / metaforma | Reguły interpretacji, współpracy lub tworzenia innych opisów | Konsument, walidator, wersja i test zgodności |
| Świadectwo | Wynik obserwacji, eksperymentu lub symulacji o określonej klasie | Przedmiot, źródłowe przypięcia, metoda, zakres i korzeń pochodzenia |
| Zasób / asset | Dokument, obraz, zbiór danych, model, plik binarny lub paczka | Lokalizator, hash bajtów, format, warunki użycia i zależni konsumenci |
| Proces | Złożenie etapów, portów, bramek i warunków zakończenia | Zgodność końców; dla wykonania także provider, przebieg i readback |
| Aplikacja / agregat bazy | Zbiór części, relacji, schematów i konfiguracji we wspólnej granicy | Wersja agregatu, zależności, spójna migawka i reguły migracji |

Rodzaj jest rozszerzalną kwalifikacją, nie poziomem prawdy ani uprawnień. Jeden obiekt może mieć kilka ról, ale każde twierdzenie powinno zachować własny zakres. Równoważność treści nie scala automatycznie właścicieli ani pochodzenia.

## 4. Minimalna treść logiczna metaformy

Metaforma zachowuje: logiczną tożsamość przedmiotu; rodzaj i rolę w ramie; niezmienną rewizję treści; źródła i metodę odczytu; deklarowane kontrakty; granice; parametry i porty; relacje; stan wiedzy, aktualności i materializacji; regułę zmiany oraz odniesienia do obserwacji i analiz. Nie wszystkie pola muszą mieć znaną wartość. UNKNOWN jest pełnoprawnym wynikiem, a nie pretekstem do dopisania domyślnych faktów.

Jest to lista znaczeń, nie równoległy format JSON konkurujący z działającymi typami. W projekcji Studio używa się istniejących pól `id`, `revision`, `parent_id`, `parameters`, `tiles`, `sources`, `axes` i wersjonowanych metadanych. Bogatszy rejestr obiektów może przechowywać więcej niż ograniczona scena. Adapter musi zachować referencję do właściwej rewizji rejestru; zapis widoku nie może po cichu zastąpić całego agregatu.

Tożsamość logiczna odpowiada na pytanie „który przedmiot?”, hash treści na „jakie dane?”, rewizja na „który niezmienny zapis?”, lokalizator na „gdzie?”, wersja profilu na „według jakiej reguły?”, a `reading_id` na „który pełny odczyt?”. Zmiana położenia bryły nie zmienia przedmiotu. Zmiana bajtów może zachować jego tożsamość. Rename, split i merge wymagają jawnego uzgodnienia ciągłości; sama podobna nazwa tego nie rozstrzyga.

## 5. Topologia, hierarchia i graf wersji

Współistnieją przynajmniej cztery grafy: zawierania i odpowiedzialności; relacji semantycznych; przepływu procesu; następstwa wersji. Drzewo katalogów jest kolejną projekcją źródłową. Nie wolno utożsamiać żadnej z nich z układem XYZ. `parent_id` wyznacza jedno acykliczne wnętrze sceny; właściciel, realizacja kontraktu i uszczegółowienie są osobnymi relacjami. Graf semantyczny może mieć cykle, nawet gdy zawieranie ich zabrania.

Poziom abstrakcji wymaga nazwanej ramy i rangi. Rangi porównuje się tylko w tej samej ramie. Odległość wymaga metryki, jednostki, metody oraz źródła. Siła relacji wymaga znaczenia i podstawy. Tekst prawa dynamiki jest opisem; jego obecność nie uruchamia solvera.

Graf wersji wskazuje poprzedników, następców i przyczynę zmiany. Może pokazywać alternatywnych kandydatów, lecz nie zmienia ich w wersje wdrożone. Git commit utrwala określone drzewo bajtów, a nie całą prawdę o strukturze działania. Nazwa brancha jest ruchoma. Wektor kilku repozytoriów jest zestawem przypięć, nie dowodem atomowego commita federacji.

## 6. Czternaście ról i dziewięć osi

Sześć ról podstawowych to `identity`, `contract`, `boundary`, `provenance`, `lifecycle`, `observability`. Osiem funkcjonalnych to `input`, `output`, `context`, `knowledge`, `cognition`, `composition`, `routing`, `evolution`. Są stabilnymi adresami interfejsu. Ściana może mieć wiele kafli i portów albo nie mieć aktywnego portu. Kształt nie wymaga czternastu działających usług wewnątrz każdego obiektu.

Osie `T,S,R,E,I,F,A,P,D` opisują perspektywę semantyczną: czas, sens, relację, energię poznawczą, tożsamość, funkcję, abstrakcję, przewidywanie i decyzję–token w historycznej terminologii HMK. A oznacza abstrakcję. Znaczenie aktualnego payloadu i metoda pomiaru wymagają wersjonowanego profilu; nie należy udawać, że każda zadeklarowana wartość jest skalibrowanym pomiarem. Między 14 rolami i 9 osiami nie ma odwzorowania jeden do jednego.

Typ, schemat, kierunek, jednostka, kontrakt i binding nadają portowi konkretne znaczenie wykonawcze. Zmiana wyglądu nie nadaje capability, nie wpisuje providera do rejestru i nie dopuszcza efektu. Należy zachować istniejącą kanoniczną kopertę właściciela komunikacji; metadane 9D są osobnym payloadem lub referencją, a nie nieuzgodnionymi dodatkowymi polami tego kontraktu.

## 7. Relacja i komunikacja jako obiekty

Relacja zachowuje końce, predykat, kierunek, modalność, polaryzację, kontrakt, zakres, rewizje oraz świadectwa. „Może wymagać” nie przechodzi bez uzasadnienia w „wymaga”. Statyczny kandydat wywołania nie staje się przepływem danych. Wykonywalny przepływ potrzebuje konkretnych portów, zgodnych parametrów, bramki i jawnego przekroczenia granicy przez właściwą delegację.

Komunikat zachowuje tożsamość, nadawcę, odbiorców, korelację, przyczynowość, przypięcie payloadu i kwalifikację wyniku. Treść komunikatu nie staje się poleceniem systemowym tylko dlatego, że zawiera imperatyw. Dostarczenie, przetworzenie, materialny skutek i obserwowane ukończenie mają odrębne zdarzenia. Utrata odpowiedzi po możliwym efekcie wymaga uzgodnienia rzeczywistego stanu. Bezpieczne ponowienie może korzystać ze sprawdzonego kontraktu idempotencji providera; sam klucz nie dowodzi ani wykonania, ani deduplikacji.

Relacje też mogą mieć opisy i rewizje. Ogólny związek „test podważa relację realizacji” wymaga reifikacji wskazanego twierdzenia lub adaptera metarelacji. Endpoint modelu v2 nie jest dowolnym endpointem do krawędzi. Nie należy deklarować uniwersalnego rachunku metarelacji bez implementacji jego referencji i walidacji.

## 8. Dwie drogi ustanowienia artefaktu

W rekonstrukcji istniejący adapter odczytuje reprezentację; profil przypisuje wartości do parametrów i ról; obserwacja zachowuje pochodzenie; projekcja tworzy poprawny model. Automat wykonuje jawną regułę. Klasyfikacja zaproponowana przez model pozostaje hipotezą, dopóki osobny wynik jej nie wesprze. `READ` znaczy odczyt, a nie prawdę semantyczną. Wartości 0, false i pusty tekst mogą być poprawnie odczytane; null, brak i błąd typu wymagają rozróżnienia.

W tworzeniu zamierzonym potrzeba i odczytany stan uzasadniają lukę; luka prowadzi do reuse lub specyfikacji kandydata; kandydat otrzymuje kontrakt, testy i falsyfikator; materializacja tworzy rzeczywiste dane lub kod; nowy odczyt porównuje realizację z zamiarem. `BeanSpec`, `BeanCandidate`, `BeanInstance`, `CompositionContract` i Mosaic oznaczają określone role tej ścieżki, nie synonimy dowolnego węzła sceny.

Kontrolny przykład musi obejmować dokument zamierzonej aplikacji i istniejący kod. System powinien odczytać oba, zachować odmienny stopień realizacji, wskazać rozbieżność oraz przygotować sprawdzalną deltę. Nie wolno zgłosić nowej aplikacji jako uruchomionej tylko dlatego, że powstał jej deskryptor.

## 9. Artefakty definiujące inne artefakty i siebie

Profil, kontrakt, reguła kompozycji i sam modeler mogą być artefaktami. Rekord definicji powinien wskazywać, które wersje reguł definiują, realizują lub walidują określoną rodzinę obiektów. Takie odniesienie umożliwia analizę wpływu: zmiana profilu może unieważnić pochodne analizy mimo niezmienionej treści źródłowej. Nie zamienia tekstu definicji w kod wykonywany przez `eval`.

Samoodczyt używa tego samego rdzenia co inne źródła. Autodefinicja jest wersjonowaną ramą opisu własnej konstrukcji; nie jest bezbłędnym samozatwierdzeniem. Aktualizacja czytnika, selektora lub kryterium stanowi osobny eksperyment. Stare wyniki zachowują pierwotne kryteria i metodę; nowe porównanie nie przepisuje historii.

Nie konstruuje się manifestu zawierającego hash własnych finalnych bajtów ani nieskończonego łańcucha commitów, z których każdy dopisuje poprzedni identyfikator do samego siebie. Zewnętrzna referencja lub rozdzielony rekord wyniku wiąże gotowy obiekt po jego utrwaleniu. Samoodniesienie logiczne może wskazywać stabilną tożsamość, a powiązanie konkretnej rewizji powstaje w skończonym kroku.

## 10. Wspólna baza jako agregat systemu

Wspólna baza obejmuje obiekty i rewizje, relacje, źródła, odczyty, analizy, projekty, procesy, plany, receipts i konfiguracje potrzebne do ich odtworzenia. Nie jest katalogiem samych plików kodu. Aplikacja może odpytać agregat jako całość: jakie części i funkcje zawiera, która wersja ich opisu obowiązuje, co jest nieznane i które wyniki utraciły aktualność.

Jedno miejsce trwałości jest decyzją implementacyjną R7, a nie nakazem scalenia wszystkich ownerów federacji. Poszczególne magazyny zachowują własne tabele, kontrakty i semantykę zdarzeń. Łańcucha receipts nie zastępuje się nowym łańcuchem zbiorczym. Rejestr pełnego katalogu nie dziedziczy limitu 500 obiektów sceny; pojedynczy widok pozostaje ograniczony i raportuje pokrycie. Model v2 ma limit 500 artefaktów, natomiast wybrane projekcje katalogu lub rejestru R7 ograniczają scenę do 450; żaden z tych limitów nie jest limitem całej bazy.

Wersja agregatu wiąże dokładne rewizje części i relacji, wersję schematu bazy, migracje, profile, konfigurację oraz zasoby. To logiczny korzeń spójnej migawki lub eksportu, nie hash dowolnie skopiowanego pliku aktywnej SQLite. Migawka musi uwzględnić transakcje i WAL. Indeks wyszukiwania jest odtwarzalną projekcją; oryginalne odczyty, wyniki negatywne i receipts zachowują własne pochodzenie.

## 11. Git jako źródło i historia ewolucji

Git wersjonuje kod, kontrakty, schematy, migracje i jawne eksporty konfiguracji. Można także wersjonować manifest agregatu wskazujący niezmienne snapshoty danych i zasobów. Aktywnych baz, WAL, tokenów, środowiska Pythona oraz prywatnych wyników nie należy automatycznie traktować jako źródeł dystrybucji. Duży zasób może pozostać poza Git z przypiętym hashem i procedurą pozyskania.

Import Git zachowuje repozytorium, dokładny commit, tree, ścieżkę, mode i obiekt. Adapter musi rozróżnić SHA-1 i SHA-256 zamiast na stałe zakładać długość 40 znaków. Planowany plik lub commit ma status kandydata, dopóki nie utrwalono rzeczywistych bajtów. Sam kandydacki commit nie dowodzi merge ani wdrożenia.

W bazie można utrwalić związki wersji obiektów z commitami i snapshotami, umożliwiające zapytanie „co zmieniło się w całym systemie?”. Te związki nie zastępują Git ani nie czynią runtime stanem atomowo wersjonowanym razem ze wszystkimi repozytoriami. Każde przejście ma własny dowód.

## 12. Jakość całego systemu i porównywanie kandydatów

Ocena zaczyna się od nienegocjowalnych warunków: zachowanie istniejących danych i kontraktów, brak niejawnego rozszerzenia efektu, odtwarzalność i poprawny readback. Kandydat naruszający taki warunek nie rekompensuje go większą liczbą funkcji. Wśród dopuszczalnych kandydatów porównuje się użyteczność, trafność odczytu i relacji, pokrycie, koszty, czas, zasoby, interoperacyjność oraz zdolność odzyskania po awarii.

Miary wymagają jednostki, metody, zbioru przypadków i źródła wyniku. Precyzję/pełność rekonstrukcji mierzy się na oznaczonych przykładach; p50/p95 czasu na powtarzanych próbach w opisanym środowisku; zachowanie funkcji przez testy kontraktów i przepływy użytkowe; koszt przez zaobserwowane wywołania i budżet. Metryka „mniej kodu” nie oznacza automatycznie mniej odpowiedzialności lub lepszej architektury.

Domyślnie stosuje się bramki poprawności i zestawienie kompromisów, a nie jedną arbitralną ocenę. Front Pareto może ujawnić, że kandydat jest szybszy, ale droższy w migracji. Jeżeli potrzebny jest wynik ważony, wagi i normalizację ustala się przed eksperymentem jako decyzję, z analizą wrażliwości. UNKNOWN nie jest zerem wyniku; kryterium krytyczne nieznane może zatrzymać wybór.

## 13. Skończona ewolucja i self-spawn

Samoprzekształcenie ma następującą przyczynowość: przypięty odczyt, luka, kandydat, ocena, dokładny plan, kontrolowany efekt, readback, uzgodnienie i nowa generacja. Zmiana aktualnej aplikacji wymaga co najmniej izolowanego kandydata, zachowania funkcji i danych, testu powrotu oraz własnego odczytu nowych źródeł. Wydzielony worktree pozwala badać następnik bez podmiany działającej instancji.

Należy odróżnić utworzenie opisu potomka, nową rewizję kandydata, fork źródeł i rzeczywiste uruchomienie procesu. Self-spawn w znaczeniu wykonawczym wymaga zarejestrowanego providera. Potomek ma nową tożsamość instancji, referencję do rodzica, przypiętą podstawę, jawny zakres efektu, budżet, limit głębokości, limit całkowitej liczby potomków, warunek zatrzymania i sposób obserwacji. Zakres rodzica jest górną granicą proponowanego zakresu potomka, nie automatycznie przeniesionym prawem wykonania. Start i efekty wymagają właściwego runtime bindingu; credentials i dopuszczenie nie są dziedziczone przez samą relację rodzic–potomek. Potomek nie zwiększa sobie limitów przez ponowne uruchomienie tego samego promptu.

Budżety rodzica i potomków rozlicza się wspólnie. Przerwanie rodzica uruchamia określoną politykę zatrzymania lub kontrolowanego przekazania postępu. Brak providera daje wykonalny projekt i nazwaną lukę; nie wolno wypełnić raportu fikcyjnym PID. Implementacja ograniczonego self-spawn nie dowodzi nieograniczonej fabryki ani prawa do wdrożenia własnego control plane.

## 14. Odbiór i źródła normatywne

Odbiór obejmuje rozpoznanie zastanego obiektu i opis zamierzenia, trwałość rewizji i relacji, analizę przypiętą do właściwej rewizji, projekcję dużego agregatu do ograniczonej sceny, odczyt dawnych projektów, kontrolny kontrprzykład oraz powrót po błędzie migracji i wykonania. Operator powinien przejść od obiektu przez źródło i kontrakt do wyniku analizy, a po zmianie rozpoznać starą i nową wersję. Sam raport walidacji formatu nie zamyka tego odbioru.

Podstawą istniejących reguł są `STUDIO_CONTRACT.md`, `docs/ARTIFACTIZATION_AND_EVOLUTION_R6_PL.md`, `docs/SELF_MODEL_AND_MIGRATION_R6_PL.md`, `docs/PHILOSOPHY_0N_PL.md`, `docs/R4_SOURCE_ANALYSIS_PL.md` oraz odpowiadający im kod. Historyczne `project_sources` Factory, Semantic Language, Provenance, Authority i Evolution zachowują własny cutoff 4 października 2026. Materiał `docs/legacy-lion/ON_ARCHITEKTURA_EWOLUCYJNA_PROJEKT_R1_PAKIET/` jest źródłowo związanym projektem z 14 października, nie dowodem wdrożenia niniejszego R7.

Szczególnie istotne są sekcje 1.1, 3.1, 4–4.2, 5.3–6.1 i 8 historycznego `ON_ARCHITEKTURA_PRODUKCYJNA_I_EWOLUCYJNE_METADRZEWO_R1.md`. Jego JSON Schema nie egzekwuje wszystkich reguł prozy, m.in. poprawnych referencji końców i warunków przyszłego widoku; wymaga to walidacji semantycznej u rzeczywistego konsumenta. Konkretną procedurę prac, eksperymentów i odbioru definiuje jeden dokument `PROMPT_BADAWCZO_WYKONAWCZY_0N_R7_PL.md`.

## 15. Powiązanie z implementacją R7

Bazą przyrostu jest odczytana paczka `0!n.zip`, SHA-256 `e18185d976252c1e05f9d41e8f56a7f0843d67b63e0339166d600e14a7c1e06e`. Jej kod identyfikował wydanie 0.6.0, podczas gdy zastany `MANIFEST.json` nadal podawał 0.4.0. Dlatego baseline instalacji musi opierać się na rzeczywistych bajtach wejścia, nie na tym nieaktualnym numerze manifestu. To rozbieżność metadanych źródła, a nie dowód zmiany funkcji.

| Mechanizm i rzeczywisty punkt wejścia | Zakres obecnego R7 | Granica znaczenia |
|---|---|---|
| `workspace_db.database_path`, `connect_workspace`, `migration_status` | Wspólny `workspace/studio.sqlite3`; transakcyjny jednorazowy import sześciu dawnych baz do trwałości siedmiu dotychczasowych magazynów; zachowane oryginały i odbudowane indeksy | Jedno miejsce trwałości tej instancji, nie scalenie ownerów federacji |
| `artifact_registry.ArtifactRegistry` | Rejestr tożsamości, rewizji, relacji, źródłowych członkostw i analiz, niezależny od limitu sceny | Zaobserwowana reprezentacja lub ręczna deklaracja nie staje się samoczynnie prawdą semantyczną |
| `ArtifactRegistry.sync`, `query`, `get`, `history`, `neighbors` | Odczyt utrwalonych projektów, pełnych indeksów katalogu, głów odczytów i wiedzy; wyszukiwanie, historia i sąsiedztwo | `sync` nie ponawia obserwacji zewnętrznego repozytorium, urządzenia ani runtime |
| `ArtifactRegistry.analyze`, `analyses` | Deterministyczne analizy `structure`, `impact`, `provenance`, przypięte do badanych rewizji i odniesień | `impact` jest ograniczonym sąsiedztwem z jawnym ucięciem, a nie pełnym przyczynowym modelem skutków; `provenance` nie rewaliduje źródeł |
| `ArtifactRegistry.project`, `merge_view` | Scena v2 do 450 obiektów, 14 ról, znane parametry i porty; jawne atomowe scalenie przypiętych edycji semantycznych oraz oddzielna historia układu, w tym obrotu `metadata.view_rotation` | Źródłowy binding CoreAPI na kaflu i porcie pozostaje referencją `registry_source_core_api`; relacje `registry:` są opisowe; zmiana widoku nie przepisuje źródeł |
| `self_workspace.SelfWorkspace.ensure`, `refresh`, `set_default`, `info` | Pierwsza własna przestrzeń źródłowa, zapisany wybór projektu startowego, jawny nowy odczyt katalogu i podgląd w 3D | Odświeżenie nie nadpisuje projektu operatora, nie zmienia plików i nie uruchamia następnej aplikacji |
| `foundations.ensure_foundations` i `configs/artifact-metaform.json` | Deklarowane rekordy aplikacji, metaformy, profili, bazy, reguł analizy i procesu rozwoju wraz z relacjami `defines` | Definicje są źródłowo przypiętym fundamentem, nie wykonywalnym kodem; seed nie nadpisuje już utworzonych lub wycofanych rekordów |
| `spawn.prepare_candidate` | Przygotowanie kopii odczytanych plików UTF-8, manifestu SHA i kandydackiego bindingu przez istniejący broker efektów z readbackiem | PREPARED oznacza zapis we własnym sandboxie; nie oznacza generacji nowego kodu, startu procesu ani kompletnej uruchamialnej dystrybucji |
| `version_organization.VersionOrganization.observe_git`, `get`, `project` | Ograniczona obserwacja lokalnych refs, commitów i rodziców, historia rewizji wybranego artefaktu oraz osobny widok grafu Git | Git dotyczy korzenia uruchomionego Studio; wybranie innego artefaktu nie dowodzi, że lokalne commity są historią jego zewnętrznej implementacji |

`SelfWorkspace.refresh` zachowuje pełny statyczny graf kandydatów wywołań `composition_root.call_edges` w niezmiennej migawce katalogu pod `metadata.self_reading_composition_root`. Scena przechowuje w `metadata.self_reading.composition_root` punkty wejścia, adaptery i pozostały opis, lecz zamiast rozbudowanej listy krawędzi zawiera `call_edge_count` oraz `call_edges_ref`: `catalog_id`, `revision`, wskaźnik `/metadata/self_reading_composition_root/call_edges` i `sha256` listy. Dzięki temu scena i polecenia algorytmów mieszczą się w swoim budżecie JSON bez utraty pełnego grafu. Konkretną przypiętą migawkę odczytuje `catalog_store.CatalogStore.get(catalog_id, revision)` lub HTTP `/api/architecture/catalog?catalog_id=…&revision=…`. Odczyt weryfikuje digest całego katalogu; po wskazanym polu należy dodatkowo sprawdzić hash listy. Pominięcie `revision` wybiera bieżącą głowę zamiast historycznego przypięcia. Kwalifikacja `FULL_STATIC_CANDIDATES_IN_PINNED_CATALOG_NOT_RUNTIME_TRACE` odróżnia te kandydackie związki statyczne od zaobserwowanego przebiegu wykonania.

Automatyczny `sync` obejmuje artefakty i relacje zapisanych projektów, węzły i relacje pełnych indeksów katalogowych, przyjęte głowy odczytów `reading_heads` oraz rekordy wiedzy typu opis i algorytm. Programy LPCL, brokerowe bindings/plans/runs oraz routingowe runs/meta i receipts korzystają z tej samej `studio.sqlite3` i pozostają dostępne we właściwych dotychczasowych panelach, lecz nie otrzymują jeszcze automatycznie tożsamości ani źródłowych członkostw rejestru. Można opisać je ręcznie przez `put` z `sources`; taki zapis nie ustanawia automatycznego odświeżania ze źródła. Wspólny plik bazy nie jest zatem dowodem artefaktyzacji wszystkich trwałych rekordów. Ich adaptery pozostają konkretnym dalszym zakresem implementacji.

Rejestr rozdziela `scope` AS_IS/CANDIDATE/TARGET, `stability` UNKNOWN/DRAFT/STABLE/DEPRECATED, `modality` UNKNOWN/DECLARED/OBSERVED/HYPOTHESIS/SUPPORTED/FALSIFIED oraz cykl ACTIVE/TOMBSTONE/SUPERSEDED. Nie są to kolejne stopnie jednej drabiny gotowości. Ręczne ustawienie wartości nie wykonuje obserwacji. Źródłowe członkostwo w katalogu i bieżący semantyczny rekord artefaktu mogą mieć oddzielne historie; brak w aktualnie synchronizowanej ramie nie stanowi dowodu usunięcia obiektu u źródła. Analizy mają przypięcia do obiektów, relacji i ram źródłowych. Unieważnienie jest konserwatywne: zmiana ramy może dać STALE także wtedy, gdy ręcznie utrzymana rewizja semantyczna obiektu pozostała bez zmiany. CURRENT oznacza zgodność przypięć w tej bazie, nie świeżą obserwację zewnętrznego świata.

Rejestr został sprawdzony przez 26 testów `tests/test_studio_artifact_registry.py`, obejmujących m.in. pełny indeks katalogu i szybkie powtórzenie, ochronę ręcznej własności opisu, źródłowe przypięcia i brak automatycznego wskrzeszania, unieważnienie analizy po nowej relacji lub dziecku, rollback uszkodzonej ramy, zachowanie portów bez aktywacji providera oraz odrzucenie całego scalenia widoku przy jednym nieaktualnym przypięciu. Na izolowanej kopii rzeczywistych danych sprawdzono adresowalność wszystkich 49 398 członkostw katalogowych i wybrane pełne payloady. Taki odbiór potwierdza zakres badanego rejestru; nie dowodzi pełnej semantyki wszystkich tych obiektów.

HTTP udostępnia operacje pod `/api/registry/`: odczyt `summary`, `query`, `get`, `history`, `analyses`, `neighbors`, `workspace`, `versions`; zapis i jawne czynności `put`, `link`, `analyze`, `project`, `sync`, `merge-view`, `projection.remove`, `self-refresh`, `default-project`, `git-observe`, `versions-project`, `spawn`. Adapter `server.Handler.registry_get` / `registry_post` zachowuje walidację i routing. Przygotowanie kandydata przechodzi jako `studio.spawn.prepare` przez broker; endpoint nie wykonuje dowolnego importu wskazanego przez klienta.

Obsługa wspólnej trwałości została sprawdzona przez `tests/test_studio_workspace_db.py`: migrację wszystkich dotychczasowych magazynów, WAL, kolizję, rollback, powtórzenie, zmianę starej bazy po imporcie, FTS, restart i konkurencyjne otwarcie. Odbiór na izolowanej kopii przekazanego workspace porównał zawartość 17 tabel trwałych, historie projektów i katalogów oraz potwierdził niezmienność dawnych plików baz/WAL. To dowód migracji badanego zestawu danych, nie uniwersalny dowód dla dowolnej uszkodzonej bazy.

Przygotowanie kandydata aplikacji używa `spawn.prepare_candidate` i istniejącego `StudioBroker`, a nie dowolnego zapisu do bieżącego checkoutu. Rzeczywisty skutek obejmuje odczytane pliki UTF-8 i manifest ich hashy w katalogu należącym do brokera. Wynik zachowuje `activation=NOT_REQUESTED`, `code_generated=False`, pokrycie i `runnable_distribution_claimed=False`. Zasób binarny, np. katalog `.json.gz`, nie jest automatycznie kopiowany przez provider tekstowy. Brakujący zasób jest ograniczeniem paczki; przed twierdzeniem o uruchamialnym następcy potrzebny jest właściwy transport zasobów i osobny test uruchomienia. Odbiór `tests/test_studio_spawn.py` obejmuje 16 prób: dokładny odczyt zwrotny, ponowienie i restart bez nowego planu, wznowienie po przerwaniu, limity, odmowę dowolnego źródła lub callbacku, linki, zmianę kandydata, manipulację manifestem i konkurencyjne żądania. Próba na rzeczywistych źródłach również raportuje pominięty zasób binarny. Wynik tych prób uzasadnia przygotowanie kandydata tekstowego, nie uruchomienie nowej instancji.

Ogólny agregat wersji wszystkich danych federacji, pełna semantyczna ocena dowolnej idei, wykonawczy spawn potomnych procesów i automatyczna migracja starego LION pozostają szerszymi wymaganiami. Bieżące źródła i raport odbioru wydania rozstrzygają węższe przyrosty; nazwy definicji lub metadana `self_spawn` same nie poświadczają uruchomienia potomka.
