# Studio R3: katalog, repozytoria i proces ewolucji

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R3 dodaje do edytora 3D workbench architektury. Pełny katalog plików i symboli jest przechowywany osobno od pojedynczej sceny. Można przeglądać źródła, wybrać ich poddrzewo, utworzyć edytowalny projekt 3D i zbudować opis procesu. Modelowanie korzysta z rzeczywistych adresów źródła; interpretacja roli i symulowany przebieg pozostają osobno oznaczonymi twierdzeniami.

## Pierwsze użycie

Uruchom `run_studio.py` w PyCharm. Otwórz część interfejsu dotyczącą architektury i wybierz dostarczony katalog ai_platform. Wyszukaj dokładną ścieżkę, np. `cyber_lion/architecture_projection/architecture_compiler.py`, lub rozwiń drzewo repozytorium. Karta pliku prowadzi do jego deklaracji i relacji. Źródło pokazuje commit, tree, blob, SHA-256, linię i link Git, jeżeli dostarczona obserwacja te dane ustaliła.

Wybierz zakres oraz głębokość i utwórz widok 3D. To osobny projekt `lion.polyhedral.studio/v2`, który możesz edytować dotychczasowymi formularzami. Edycja bryły, portu lub kontraktu w tej projekcji nie przepisuje automatycznie całego katalogu. Zapisz projekt głównym przyciskiem zapisu. Nakładkę katalogu edytuje się i zapisuje oddzielnie; obie operacje mają własne rewizje. Jawne scalenie widoku przenosi jego nakładki projektowe do katalogu z kontrolą oczekiwanej rewizji, zachowując źródłowe lokalizatory. Nie usuwa elementów katalogu tylko dlatego, że nie ma ich w ograniczonej scenie.

Aby przeanalizować lokalne repozytorium, wskaż korzeń `C:\Users\OPERATOR\PycharmProjects`. Odkrywanie repozytoriów pokaże znalezione lokalizacje i diagnostykę. Wybierz repozytorium, obejrzyj refs i worktrees, a następnie wybierz ref do indeksowania. Ref zostanie rozwiązany do konkretnego commita; nie następuje checkout ani zmiana bieżącej gałęzi. Gdy Git odmawia odczytu, wynik zachowuje UNKNOWN i powód.

Jeżeli repozytorium nie istnieje lokalnie, formularz pobrania przyjmuje publiczny adres `https://github.com/OWNER/REPO` oraz nowy katalog docelowy. Pobranie jest jawną operacją użytkownika. Obecna implementacja wykonuje klon bez checkoutu. Po jego zakończeniu można indeksować zapisane obiekty Git. Prywatne repozytoria, credential URL, instalowanie zależności, rekurencyjny checkout submodule i uruchamianie produktu nie należą do tej operacji.

## Cztery dokumenty o różnych zadaniach

| Dokument | Rola | Sposób interpretacji |
|---|---|---|
| `lion.architecture/v1` | Pełny katalog elementów, warstw i relacji | Obserwacje źródeł oraz jawne nakładki znaczenia |
| `lion.polyhedral.studio/v2` | Ograniczona scena i edytowalna kompozycja 3D | Projekcja katalogu albo projekt ręczny |
| `lion.evolution-process/v1` | Etapy, wejścia, wyjścia, bramki i reguły kolejnej generacji | Deklaracja procesu do lokalnej symulacji |
| `lion.evolution-simulation/v1` | Ślad wyliczenia dla modelu i założeń | Wynik `SIMULATION_ONLY`, bez wykonania modelowanego programu |

Katalog nie ma limitu 500 artefaktów sceny. Projekcja ma maksymalnie 450 wybranych węzłów i 2000 wewnętrznych relacji, dzięki czemu pozostaje zgodna z istniejącym edytorem. Jej `metadata.catalog_view` podaje liczby wybranych, pominiętych i zewnętrznych relacji oraz flagę `truncated`. Cały katalog pozostaje zachowany. Stronicowane zapytanie zwraca `items`, `total`, `offset`, `limit` i `has_more`; pojedyncza strona może mieć 1–500 pozycji.

## Kształt katalogu

```json
{
  "schema": "lion.architecture/v1",
  "catalog_id": "architecture:example",
  "name": "Przykład struktury",
  "repositories": [],
  "layers": [],
  "nodes": [],
  "relations": [],
  "processes": [],
  "sources": [],
  "coverage": {
    "status": "DECLARED",
    "runtime_observed": false
  }
}
```

`repositories` identyfikuje źródłowe repozytoria; jeden katalog może łączyć kilka repozytoriów. `nodes` zawiera między innymi repository, directory, file, class, function i method. `parent_id` tworzy acykliczne zawieranie. `layer_ids` jest wielowartościową przynależnością logiczną. `relations` zachowuje skierowane połączenia, ich kwalifikację oraz przesłankę. `processes` przechowuje jawne modele procesów. `coverage` opisuje faktyczny zakres i pominięcia.

Węzeł przechowuje `semantic.role` i `semantic.qualification`. Rola wyprowadzona automatycznie z pliku pozostaje kandydatem. Ręczna zmiana opisu tworzy nakładkę; nie dowodzi wykonania testu, kontraktu czy aktualnej instancji runtime. Etykiety autora w lokalnym dzienniku nie są podpisami tożsamości.

Schemat deklaratywny: `specs/architecture.schema.json`. Wykonywalny `architecture.validate_catalog` sprawdza wymagane kolekcje, tożsamości, odwołania do rodziców, warstw i repozytoriów, zakresy linii, końce relacji i cykle zawierania. Nie jest uniwersalnym silnikiem JSON Schema i nie potwierdza prawdy ról ani zgodności runtime.

## Źródło i miejsce w Git

Lokalizator w `node.source` ma następujące znaczenie:

| Pole | Znaczenie |
|---|---|
| `repo_id`, `path` | Repozytorium i względna ścieżka. Pusty `path` oznacza korzeń. |
| `commit`, `tree`, `blob` | Przypięte obiekty Git, jeśli ustalone dla tego źródła. |
| `sha256` | Hash odczytanych bajtów, jeśli treść została odczytana i można ją publikować. |
| `line_start`, `line_end` | Zakres od 1, odnoszący się do wskazanych bajtów. |
| `url` | Link do przypiętego commita, z zakresem linii, jeśli ustalony. |
| `local_path` | Lokalna lokalizacja. Sama obecność ścieżki nie oznacza identyczności z blobem. |
| `status`, `identity` | Kwalifikacja i powierzchnia obserwacji. |

Indeksator Git tworzy katalog konkretnego commita. Bieżący HEAD, branch, status working tree i worktrees są oddzielną obserwacją w rekordzie repozytorium. Wybranie innej gałęzi w Studio nie zmienia checkoutu użytkownika. Plik lokalny o innych bajtach nie zostaje przemianowany na zawartość bloba. Link nieustalonego local-only pozostaje `null`.

`imports`, `CALLS`, deklaracje AST i `REFERENCES_PATH` mają różne znaczenie. Relacje źródłowe w projekcji 3D mają prefiks `source:`. Dzięki temu nawet źródłowa nazwa pokrywająca się z `dataflow` nie uruchamia mechanizmu przekazywania parametrów w symulatorze Studio.

## Wbudowany model ai_platform

Wejściem jest dostarczony atlas R2 z 15 października 2026. Opisuje przypięte publiczne drzewo ai_platform oraz odrębny odczyt dysku i prototypu. Zapisane w atlasie commit `d367e47cf4f72e450cc212908b2cdfed14ceb805` i tree `b92133d258b6fbf2c7f1d16d992e08d2a3609a0c` są historyczną podstawą tego modelu. Nie są deklaracją bieżącego HEAD po uruchomieniu R3.

Źródłowy zbiór zawiera 2238 kart plików: 2203 ai_platform i 35 prototypu, 177 kart katalogów oraz 15 082 deklaracje Pythona w zagnieżdżonych rekordach kart. Dataset przeglądarki ma 15 470 relacji między kartami plików. Licznik 39 664 relacji w raporcie dotyczy większej warstwy dokumentacyjno-strukturalnej atlasu; nie wolno przedstawiać go jako liczby zaimportowanych relacji tego datasetu. Podobnie natywny graf 127 776 krawędzi jest odrębnym wynikiem Code Perception, którego końcowy wrapper manifestu pozostał otwarty po timeout. R3 nie udaje, że sam wygenerował lub zweryfikował ten pełny graf runtime.

Importer zachowuje pliki, katalogi, deklaracje, zakresy, opisy sygnatur i semantyczne kwalifikacje dostępnego wejścia. Gotowy katalog ma **20 760 węzłów i 15 470 relacji**: 11 deskryptorów repozytoriów, 177 katalogów, 2238 plików, 15 082 symbole, 2495 sekcji, 710 nazw pól i 47 konceptów ownerów. Repozytoria federacji bez zawartości w atlasie mają deskryptor z jawnym brakiem pokrycia, zamiast wymyślonego drzewa. Pominięcia i różnice zakresu są w `coverage` rzeczywiście zaimportowanego katalogu. Źródłowa liczba 25 945 kandydatów portów pozostaje licznikiem atlasu; nie oznacza utworzenia tylu aktywnych portów Studio. Wartości domyślne sygnatur, treści źródeł i wartości chronione są pominięte w przeglądarce katalogu.

Atlas podaje 59 szczegółowo opracowanych dossier. Pozostałe role są w znacznej części `SOURCE_DERIVED_DRAFT_REQUIRES_REVIEW`. Pełny katalog ścieżek i symboli umożliwia pracę nad całym obiektem; nie stanowi pełnego domknięcia znaczenia każdej funkcji i wszystkich dynamicznych konsumentów. Zachowaj tę kwalifikację przy dalszej edycji.

W atlasie 286 pozycji występuje tylko na dysku względem badanego drzewa GitHub, w tym 257 pod `bin/`. Nie oznacza to automatycznie statusu `untracked`, ponieważ poprzedni odczyt Git został zablokowany przez ownership. Instalacja runnera, źródła produktu, narzędzia efektowe i dane operacyjne mają odrębne role. Sama lokalizacja w folderze nie czyni ich jednym komponentem 0!n.

## Warstwy i relacje abstrakcji

| Oś | Przykład | Czego nie wyznacza |
|---|---|---|
| Zawieranie | repository → directory → file → symbol | Właściciela semantyki i rangi abstrakcji |
| Warstwa katalogu | kontrakty, implementacja, testy, evidence | Aktualnego stanu wykonania |
| Poziom abstrakcji Studio | `metadata.topology.level` we wspólnej ramie | Rodzica geometrycznego |
| Szczegółowość | L0–L6 | Native layers i flows LION |
| Rola w procesie | producent, konsument, weryfikator | Uprawnienia do wykonania efektu |
| Profil widoku | 14 faset, położenie, skala | Czasu, siły sprzężenia, prawdopodobieństwa |

Kontrakt producenta i kontrakt konsumenta muszą określać osobno wymagany wynik i warunek jego użycia. Relacja czasowa „po zakończeniu” nie poświadcza, że wyjście przeszło test lub admission. R2.1 nadal analizuje czas FS/SS/FF/SF i przepływ parametrów jako osobne operacje. Nowy model procesu jawnie nazywa etapy i wymagania.

## Symulacja procesu i generacji

`evolution.default_process(catalog)` przygotowuje demonstrator z odniesieniami do pasujących elementów katalogu. `validate_process(spec)` sprawdza deklarację. `simulate_process(spec, generations=3, assumptions=None)` zwraca nowy wynik i pozostawia wejściowy model bez zmian.

Etap ma identyfikator, nazwę, rodzaj, `depends_on`, czas w sekundach lub UNKNOWN, wejścia i wyjścia z typami oraz opcjonalną bramkę. `architecture_refs` wiąże krok z elementem katalogu. Źródło wartości wskazuje jawne założenie, wyjście wcześniejszego etapu, obserwację jego stanu, wartość sprzężenia z poprzedniej generacji lub literal. Nie ma tu dowolnego kodu ani eval.

Kryterium testu jest danymi scenariusza. Przy fałszywym kryterium etap weryfikacji otrzymuje `FAILED`, falsyfikowana hipoteza `FALSIFIED`, a niespełniony warunek zwykłego kroku `BLOCKED`. Nieznana potrzebna wartość pozostaje `UNKNOWN`. Obserwacja takiego stanu może być wejściem kroku oceny; nie trzeba zamieniać błędu w sukces, aby modelować dalszą reakcję.

Reguły `mutations` mają priorytet i bramkę. Najwyższy dopuszczalny priorytet wygrywa, a remisy rozstrzyga identyfikator. Nieznany warunek wyższej reguły blokuje pochopne wybranie niższej. `feedback` przenosi zadeklarowaną wartość między generacjami. Kolejna generacja jest następnym obliczeniem; nie modyfikuje repozytorium, nie uruchamia testów i nie wdraża wybranego wariantu.

Wynik zawiera status, założenia, generacje, ślad etapów, poprzedników, wyjścia, czas, deskryptory/hash wyników i diagnostykę. `effect: SIMULATION_ONLY` określa jego znaczenie. `COMPLETE` oznacza domknięcie obliczenia w zadeklarowanym modelu; nie jest dowodem zbudowania dowolnego programu. Opis wyjścia własnego typu `lion.*` pozostaje deskryptorem symulacji.

Schemat: `specs/evolution-process.schema.json`. Limity to 1–50 generacji, 200 etapów i 2000 kroków całego przebiegu; bramka ma maksymalnie 16 poziomów i 256 węzłów. Cykliczne zależności pojedynczej generacji są wykrywane; pętla rozwoju jest modelowana jawnym przejściem pomiędzy generacjami. Poprawny wynik symulacji zostaje zapisany jako lokalny przebieg z `archive_ref`; zapis nie zmienia jego kwalifikacji `SIMULATION_ONLY`. Można później odczytać ten sam ślad.

## Źródła Git i limity odczytu

`repositories.discover_repositories(root)` przegląda wybrany korzeń z ograniczeniem do 20 000 katalogów, 100 repozytoriów i głębokości 5. `inspect_repository(path)` oddziela repozytorium, refs i worktrees. `index_repository(path, ref="HEAD", include_symbols=True, max_files=10000)` czyta obiekty Git, a nie wykonuje źródła. Limit plików może wynosić 1–20 000; budżet treści to 32 MiB, pojedynczego bloba 1 MiB, a katalogu indeksowania 60 000 węzłów. Wykryte limity lub błędy parsowania są zapisywane.

Pliki chronione oraz źródła wygenerowane/vendor mogą otrzymać wyłącznie kartę metadanych. Istnienie karty nie poświadcza pełnego odczytu treści. Submodule jest osobnym wskazaniem do commita i wymaga własnej analizy, jeżeli jest dostępny. Ścieżka worktree nie jest automatycznie tożsamością nowego produktu.

`clone_repository(url, destination, branch=None)` przyjmuje obecnie publiczny HTTPS GitHub bez credential, query i fragment. Operacja nie nadpisuje istniejącej lokalizacji, ma limit czasu 120 sekund, nie checkoutuje plików, nie uruchamia hooków ani submodule i nie instaluje zależności. Brak dostępu lub timeout jest jawnym wynikiem. Nie jest to ogólny klient wszystkich transportów Git ani przepływ logowania do prywatnych repozytoriów.

## Zapis i API

Katalogi są zapisywane oddzielnie w `workspace/architecture.sqlite3` jako pełne rewizje z hashami. Zapis oczekuje numeru poprzedniej rewizji; konkurencyjna edycja daje konflikt. Przywrócenie dawnej rewizji tworzy nową rewizję kompensującą. Oryginalny snapshot i wcześniejsze wersje pozostają dostępne. Ponowne indeksowanie tego samego commita zachowuje ręczne nakładki i procesy. Inny commit ma odrębną tożsamość źródłowego katalogu. Projekty 3D nadal korzystają z dotychczasowego magazynu Studio.

| Operacja API | Znaczenie |
|---|---|
| `GET /api/architecture/catalogs` | Lista katalogów i podsumowania |
| `GET /api/architecture/query` | Stronicowane przeglądanie i filtrowanie węzłów |
| `GET /api/architecture/node` | Karta elementu, przodkowie i relacje w obu kierunkach |
| `GET /api/architecture/catalog` | Pełny dokument katalogu |
| `GET /api/architecture/export` | Eksport pełnego katalogu JSON |
| `GET /api/architecture/history` | Rewizje katalogu |
| `POST /api/architecture/view` | Nowa ograniczona projekcja Studio-v2 |
| `POST /api/architecture/import` | Import nowego katalogu; kolizja nie nadpisuje istniejącego |
| `POST /api/architecture/update` | Zapis pełnego katalogu z kontrolą oczekiwanej rewizji |
| `POST /api/architecture/restore` | Przywrócenie jako nowa rewizja |
| `POST /api/architecture/merge-view` | Jawne scalenie nakładek projektu do katalogu; bez usunięć poza widokiem i podmiany źródeł |
| `GET /api/repositories` | Odkrywanie repozytoriów we wskazanym korzeniu |
| `POST /api/repos/inspect` | Odczyt stanu jednego repozytorium |
| `POST /api/repos/index` | Indeks wskazanego ref do katalogu |
| `POST /api/repos/clone` | Jawne pobranie nowego repozytorium |
| `GET /api/evolution/default` | Zapisany proces katalogu, a przy `fresh=true` nowy demonstrator bazowy |
| `POST /api/evolution/simulate` | Czysta symulacja zadeklarowanego procesu |
| `GET /api/evolution/runs` | Historia lokalnych przebiegów katalogu |
| `GET /api/evolution/run` | Zapisany wynik wskazanego przebiegu |

Serwer pozostaje lokalny. POST używa tokenu istniejącej sesji Studio; chroni to przed przypadkowym zapisem z innego origin, nie ustanawia rozproszonej tożsamości użytkownika. Dokładny kształt żądań oraz obowiązujące limity są w implementacji serwera i walidatorów. Eksport katalogu zawiera model oraz pochodzenie; nie jest kopią całego working tree ani backupem źródeł produktu.

## Co wymaga dalszej pracy

R3 daje katalog, edytowalne projekcje, ręczne nakładki i jawny symulator. Dalsze, osobne integracje obejmują domknięcie rzeczywistych konsumentów dynamicznych, obserwacje runtime, przypięcie do live brokerów, uruchamianie autentycznych testów generowanego kodu oraz admission i efekt w federacji. Istniejący ArchitectureCompiler i właściciele LION pozostają miejscem tych integracji. Symulator nie zastępuje ich nowym źródłem authority.

Pierwszy przekrój do dopracowania w modelu: reguła formalizacji → ArchitectureFormalizationManifest → ArchitectureCompiler → test_architecture_compiler.py → świeży wynik testu → impact. Dostarczony katalog umożliwia wskazanie plików i symboli; domknięcie tej ścieżki wymaga rzeczywistych wyników w właściwym repozytorium.

Pełny prompt do kolejnego audytu i wykonania rozbudowy znajduje się w `docs/PROMPT_UPGRADE_R3_PL.md`. Rozlicza źródła, wielopoziomowy model, operacje Git, semantykę, generacje, interfejs, regresję i instalację.
