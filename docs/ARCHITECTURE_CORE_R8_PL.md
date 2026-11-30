# Wspólny rdzeń modelowania 0!n — implementacja R8

Artefakt w 0!n łączy tożsamość, wersjonowany opis, dowody pochodzenia, interfejsy i relacje. Może reprezentować repozytorium, proces, dokument, hipotezę, plik, funkcję lub obiekt złożony z wielu źródeł. Jeden plik może zawierać wiele artefaktów; jeden artefakt może mieć implementację, kontrakt i opis w różnych plikach. Ośmiościan ścięty jest wspólną formą prezentacji czternastu ról. Dopasowanie do bryły nie dowodzi kompletności opisu ani obecności wykonawcy danej roli.

R8 rozwija działający modeler w kierunku takiego rdzenia przez konkretne, ograniczone mechanizmy. Nie utożsamia geometrii z kodem i nie ogłasza automatycznej semantycznej rekonstrukcji dowolnej aplikacji. Analiza źródeł, deklaracja architektoniczna, symulacja, edycja projektu i materialny efekt w plikach mają jawne wejścia oraz odrębne wyniki. Dzięki temu wspólny model może rosnąć bez utraty informacji o tym, skąd pochodzi każde twierdzenie.

## Cztery struktury i jedna pamięć workspace

Drzewo katalogów opisuje fizyczne położenie źródeł. Hierarchia zawierania opisuje kompozycję artefaktów. Graf relacji opisuje importy, wywołania, kontrakty, przepływy i inne związki. Graf wersji opisuje pochodzenie rewizji i commitów. Są to różne projekcje tej samej rzeczywistości. Funkcja może należeć do pliku, współtworzyć kontrakt innego komponentu i uczestniczyć w procesie przekraczającym wiele katalogów. Zmiana położenia w scenie nie przestawia funkcji w pliku, a nowy commit nie jest automatycznie nową tożsamością każdego artefaktu.

Wszystkie trwałe agregaty lokalnego workspace korzystają z `workspace/studio.sqlite3`. To wspólny silnik transakcyjny, a nie jeden płaski rekord. Poszczególne komponenty zachowują właściciela tabel i własne warunki spójności. Kod źródłowy i dokumenty pozostają w repozytorium; SQLite przechowuje modele, przypięcia, indeksy, rewizje, analizy i dzienniki. Hash wykrywa zmianę bajtów i nie zastępuje autora, znaczenia, zgody lub dowodu poprawności działania.

| Część rdzenia | Właściciel implementacji | Co utrwala lub wylicza |
|---|---|---|
| Projekty widoku | `store.py` | Rewizje projektu, edycje, archiwizacja i przywrócenie |
| Katalog architektury | `catalog_store.py`, `architecture.py`, `navigation.py` | Wersjonowane modele struktury, paginowane wnętrza i kontekst przejścia |
| Wspólne artefakty | `artifact_registry.py` | Tożsamości, rewizje, relacje, kwalifikacje, projekcje i analizy |
| Opisy i algorytmy | `knowledge.py` | Istniejący `KnowledgeStore`, wersjonowane opisy i ograniczone symulacje |
| Źródła i ich wnętrze | `source_inventory.py`, `repositories.py`, `source_workspace.py`, `source_model.py` | Statyczne odczyty plików, deklaracje, importy, kandydaci wywołań, projekcje wnętrza i plany zmian |
| Geometria struktury | `structural_geometry.py` | Metryki grafu oraz jawny profil propozycji położeń |
| Dokumentacja modelu | `documentation_model.py`, `docs/model` | Wersjonowane powiązania źródło–opis, audyt rozbieżności i ograniczone propozycje w obie strony |
| Wersje | `version_organization.py` | Odrębna historia artefaktów i lokalny graf commitów Git |
| Wykonanie i usługi | `routing_broker.py`, `control_plane.py`, `service_supervisor.py` | Routing do zarejestrowanych providerów, receipts i jawna obsługa skonfigurowanych usług |

Identyfikatory w tych strukturach są łączone odnośnikami, a nie podobieństwem nazw. Źródło zawiera ścieżkę i hash; symbol ma kwalifikowaną nazwę i zakres. Rewizja opisu wskazuje `KnowledgeStore`. Rekord może wskazywać tożsamość w rejestrze oraz jawne `contract_refs`. Odnośnik do kontraktu jest deklaracją, dopóki odpowiedni walidator nie sprawdzi wskazanego kontraktu i konsumenta. Tego sprawdzenia nie zastępuje narysowanie krawędzi.

## Położenie jako opis o jawnej podstawie

Profil `dependency_layers/v1` nadaje położeniom znaczenie wynikające z wybranego grafu. Najpierw wyznacza silnie spójne składowe, zwija cykle do węzłów DAG i oblicza warstwę jako najdłuższą ścieżkę od źródła do celu. Współrzędna X koduje tę warstwę. Y rozdziela rodziny na danej warstwie, a Z rozdziela słabo spójne komponenty. Sortowanie i obliczenia są deterministyczne dla tego samego wejścia i opcji.

Obok geometrii rdzeń podaje liczbę wejść i wyjść, różnych sąsiadów, skoki od punktu odniesienia, głębokość zawierania, uczestnictwo w cyklu i liczność SCC. Dla relacji porównuje różnicę warstw, kierunek, krotność, odległość w scenie i odchylenie od odległości proponowanej przez profil. Kąty są azymutem i elewacją w przestrzeni widoku. Przy współpołożonych punktach pozostają nieokreślone zamiast przyjmować arbitralne zero.

Wielkości te mają rozdzielone jednostki: skok grafu, warstwa, poziom zawierania, jednostka widoku i stopnie. Żadna z nich sama nie określa odległości semantycznej, fizycznego czasu, ważności ani uprawnień. Wysoki poziom abstrakcji wymaga deklaracji z identyfikatorem ramy. Siła relacji wymaga liczby, znaczenia, jednostki i źródła; brak takiej deklaracji jest `UNKNOWN`. Taki rozdział umożliwia późniejsze profile semantyczne bez pozornego dowodzenia ich samą pozycją bryły.

`analyze_layout(project, options)` nie zapisuje plików. Domyślnie zwraca pomiary i propozycję. Jawne `apply=True` tworzy kopię projektu ze zmienionymi pozycjami. Interfejs odrzuca zastosowanie wyniku, jeśli projekt zmienił się od podglądu, zachowuje chronione pozycje i przeprowadza zmianę przez mechanizm edycji widoku. Obliczenia są ograniczone do załadowanego wycinka; reprezentacja całej federacji wymaga osobnego wyboru zakresu.

## Źródło, symbol i materialna zmiana

Eksplorator plików używa roota skonfigurowanego po stronie niezależnego brokera. Żądanie z przeglądarki nie może wskazać dowolnego nowego roota. Odczyt pokazuje rzeczywiste bajty, a analiza Python korzysta z AST bez importu modułu. Funkcje, klasy, metody, importy i wywołania otrzymują lokalizatory. Markdown daje zakresy sekcji. Inne typy plików mogą być czytane jako ograniczony tekst; nie otrzymują fikcyjnej pełnej semantyki.

`source_model.project_source_reading()` przekształca taki odczyt w model wnętrza: zagnieżdżone deklaracje, porty wejścia i wyjścia, sygnaturę kontraktu, docstring, ciało i miejsca wywołań. Wybrany symbol jest priorytetem ograniczonej projekcji; wejście do niego pokazuje co najmniej jego kontrakt i ciało. Węzły nierozwiązanych wywołań i importów pozostają kandydatami, a syntetyczne fragmenty mają `deletable=false`. Relacje źródłowej projekcji mają bramki `FALSE` i nie uruchamiają wyświetlonego programu. To wizualizacja analizy statycznej, nie potwierdzony graf runtime.

Tożsamość symbolu w tej projekcji wynika z przestrzeni roota, ścieżki, kwalifikowanej nazwy i numeru wystąpienia. Wstawienie komentarza nad funkcją nie tworzy nowej tożsamości tylko dlatego, że przesunął się numer linii. Linia i SHA są lokalizatorem i przypięciem wersji. Kandydat ścieżki importu nie dowodzi odczytu pliku docelowego; jego provenance nadal wskazuje deklarację w rzeczywiście odczytanym źródle.

`SourceWorkspace` jest właścicielem odwracalnego zapisu w źródłowym root. `StudioBroker` nadal obsługuje własne kandydackie worktrees; nie przejmuje przypadkiem prawa zapisu do działającego projektu. `SourceWorkspace.plan()` obsługuje `replace_text`, `delete_file`, `delete_tree` i `delete_symbol`. Plan zawiera dokładne poprzednie hashe, zakres plików, różnicę, kopie poprzedniego stanu i ewentualne zależności od innych odczytanych plików. Wykonanie sprawdza te przypięcia, dokonuje ograniczonej zmiany i odczytuje wynik; błąd wywołuje kompensację lub jawny stan wymagający uzgodnienia.

Statyczny kandydat callera nie staje się automatycznym poleceniem jego przebudowy. Usunięcie funkcji może pozostawić niespełnioną zależność; plan ujawnia ją do przeglądu. Reindeksacja i audyt po zmianie są częścią następnego kroku, a nie fikcyjnym automatycznym zamknięciem procesu. Przywrócenie odczytuje receipt i także kontroluje bieżące bajty, żeby nie nadpisać późniejszej pracy.

Transakcja plikowa współpracuje z edytorami zapisującymi przez atomową podmianę pliku i zachowuje obce bajty wykryte w konflikcie. Nie jest uniwersalnym atomowym CAS względem dowolnego obcego procesu piszącego do wcześniej otwartego deskryptora. Taka praca wymaga zatrzymania równoległych zapisów albo silniejszej blokady środowiskowej; przypadki NTFS nie zostały tutaj wykonane. SQLite chroni dziennik i preimages, lecz nie zamienia zewnętrznego systemu plików w bazę transakcyjną.

Warstwa HTTP udostępnia odczyty przez `/api/source/info`, `roots`, `list`, `read`, `analyze`, `plans`, `receipts` oraz operacje POST `plan`, `execute`, `restore`, `analyze`. Wszystkie te operacje są trasowane do providera; możliwość wyświetlenia interfejsu nie oznacza, że działa właściwa wersja brokera. Wykonanie wymaga dokładnego `plan_id` i `plan_digest`.

## Dokumentacja z rzeczywistym konsumentem

`docs/model/architecture.index.json` jest śledzonym w Git wejściem dla modelu AI i algorytmu deterministycznego. `DocumentationModel.status()` odczytuje go, sprawdza schemat i udostępnia ograniczony indeks. `docs/model/README.md` określa sposób interpretacji źródeł; schematy i przykład funkcji opisują rzeczywiście obsługiwany profil. Samo umieszczenie zdania w README nie tworzy nowego providera.

Tabela `documentation_links` przechowuje kolejne, niepodmieniane rewizje powiązań: ścieżkę źródła i dokumentu, ich hashe, opcjonalny symbol, sygnaturę AST, lokalną obserwację HEAD, identyfikator artefaktu, deklarowane kontrakty oraz opcjonalne dokładne odwołanie do istniejącego opisu w `KnowledgeStore`. Git HEAD opisuje checkout i nie dowodzi, że odczytane pliki nie mają niezacommitowanych zmian. Hashe bajtów pozostają osobnym przypięciem.

`audit` porównuje aktualne źródła z przypięciem. Rozróżnia zmianę bajtów i sygnatury, zniknięcie symbolu lub pliku oraz nowszą rewizję opisu. Nie nadpisuje starego powiązania i nie uznaje zgodności sygnatury za dowód równoważności działania. Nowe przypięcie wymaga `expected_revision`, aby dwa procesy nie zastąpiły nawzajem swoich obserwacji.

Rzeczywisty obieg dokumentacja→kod zaczyna się od skończonej specyfikacji `lion.function-spec/v1`. W R8 obsługuje ona synchroniczną funkcję Python najwyższego poziomu i operacje liczbowe `identity`, `add`, `scale`, `affine`. Nazwy są identyfikatorami, parametry są skończonymi liczbami, a kompilator nie przyjmuje dowolnego wyrażenia. Wynikiem jest tekst propozycji i plan pełnej zamiany istniejącego pliku. Jest to profil rozszerzalny przez nowe jawne kompilatory, a nie deklaracja możliwości wykonania dowolnej idei matematycznej.

Obieg kod→dokumentacja odczytuje rzeczywistą sygnaturę AST i proponuje aktualizację `observed_signature` oraz `lineage`. Nie zmienia samodzielnie deklarowanej operacji liczbowej, ponieważ źródłowy kod może przeczyć opisowi. Swobodny esej lub hipoteza nie są po cichu zamieniane na funkcję. Obydwa kierunki zwracają `PREVIEW` i przekazują `source_plan_args` do tego samego brokera źródeł. Plik docelowy i zależne źródło są przypięte hashami sprawdzanymi przed efektem.

| Operacja dokumentacji | Wejście | Wynik i efekt |
|---|---|---|
| `status` | Brak | Odczyt indeksu i obsługiwanych profili |
| `list` | `query`, `offset`, `limit` | Paginowana lista powiązań |
| `link` | Źródło, dokument, symbol, opcjonalne refs, `expected_revision` | Nowa rewizja powiązania w SQLite |
| `audit` | Opcjonalne `id` i paginacja | Porównanie aktualnych źródeł z przypięciami |
| `history` | `id`, paginacja | Zachowane rewizje powiązania |
| `materialize-plan` | `doc_path`, opcjonalne oczekiwane hashe | Skończony JSON→Python, wyłącznie propozycja |
| `reconcile-plan` | `link_id`, opcjonalna oczekiwana rewizja | AST→proponowana obserwacja i lineage dokumentu |

Panel dokumentacji korzysta z `/api/documentation/*`, wspólnego klienta sesji Studio i przeglądu planu eksploratora. Dla źródeł Python analiza nie wykonuje obcego kodu. Pozostałe języki otrzymują jawny profil bajtowy. Ograniczenia rozmiaru, liczby powiązań, złożoności JSON i AST zabezpieczają skończony zakres analizy; nie zastępują testów funkcjonalnych.

## Wykonanie, usługi i granica autonomii

Broker pozostaje niezależnym elementem routującym. Lokalne funkcje deterministyczne i zewnętrzne CoreAPI są wystawiane jako rzeczywiste capabilities. Menu obiektu może zaproponować LPCL dopiero z konkretnego `command_id`, listy efektów i obserwowanego rejestru. Zapis programu, przejście do panelu i efekt wykonania są różnymi zdarzeniami. Gdy usługa jest niedostępna lub nie ma jej entrypointu, system pokazuje lukę zamiast dopisywać deklarację sukcesu.

`ServiceSupervisor` czyta `workspace/services.json`. Uporządkowane zależności wskazują kolejność jawnego uruchomienia ograniczonego zbioru lokalnych usług. Health jest sprawdzany przed i po jednej próbie; aktywny PID i health ograniczają przypadkowe dublowanie procesów. Konfiguracja wskazuje istniejący plik Python pod własnym root, argumenty są listą, a powłoka nie jest wykonawcą. W R8 ta funkcja nie włącza zdalnych hostów i nie uruchamia bezterminowego samonaprawiania.

Rozmowa SaaS zachowuje trwałe tury i hashe w trybie przekazania operatorowi. Jawnie oddziela przygotowanie kontekstu, oczekiwanie na odpowiedź i jej zapis. Nie opisuje ręcznego przekazania jako automatycznego połączenia z ChatGPT. Podobnie receipt źródłowy dowodzi zaobserwowanego zapisu pliku, a nie wykonania generowanego programu.

Następna ewolucja powinna rozszerzać wspólny rdzeń przez nowe profile czytania, walidatory kontraktów, generatory, adaptery i testy rzeczywistych konsumentów. Po zmianie kodu należy zidentyfikować zależne twierdzenia i dokumenty, przygotować ich aktualizacje, zweryfikować rezultat i dopiero wtedy przypiąć następną rewizję. Skończona pętla zachowująca negatywne wyniki jest tu już możliwa. Bezterminowa samotransformacja całej federacji pozostaje osobnym zadaniem wykonawczym wymagającym własnych providerów, zakresu i obserwacji.
