# Studio R4 — opisy, CoreAPI i niezależny broker

R4 rozszerza dotychczasowy modeler 3D o wersjonowane opisy i algorytmy, pokład sterowania, rzeczywisty kompilator LPCL 1.2 oraz niezależny broker przetwarzania. Geometria i topologia stają się wejściem kompilacji interfejsów: jawny binding portu do providera tworzy polecenie CoreAPI. Repozytoria, katalog ai_platform i nawigacja z R3.1 pozostają dostępne.

```mermaid
flowchart TD
    D["Definicje obiektów i relacji"] --> C["Kompilator CoreAPI"]
    G["Ściany, kafle i porty"] --> C
    C --> UI["Studio i wewnętrzne CLI"]
    UI --> B["Niezależny broker"]
    B --> A["Analizy deterministyczne"]
    B --> M["Adapter modeli"]
    B --> E["Provider zmiany kodu"]
    A --> R["Wyniki i receipts"]
    M --> R
    E --> R
    R --> W["Wiedza i kolejny wariant"]
    W --> D
```

Adapter rzeczywistego modelu i produkcyjny runtime są osobnymi bindingami. Domyślny provider modelowy to jawny MOCK_ONLY. Kod powstaje w ograniczonym worktree providera; nie jest automatycznie uruchamiany.

## Uruchomienie w PyCharm

Otwórz dotychczasowy projekt i uruchom `run_studio.py` istniejącym interpreterem Python 3.11 lub nowszym. Nie są potrzebne nowe pakiety pip. Domyślny adres to `http://127.0.0.1:18765`. Studio domyślnie komponuje lokalną instancję niezależnego brokera; jego interfejs i realizacja nie zależą od sceny ani paneli.

Kliknij **Pokład sterowania** na pasku. Pokład otwiera się pod sceną, bez zastępowania modelu 3D. Ma zakładki Opisy, Algorytmy, LPCL Panel, Mission Control i Core API. Wspólny pasek kontekstu pokazuje zaznaczenie i rewizję projektu.

## Broker jako osobny proces

W pierwszym terminalu PowerShell, w katalogu projektu:

```powershell
& .\.venv\Scripts\python.exe .\run_broker.py --port 18866 --workspace .\workspace-broker
```

Proces zapisze plik tokenu w swoim workspace i wypisze jego ścieżkę. Sam token nie jest wypisywany. W drugim terminalu uruchom klienta Studio:

```powershell
& .\.venv\Scripts\python.exe .\run_studio.py --broker-url http://127.0.0.1:18866 --broker-token-file .\workspace-broker\broker.token
```

Użyj ścieżki tokenu wypisanej przez uruchomiony broker, jeżeli jest inna. Zamknięcie Studio nie kończy osobnego brokera. Ctrl+C w jego terminalu kończy usługę. Własność planów i plików pozostaje po stronie workspace brokera; opisy i projekty pozostają w workspace Studio. Brak połączenia z wybranym brokerem jest błędem, bez cichego przełączenia na lokalnego wykonawcę.

## Pierwsza praca z samoopisem

1. **Nowy projekt → Studio jako artefakt**. Wejdź do wnętrza bryły Studio.
2. Wybierz „CoreAPI · wewnętrzne CLI” lub „Niezależny broker przetwarzania”. Otwórz pokład i zakładkę Opisy.
3. Użyj **Nowy dla zaznaczenia**, wpisz odpowiedzialność, cel, niezmienniki i źródła. Zapisz opis. Ponowny zapis tworzy kolejną rewizję; poprzednia pozostaje w bazie.
4. Zaznaczenie innego obiektu nie przepina rozpoczętego opisu. Wybierz „Nowy dla zaznaczenia”, aby rozpocząć opis nowego przedmiotu.
5. Źródła samoopisu wskazują faktycznie odczytane pliki i ich SHA. Referencja do pliku nie oznacza uruchomienia jego kodu.

Opis może dotyczyć również relacji. Wejścia, wyjścia, hipotezy i dowody można wpisywać po jednym na wiersz. Wpis zaczynający się od `{` albo `[` jest interpretowany jako JSON. Klasa OBSERVED jest deklaracją autora opisu; aplikacja nie tworzy niezależnej obserwacji przez zmianę etykiety.

## Konfigurowalne algorytmy

Utwórz projekt „Przepływ demo”. W Algorytmach wybierz źródło `demo:producer`, parametr `duration`, cel `demo:plan`, parametr `duration`, transformację mnożenia i współczynnik 2. Dodaj regułę do definicji i symuluj. Kandydat ma wartość 8; bieżący projekt pozostaje bez zmian. Zapis konfiguracji i wykonanie symulacji są oddzielnymi operacjami.

Obsługiwane transformacje: `scale` (factor × wartość + offset), `offset`, `clamp`, `threshold`. Warunki i dokładne reguły dostępne są w JSON. Limity: 100 reguł i 50 iteracji. Iteracje są synchroniczne: każda czyta stan poprzedniej iteracji. UNKNOWN nie jest zerem. Sprzeczni autorzy tej samej wartości tworzą konflikt. Różne jednostki wymagają jawnego `unit_conversion:{from,to}` dla transformacji scale i podanego współczynnika; program nie zgaduje przelicznika.

Wynik zachowuje kandydat, ślad, digests oraz receipt routingu. Kandydat nie jest automatycznie zapisanym projektem ani kodem wdrożonym do repozytorium.

## Katalog CoreAPI

Zakładka Core API pokazuje zarejestrowane funkcje brokera oraz polecenia wygenerowane z bieżącego dokumentu. W szablonie Studio cztery wejścia portowe są związane z analizą modelu, czasu, generacji i algorytmów. Proces generacyjny jest również obecny w metadanych samoopisu.

Aby związać własny port: **Ściany → edycja portu → Binding funkcji CoreAPI**. Podaj dokładny `provider_ref`, jego `contract_ref`, nazwę argumentu i opcjonalne argumenty domyślne. Katalog providerów w pokładzie pokazuje obowiązujące kontrakty. Polecenie wejściowe powstaje dla portu in/inout na jednej z 14 znanych ścian. Nieznany provider pozostaje NOT_BOUND.

Wywołanie wygenerowanego portu wymaga aktualnego digestu katalogu i rewizji artefaktu. Wywołanie przez relację dodatkowo sprawdza endpoint, kontrakt, wersje obu końców i bramkę. Zmiana modelu wymaga odświeżenia katalogu. Bezpośrednie polecenia providerów są osobną powierzchnią administracyjną; nie są dowodem przejścia przez konkretną relację geometryczną.

Przykład argumentów portu model.simulate w samoopisie:

```json
{"request":{"max_steps":20}}
```

Model projektu jest przekazywany przez Studio osobno. W przypadku innych providerów zachowaj ich rzeczywisty schemat: evolution.simulate oczekuje process, algorithm.simulate oczekuje config oraz project. Pusta definicja portu nie tworzy funkcji.

## Wewnętrzne CLI

Polecenia `run_core.py`: list, describe, invoke, pipeline, status i runs. Dane wejściowe są JSON na stdin. CLI nie interpretuje shell. Można korzystać z lokalnego workspace albo tego samego osobnego brokera co Studio.

```powershell
& .\.venv\Scripts\python.exe .\run_core.py status --broker-url http://127.0.0.1:18866 --broker-token-file .\workspace-broker\broker.token
```

Dla wejścia z pliku ustaw kodowanie potoku i przekaż JSON:

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content -LiteralPath .\request.json -Raw -Encoding UTF8 | & .\.venv\Scripts\python.exe .\run_core.py invoke
```

Przykładowy request do jawnie syntetycznego providera modelowego:

```json
{"operation":"model.mock","arguments":{"input":{"hypothesis":"test połączenia"}}}
```

Wynik MOCK_ONLY służy do sprawdzania routingu. Nie jest wynikiem inferencji LLM. Rzeczywisty provider modelowy wymaga świadomego podłączenia przez integratora funkcją `register_provider` z kontraktem. Żądanie JSON nie może rejestrować funkcji, importować modułu ani wskazywać dowolnego adresu sieciowego.

## Złożona analiza przez broker

W Core API rozwiń Pipeline. Każdy krok ma id, operation, arguments, opcjonalne depends_on oraz bindings. Zależność wskazuje wcześniejszy krok; binding przenosi wynik przez JSON Pointer do nazwanego argumentu następnego kroku. Broker zapisuje przebieg każdego kroku i całego procesu. Maksymalnie 50 kroków i 16 MiB wyniku zbiorczego. Błędny lub odrzucony wynik zatrzymuje zależne kroki.

Osie T,S,R,E,I,F,A,P,D należą do osobnego payloadu semantycznego. Nie są rozszerzeniem kanonicznej koperty ai_platform ani decyzją o uprawnieniach. R4 realizuje własny jawnie opisany adapter Studio. Produkcyjna federacja i rzeczywisty model pozostają NOT_BOUND, dopóki nie powstanie ich właściwe związanie.

## Warianty i kandydaci niezmienników

Filozofia 0!n ma własne omówienie w `PHILOSOPHY_0N_PL.md`. Jej praktycznym przyrostem jest provider CoreAPI `architecture.compare`, uruchamiany przez niezależny broker. Otrzymuje `base_project` (lub bieżący `project`), do 16 wariantów `{id,project}` i do 100 kryteriów. Kryteria pozostają te same dla wszystkich wariantów i mają własny `criteria_digest`; opcjonalny `expected_criteria_digest` blokuje ich nieuzgodnioną zmianę.

Kryterium `valid_model` korzysta z rzeczywistego walidatora. `public_contract_preserved` wymaga jawnego `scope.artifact_ids` i porównuje role ścian/kafli oraz typy, kierunki, jednostki, parametry i bindingi portów, pomijając położenie widoku i bieżące wartości. `parameter_gate` ocenia trójwartościową bramkę modelu. Wszystkie kryteria zachowują założenia, scope i evidence_refs.

Wynik klasyfikuje regułę jako SUPPORTED_IN_THIS_SAMPLE, FALSIFIED albo UNKNOWN. Zachowuje badane modele i kontrprzykłady. Ma status formalizacji CANDIDATE: nie ustanawia automatycznie nowego prawa architektury. Kryteria, selektor i model podlegający ocenie pozostają oddzielnymi obiektami. Przykładowe wywołanie znajduje się w `examples/variant_comparison.json`; aby porównać własne projekty, zastąp w nim pełne dokumenty wariantów.

## LPCL Panel

Załaduj przykład i skompiluj go. Panel korzysta z rzeczywistego kompilatora `compile_canonical_run` z ai_platform, przypiętego do commitu `d367e47cf4f72e450cc212908b2cdfed14ceb805`. W pakiecie jest pochodzenie, SHA oryginalnych plików i licencja Apache 2.0. Przeniesiono importy do prywatnej przestrzeni pakietu; semantyka kompilatora pozostaje źródłowa.

Wynik CANONICAL_COMPILED zawiera źródło, jego digest, ProcessIR, FleetMissionIR, kontrakty faz i ich digests. Zapis programu tworzy rewizję zachowującą dokładne źródło. Niepoprawny program daje błąd kompilacji. Kompilacja nie rejestruje i nie uruchamia misji. Preflight korzysta z pustego rejestru capability i wskazuje brak wymaganych providerów. Nie jest testem ingressu działającego Mission Control ai_platform.

## Mission Control i zmiana kodu

1. Utwórz binding lokalnego worktree. Jego korzeń i generacja są widoczne w panelu.
2. Wpisz cel, względną ścieżkę i proponowane UTF-8. Dla istniejącego pliku użyj odczytu i przypięcia SHA; puste SHA oznacza wyłącznie tworzenie nieistniejącego pliku.
3. Przygotuj dokładny plan. Przejrzyj pliki, digests, ramkę 9D i etapy.
4. Symuluj plan. Docelowe pliki nie są zmieniane.
5. Wykonaj dokładny plan. Broker sprawdzi digest, generację, preimages i zakres. Pliki trafiają wyłącznie do własnego `broker-worktrees/<binding>` po stronie brokera.
6. Obejrzyj efekt i readback. Ponowienie tego samego planu zwraca receipt poprzedniego wykonania.

Plan wielu plików jest dostępny w trybie JSON. Provider odmawia ścieżek wychodzących poza binding, chronionych nazw, niezgodnych preimages, wykrytych symlinków/reparse points/hardlinków i przekroczonych limitów. Trwały journal pozwala kompensować przerwane wykonanie. Wykryta obca zmiana, której nie można bezpiecznie cofnąć, pozostawia RECOVERY_REQUIRED.

Ten provider materializuje kod, ale go nie uruchamia. Nie jest produkcyjnym admission ai_platform ani uprawnieniem do zmiany dowolnego checkoutu. Izolacja jest granicą aplikacyjną, nie osobnym sandboxem systemu operacyjnego odpornym na złośliwego administratora hosta.

## Pamięć i wydajność

| Baza | Zawartość |
| --- | --- |
| studio.sqlite3 | Projekty, rewizje i dziennik |
| architecture.sqlite3 | Snapshoty katalogu i indeksy węzłów/relacji/tekstu |
| knowledge.sqlite3 | Opisy i algorytmy z historią |
| control.sqlite3 | Dokładne źródła LPCL i kompilacje |
| routing.sqlite3 | Przebiegi niezależnego brokera i receipts |
| broker.sqlite3 | Bindingi, plany, wykonania, journal i ledger providera plikowego |

Przy osobnym brokerze jego dwie bazy i worktrees znajdują się w workspace brokera. Własne indeksy architektury są tworzone transakcyjnie i oddzielnie dla rewizji. Starsza baza zostaje uzupełniona leniwie; nie należy jej kasować. FTS5 ma fallback na środowiska bez tego rozszerzenia.

Pomiar atlasu 20 760 węzłów / 15 470 relacji na Linux/Python 3.12: mediana pięciu ciepłych odczytów około 1,6 ms dla korzeni, 8,4 ms dla listy i 12,6 ms dla wyszukania LPCL. Pierwszy seed i indeks zajęły około 7,6 s; baza około 96,9 MB. To pomiar środowiska testowego, bez gwarancji SLA. Zachowanie indeksu każdej rewizji zwiększa koszt miejsca; R4 nie usuwa automatycznie historycznych rewizji.

## Upgrade i rollback

Zatrzymaj własny proces Studio przed zastosowaniem aktualizacji. Rozpakuj paczkę i w PowerShell uruchom `& .\APPLY_R4.ps1` dla dry-run albo `& .\APPLY_R4.ps1 -Apply`, aby wykonać najpierw kontrolę, a następnie aktualizację wskazanego projektu. Opcja `-Target` zmienia katalog docelowy. Rozpakuj ZIP R4 do osobnego katalogu. Uruchom dołączony `install_upgrade.py` najpierw bez flagi apply, wskazując dotychczasowy projekt przez `--target`. Dry-run poda zmiany i konflikty. Po poprawnym dry-run dodaj `--apply`. Installer zachowuje workspace, wyniki, .venv, .idea i niezarządzane pliki oraz tworzy kopię zmienianych bajtów. Nie nadpisuje nieznanych lokalnych zmian. Rollback korzysta z utworzonej kopii i tego samego installera.

Repozytorium i kompilacja, instalacja, uruchomienie brokera, połączenie rzeczywistego modelu, dopuszczenie produkcyjnej misji i deployment są oddzielnymi krokami. Raport testów wydania określa, które z nich faktycznie sprawdzono.
