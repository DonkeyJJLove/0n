# Ewolucja projektu i potwierdzanie skutków

W Studio można przeprowadzić eksperyment na modelu procesu, przygotować zmianę źródeł i sprawdzić wdrożoną wersję. Każdy z tych etapów ma własne wejście i wynik. Przy analizie zachowaj identyfikator eksperymentu lub misji i wskaż, z którego etapu pochodzi obserwacja.

| Operacja | Wejście | Co można sprawdzić w wyniku |
| --- | --- | --- |
| Wpływ zmiany na zależności | Węzeł i skierowane relacje w `DependencyGraph` | `impact` oznacza osiągalne węzły jako `needs_revalidation`. Kierunek krawędzi wyznacza zakres. Autor grafu dostarcza relacje. [Implementacja](../../src/lion_polyhedral/evolution.py) |
| Symulacja generacji procesu | Specyfikacja etapów, liczba generacji i założenia | `simulate_process` zapisuje wejścia, zdarzenia i wybraną mutację. Wynik ma efekt `SIMULATION_ONLY`. [Implementacja](../../src/lion_studio/evolution.py) · [Testy](../../tests/test_studio_evolution.py) |
| Ewolucja artefaktów | Projekt, kandydaci i odczyty zadeklarowane dla eksperymentu | `evolve` zwraca projekcję kolejnych generacji. Plan wiąże kandydata z bazą. Niezgodny odczyt można rozpoznać po `READBACK_MISMATCH`. [Implementacja](../../src/lion_studio/artifact_evolution.py) · [Testy](../../tests/test_studio_artifact_evolution.py) |
| Zapis zmiany źródłowej | Misja, sprawdzony kandydat, konkretny plan plikowy i wymagana decyzja operatora | Przy `WAITING_META_SBOM` operator otwiera wniosek z misji. Po wznowieniu sprawdza świadectwo i SHA-256 odczytanych bajtów. Widok Git podaje osobno lokalny commit i wynik publikacji zdalnej. [Procedura](../podrecznik/META-SBOM.md) · [Testy](../../tests/test_meta_sbom_problem_publication.py) |

## Jak odczytać wybór generacji

W scenariuszu symulacji `by_generation` nadpisuje założenie dla podanego pokolenia. Przykładowo `{"type":"boolean","value":true,"by_generation":{"2":false}}` oznacza wartość domyślną prawdziwą i fałszywą w drugiej generacji. Kluczem jest numer od 1 do 50 zapisany cyframi ASCII bez zer wiodących. Niepoprawny klucz, np. `"02"`, daje wynik `INVALID` ze wskazaniem ścieżki założenia.

Przy wyborze kandydata według `smallest_delta` porównywane są artefakty, relacje, grupy i typy relacji według ich identyfikatorów. Zmiany pól samego projektu tworzą jeden rekord `project` z listą tych pól. Licznik `changed_objects` opisuje liczbę zmienionych obiektów. Zmiana dwóch pól projektu zwiększa go o jeden. Różnice prezentacyjne, takie jak ustawienie kamery, pozostają poza tym pomiarem. Przy równej liczbie zmian rozstrzyga identyfikator kandydata. Uzgodnienie wyniku z odczytem używa tej samej definicji delty. [Logika porównania i odczytu](../../src/lion_studio/artifact_evolution.py)

## Sprawdzenie działającego Studio

`Supervisor` prowadzi przebieg pod jednym `run_id`. Rejestr z `build_probes` określa próby komponentów. `analyze_local` interpretuje zebrane obserwacje, a `Admission` udostępnia decyzję o dopuszczeniu pracy. Do analizy przerwanego przebiegu służy `read_report`. `recent_activity` udostępnia incydenty z lokalnej diagnostyki. Operator odczytuje czas, komponent, wynik sondy i jej dowód z tego samego przebiegu. Instrukcje odczytu, regułę `READY` oraz warunek uruchomienia syntetycznej próby SaaS opisuje [Nadzór nad rozruchem i pracą Studio](../podrecznik/NADZOR.md).

## Co zachować po zmianie

Po zmianie kontraktu zaktualizuj opis i test u właściciela operacji. Po zmianie powiązanego pliku odczytaj wynik `DocumentationModel.audit` i porównaj wskazane bajty oraz sygnaturę z nową rewizją. W razie przeniesienia lub zmiany nazwy zwiąż aktualną ścieżkę i symbol po ponownym przeglądzie. Wcześniejsza rewizja pozostaje świadectwem ówczesnego odczytu. Do synchronizacji źródeł porównaj commit lokalnej gałęzi z referencją na serwerze. Gotowość po wdrożeniu potwierdza test rozruchu danej instancji. [Model dokumentacji](README.md) · [Procedura rozwoju i testów](../podrecznik/ROZWOJ-I-TESTY.md)
