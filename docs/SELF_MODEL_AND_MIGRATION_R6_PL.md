# Modeler odczytujący własną konstrukcję — R6

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Modeler jest jednym z obiektów podlegających tej samej procedurze co plik, dokument, wynik analizy lub projektowany komponent. R6 dodaje wspólny rdzeń `lion_studio.artifact_core` i konsumenta `self_reading.py`. Konsument odczytuje źródła projektu, wiąże je z jawnie wersjonowanymi założeniami i przekazuje do rdzenia reprezentacje węzłów. Wynikiem jest zwykły dokument `lion.polyhedral.studio/v2`: można go oglądać, porównywać, opisywać i wykorzystywać w dalszej analizie tak jak inne modele.

„Stały odczyt” oznacza stabilne reguły interpretacji, jawnie nazwany przedmiot i możliwość ponownego odczytania jego zmienionych reprezentacji. Historia obserwacji pozostaje potrzebna: pozwala odtworzyć, co było wiadomo w chwili decyzji. Plik JSON modelu jest projekcją określonego odczytu. Bieżące bajty źródła, profil interpretacji, wynik eksperymentu oraz dopuszczenie do wykonania mają osobne tożsamości i zakresy.

## Co rzeczywiście wykonuje R6

Wywołanie `read_self_model(root, ...)` korzysta z istniejącego `index_repository`. W trybie `filesystem` ten indeks kieruje do `source_inventory.index_directory`, a w trybie `git` odczytuje określony commit i jego niezmienne bloby. Następnie adapter odczytuje deskryptor z wybranej podstawy źródłowej, dobiera węzły oraz ich rodziców, ponownie sprawdza SHA odczytywanych plików Python, parsuje AST, rozpoznaje deklaracje parametrów i kandydatów wywołań, tworzy obserwacje wspólnym rdzeniem oraz projektuje ograniczoną scenę.

```python
from lion_studio.self_reading import read_self_model

observation = read_self_model(
    r"C:\Users\OPERATOR\PycharmProjects\0!n",
    source_mode="filesystem",
    max_files=2000,
    max_artifacts=300,
    include_catalog=False,
)
model = observation["project"]
coverage = observation["coverage"]
composition = observation["composition_root"]
```

Wywołanie nie importuje badanego projektu, nie uruchamia `main`, nie wywołuje znalezionych funkcji i nie ładuje pluginów wymienionych w deskryptorze. Python `ast` służy do odczytu składni. Kod inicjalizacyjny, dekoratory i wyrażenia wartości domyślnych pozostają tekstem źródłowym. `inspect.signature` nadaje się do już zaufanych, jawnie zarejestrowanych providerów działającego procesu; do nieznanych plików stosowany jest odczyt AST.

Scena ma domyślnie do 300 artefaktów; parametr dopuszcza 1–450. Pełny indeks podlega własnym limitom: liczby plików, węzłów, rozmiaru pliku, łącznej liczby odczytanych bajtów i czasu przejścia. `include_catalog=True` zwraca również ten pełniejszy indeks. Ograniczenie sceny nie usuwa węzłów z indeksu. `coverage` osobno podaje pokrycie katalogu, pominięcia sceny, relacje pominięte przez selekcję i limit, liczbę sparsowanych plików oraz nierozwiązanych wywołań. Brak tożsamości w częściowym odczycie ma znaczenie `NOT_OBSERVED_IN_THIS_BOUNDED_READING_NOT_DELETION_PROOF`.

W instalacji wheel domyślny katalog `site-packages` nie jest uznawany za projekt PyCharm. Odczyt zwraca wtedy `SOURCE_ROOT_NOT_CONFIGURED` i wskazuje potrzebę jawnego katalogu źródłowego. Wzorzec deskryptora jest dostarczony jako package data i dostępny przez `default_self_descriptor()`. Sam wzorzec nie stanowi obserwacji projektu użytkownika.

## Deskryptor jako wersjonowana rama odczytu

`configs/self-model.json` zawiera schemat `lion.self-model-descriptor/v1`, logiczny `system_id`, nazwę, prefiksy źródeł, punkty wejścia, przypisania do warstw, deklaracje adapterów, osie 9D i niezmienniki. Identyczna kopia wzorca znajduje się w `src/lion_studio/data/self_model_descriptor.json`; test sprawdza ich zgodność. Deskryptor powinien być wersjonowany razem z kodem. Nie zawiera hasha własnych finalnych bajtów ani samouzgadniającego się numeru commita.

`system_id` nadaje logiczną tożsamość modelowanej aplikacji. Ten sam projekt przeniesiony do innego katalogu zachowuje tę tożsamość, jeżeli deskryptor zachowuje `system_id`. Ścieżka pliku i kwalifikowana nazwa deklaracji wyznaczają lokator podobiektu. Zmiana treści funkcji zachowuje identyfikator artefaktu. Zmiana nazwy lub przeniesienie pliku wymaga jawnego mapowania migracji, jeżeli historia ma nadal oznaczać tę samą logiczną jednostkę. Powtarzające się deklaracje tej samej nazwy dostają numer wystąpienia; zmiana kolejności takich redefinicji może zmienić ich przypisanie.

```text
identity_ref = system_id + relative_path + qualified_name_or_source_kind
artifact_id = SHA256(identity_ref)
source_sha256 = SHA256(observed_source_bytes)
content_digest = SHA256(canonical_JSON_of_object_representation)
reading_id = SHA256(object_representation + profile + sources + context)
```

Powyższe zależności opisują podział odpowiedzialności; właściwe prefiksy i formaty ustala implementacja rdzenia. `source_sha256` i `content_digest` mają różne przedmioty. Globalny digest migawki nie jest dodawany do treści pojedynczego podobiektu; pozostaje w jego kontekście pochodzenia. Dzięki temu zmiana jednego pliku może rozpocząć nową epokę odczytu, podczas gdy skrót reprezentacji niezmienionego innego pliku pozostaje ten sam.

Role ośmiościanu ściętego są stałymi adresami 14 powierzchni: identity, contract, boundary, provenance, lifecycle, observability, input, output, context, knowledge, cognition, composition, routing i evolution. Profil odczytu przypisuje do tych powierzchni konkretne wskaźniki i reguły. Wartości osi T/S/R/E/I/F/A/P/D w deskryptorze są deklaracjami metaramy. Ich zapis nie daje uprawnień wykonawczych. Przesunięcie bryły, obrót kamery ani odległość na scenie nie podpinają providera.

Tablica `adapters` jest opisem adresów Python oraz zakresów źródłowych. Odczyt `python_ref` nie powoduje `importlib.import_module`, `eval`, `exec` ani automatycznej rejestracji możliwości. Wykonywalne połączenie wymaga osobnego, jawnego bindingu CoreAPI i niezależnego brokera.

## Pierwsza stabilna kompozycja

W obecnym projekcie `run_studio.py` dodaje katalog `src` do ścieżki importu, importuje `lion_studio.server.main` i przekazuje mu argumenty uruchomienia. `server.main` parsuje konfigurację, dobiera opcjonalny adapter niezależnego brokera i konstruuje `StudioHTTPServer`. Serwer posiada `Store`; katalogi i `ControlPlane` są tworzone leniwie przy użyciu. Broker posiada własną trwałość routingu i jawny rejestr providerów. Te punkty można sprawdzić w źródłach bez uruchamiania analizowanego projektu.

| Element źródłowy | Rola w odczycie | Granica, którą zachowujemy |
| --- | --- | --- |
| `run_studio.py` | Bootstrap interfejsu PyCharm | Nie jest globalnym schedulerem federacji |
| `server.main` | Kompozycja HTTP i konfiguracji | Wybrany adres brokera ma osobny binding |
| `StudioHTTPServer` | Transport, magazyn projektu, leniwe usługi | Obsługa HTTP pozostaje adapterem |
| `ControlPlane` | Złożenie zastosowań panelu | Nie nadaje sam sobie authority ai_platform |
| `RoutingBroker` | Niezależny routing analizy i efektów | Zapis artefaktu nie rejestruje automatycznie funkcji |
| `artifact_core` | Reguły odczytu i projekcji | Nie wykonuje operacji na źródłach ani efektów |
| `self_reading` | Adapter źródeł własnej konstrukcji | Czyta bajty i AST bez importowania aplikacji |
| `artifact_evolution` | Porównanie odczytów i skończone generacje | Kandydat zmiany i materialny efekt mają różne etapy |

Lista `composition_root.entrypoints` wskazuje punkty wejścia zadeklarowane w ramie i znalezione w odczytanych źródłach. `composition_root.call_edges` zachowuje lokator pliku, SHA, zakres linii, nazwę wyrażenia i kolumnę. Relacje `calls_candidate`, `imports` i `references` są statycznymi kandydatami. Rozwiązanie nazwy `main` do deklaracji `server.main` dowodzi dopasowania składni, a nie wykonania tego wywołania.

Rozstrzygnięcie dynamicznego importu, monkey patchingu, dekoratora, refleksji, providera z rejestru, typu odbiorcy lub wywołania przez callback wymaga dodatkowej obserwacji. Parser nie dopisuje tych krawędzi jako pewnych. Nierozwiązane lub zewnętrzne wywołania pozostają policzone w pokryciu. Przypisania nazw i możliwy shadowing nie są dowiedzione przez samą nazwę. Wewnętrzne `self.method()` również zachowuje kwalifikację kandydata.

Parametry funkcji i adnotacja wyniku tworzą opisowe porty na input/output. Znane adnotacje prymitywne mogą otrzymać typ Studio, pozostałe otrzymują `any`; jednostka pozostaje nieznana, dopóki nie zostanie jawnie określona. Brak `metadata.core_api` oznacza brak wykonywalnego bindingu. Sam zgodny kształt wejścia i wyjścia nie tworzy relacji `dataflow`.

## Mapa bieżącego kodu do docelowych warstw

R6 wprowadza osobny pakiet rdzenia, a istniejące moduły zachowują swoje ścieżki importu. Poniższa mapa jest planem kolejnych kontrolowanych migracji. Obecny `server.py` i `control_plane.py` nadal łączą więcej niż jedną odpowiedzialność; deklaracja warstwy w deskryptorze nie udaje, że fizyczny podział został już wykonany.

| Aktualne źródła | Docelowa odpowiedzialność pakietu | Sposób migracji |
| --- | --- | --- |
| `artifact_core/{profiles,readers,projection,safety}.py` | `domain.artifacts` i publiczna fasada odczytu | Nowy, wydzielony rdzeń; utrzymać publiczne importy `artifact_core` |
| `model.py`, `topology.py`, część `architecture.py` | `domain.model`, `domain.topology`, `domain.relations` | Najpierw wydzielić czyste reguły i kontrakty, potem przenieść implementacje |
| `core_api.py` | `application.commands` | Katalog poleceń generowany z jawnych kontraktów i bindingów |
| `artifact_evolution.py`, `evolution.py`, `variants.py` | `application.evolution` | Uzgodnić wspólne typy odczytów, kryteriów, kandydatów i kontrprzykładów |
| `temporal.py` | `application.analysis.temporal` | Zachować istniejące jednostki, UNKNOWN i niezależne terminy |
| `knowledge.py` | `application.knowledge` oraz `infrastructure.persistence` | Oddzielić reguły opisów i algorytmów od zapytań SQLite |
| `self_reading.py`, `source_inventory.py`, `repositories.py` | `adapters.sources` | Wspólny kontrakt reprezentacji; osobny Git i filesystem |
| `importers.py`, `lpcl.py` | `adapters.formats` i `adapters.process_compilers` | Zachować własność kanonicznego kompilatora LPCL i jego źródłowe piny |
| `runtime_bridge.py` | `adapters.runtime.lion` | Jawne usługi i obserwacje LION; konfiguracja osobna od semantyki |
| `studio_broker.py` | `adapters.effects.files` | Jeden właściciel planu, zapisu, kompensacji i readbacku |
| `routing_broker.py` | `application.routing` oraz `infrastructure.transport` | Zachować niezależny proces i adapter osadzony o tym samym kontrakcie |
| `store.py`, `catalog_store.py`, `view_edits.py` | `infrastructure.persistence` | Migracje SQLite wersjonowane, zgodność odczytu starych projektów |
| `fleet.py` | `application.fleet_projection` | Rozdzielać szablon drona, obserwację workera i zadanie wykonywane |
| `server.py`, część `control_plane.py` | `presentation.http`, `application.services` | Endpointy wywołują usługi; kompozycja w jednym punkcie bootstrapu |
| `navigation.py`, `web/*` | `presentation.navigation`, `presentation.web` | Zostawić niezależność katalogu, ograniczonej sceny i projektowych nakładek |
| `seeds.py`, `configs/self-model.json` | `composition` oraz wersjonowane profile | Szablon jest kandydatem; odczyt żywych źródeł jest osobnym zastosowaniem |

Warstwa domenowa nie powinna importować HTTP, SQLite, adapterów modeli lub Git. Zastosowania przyjmują jawne interfejsy czytników, magazynów, analizatorów i efektów. Adaptery implementują te interfejsy. Composition root dobiera ich konfigurację. Te reguły wymagają testów kierunku zależności w momencie przenoszenia modułów; sama nazwa folderu ich nie wymusza.

Docelowy układ może zachować jeden dystrybuowany pakiet Python, bez tworzenia osobnego repozytorium dla każdej ściany czy funkcji:

```text
src/lion_studio/domain/          artefakty, odczyty, relacje, topologia
src/lion_studio/application/     przypadki użycia, CoreAPI, pętle generacji
src/lion_studio/adapters/        źródła, LION, modele, LPCL, efekty plikowe
src/lion_studio/infrastructure/  SQLite i transport
src/lion_studio/presentation/    HTTP, nawigacja, UI
src/lion_studio/composition/     jawne złożenie konfiguracji i providerów
configs/                        źródłowe deskryptory i profile
contracts/                      wersjonowane formaty publiczne
migrations/                     transformacje magazynów i opisów
tests/                          reguły, adaptery, zgodność, przepływy użytkowe
reports/                        datowane wyniki testów i konkretne źródłowe piny
```

## Jak z odczytu powstaje proces

Pierwszy etap identyfikuje obiekty i zakres odczytu. Drugi stosuje przypięty profil metaparametrów. Trzeci rozpoznaje kandydatów relacji i sprawdza referencje, typy, jednostki, kierunki, wersje i jawne bramki. Czwarty tworzy proces jako złożenie zaakceptowanych kontraktów, z nazwanymi wejściami, wynikami i warunkami zakończenia. Broker wybiera rzeczywistego providera dopiero na podstawie osobnego bindingu.

W Pythonie naturalnym podziałem jest czysta funkcja przekształcenia reprezentacji, niezmienny rekord odczytu, jawny rejestr czytników, usługa zastosowania oraz adapter skutku. Iteracja po odczytach jest skończona i budżetowana. Kolejka zdarzeń lub generator może dostarczać kolejne zmiany, lecz nie zastępuje reguł zatrzymania, identyfikacji generacji i zapisu rezultatu. `asyncio` organizuje oczekiwanie na niezależne operacje; nie rozstrzyga semantycznej poprawności procesu.

```text
odczyt źródeł -> luka -> kandydat -> eksperyment -> kontrprzykład lub wynik
             -> jawny plan efektu -> broker -> readback -> nowy odczyt
```

Nowa generacja musi zachować przedmiot zmiany, źródłowe piny, wersję profilu, kryteria i zakres porównania. Zmiana kryteriów rozpoczyna inny eksperyment i ma osobny digest. Zapisany kandydat nie zamyka generacji: trzeba ponownie odczytać rzeczywiście zmienione pliki. Jeżeli nowe dane są częściowe, podobiekt niewidoczny w tej próbie nie zostaje automatycznie uznany za usunięty.

## Etapy przebudowy repozytorium Git

Pierwszy etap zachowuje działającą instalację i dodaje kontrakt odczytu, nowe moduły, testy i źródłowy deskryptor. Jest to etap R6. Nie przenosi dotychczasowych plików i nie wymaga globalnego refaktoru federacji. Wyniki testów odnoszą się do konkretnego zestawu bajtów, a nie do stale przesuwanego napisu „aktualna wersja”.

Drugi etap tworzy osobny branch i worktree dla jednego uzasadnionego zakresu refaktoryzacji. Przed wyborem podstawy trzeba odczytać lokalne zmiany i HEAD. Niezacommitowane modyfikacje w katalogu PyCharm pozostają odrębnym źródłem; nie należy automatycznie stashować ich, resetować ani utożsamiać z commitem.

```powershell
git -C "C:\Users\OPERATOR\PycharmProjects\0!n" status --short
git -C "C:\Users\OPERATOR\PycharmProjects\0!n" rev-parse HEAD
```

Branch może mieć nazwę `refactor/0n-artifact-domain`; worktree powinno znajdować się obok obecnego projektu. Taki model pozwala zachować działający launcher PyCharm, a kandydat przebudowy ma własny katalog, testy i stan Git. Utworzenie worktree nie publikuje zmiany ani nie aktualizuje automatycznie produkcyjnej federacji.

Trzeci etap wydziela jedną rzeczywistą granicę, przykładowo czyste reguły z `knowledge.py` lub obsługę jednego zastosowania z `control_plane.py`. Dotychczasowy import pozostaje fasadą zgodności. Testy sprawdzają zachowanie publicznych formatów i przepływ od użytkownika do wyniku. Dopiero po przyjęciu tej delty kolejna grupa modułów otrzymuje nową lokalizację.

Czwarty etap wprowadza wersjonowane migracje trwałości i opisów. Każda migracja ma warunek wejścia, oczekiwany wynik, obsługę powtórzenia, zachowane stare dane oraz rollback lub uzasadnioną procedurę odzyskania. Importy i mapowanie tożsamości mają osobny zapis. Identyfikator artefaktu nie powinien zmieniać się przypadkowo dlatego, że przeniesiono implementację.

Piąty etap dopina rzeczywistych konsumentów: modelowanie starego LION, adaptery źródeł peerów, generowanie kontraktów i sterowanie wykonaniem przez istniejącego właściciela misji. Każde repozytorium zachowuje własny commit, stan lokalnych zmian i właściciela znaczenia. Integracja odbywa się przez jawne bindingi i testy; federacja nie jest udawanym atomowym monorepo.

Ostatni etap odczytuje nowy stan, porównuje go z kandydatem, aktualizuje dokumentację i źródłowy wektor oraz zachowuje kontrprzykłady. `reports/` przechowuje dane konkretnego odbioru. Katalogi `workspace/`, `.venv/`, lokalne tokeny i wyniki pracy pozostają trwałością instancji, a nie definicją kodu modelera. Nie należy skanować ich jako źródła publicznych kontraktów ani dołączać do paczki wydania.

## Granice dowodu

R6 pozwala zrekonstruować aplikację jako źródłowo przypięty model własnej konstrukcji. Wersjonowana rama i wspólny rdzeń zapewniają powtarzalny odczyt. Obserwacja AST nie stanowi pełnego grafu wykonania Python, test zgodności formatu nie stanowi dowodu poprawności znaczenia, a ręczny opis adaptera nie oznacza działającego połączenia z usługą. Następny etap może dodać ślady runtime i ich uzgadnianie z tym samym zbiorem tożsamości, zachowując zakres każdej obserwacji.
