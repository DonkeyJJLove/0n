# Praca agentów w 0!n i ai_platform

W wydaniu R1 Studio obsługuje lokalną misję rozwoju, dzieli pracę między role, prowadzi kolejkę i zapisuje wyniki. Do rzeczywistej odpowiedzi modelu potrzebne jest jeszcze działające połączenie z jego dostawcą. **Liczba ról w widoku „Flota” nie określa liczby uruchomionych procesów.** Studio ma również adapter do osobnego workera HTTP. Przeniesienie całego schedulera i materialnej floty ai_platform pozostaje niepotwierdzone.

Porównano kod ai_platform w rewizji `d367e47` i opublikowane wydanie 0!n w rewizji `5a58dee`. Wyniki poniżej dotyczą tych dwóch wersji. [Źródło ai_platform][donor] · [Źródło 0!n][target]

Instrukcja użytkownika prowadzi przez widoki i czynności w Studio. [Praca z agentami](AGENTY.md)

## Gdzie szukać funkcji

| Funkcja i miejsce w Studio | Jak działa w ai_platform | Odpowiednik i właściciel w 0!n R1 | Co potwierdzono |
|---|---|---|---|
| **Koordynacja misji** — „Misja rozwoju”, „Mission Control”, „LPCL Panel” | Program fabryki porównuje kontrakty faz w reprezentacji panelowej i kanonicznej. Sterownik wykonania przechowuje pozycję w procesie i rozpoczyna próby dla określonej generacji. [Program][a-program] · [Sterownik][a-driver] | Lokalny właściciel `BranchDevelopment` przyjmuje `prepare`, `start` i `observe` pod `/api/development/`. Oddzielna metoda `RuntimeBridge.register_lpcl` rejestruje program przez zewnętrzną usługę Mission Control. [Misja][s-dev] · [Most][s-bridge] | **Lokalnie działa** kompilacja LPCL i misja w tle z zachowaniem wyniku po zakończeniu. W teście HTTP odpowiedzi dostawcy były kontrolowane. Aktywacja misji w zewnętrznym Mission Control wymaga osobnego dowodu. [Test LPCL][t-lpcl] · [Test HTTP][t-mission] |
| **Role logiczne i podział pracy** — „Misja rozwoju” | `propose_assignment` dobiera kandydata do zadania według jego wymagań. Dopuszczenie wykonawcy następuje osobno. [Przydział][a-assignment] | `FleetWorkflow.roster` tworzy role koordynatora, architekta, recenzenta i konstruktorów. Konstruktorzy wskazują wspólny punkt modelu LOCAL. Przepływ przechowuje ich zadania, zależności i artefakty. [Role i przebieg][s-fleet] | **Lokalnie działa** kolejność zależnych zadań. W próbie drugi konstruktor otrzymał bajty zmienione przez pierwszego. Dwa kontrolowane wywołania końcówki LOCAL wystarczyły do tej próby. [Test dwóch konstruktorów][t-fleet] |
| **Kolejka i ponowienia** — „Broker 0!n” | Globalny scheduler wybiera przydział, przechodzi z `HELD` do `READY`, sprawdza generację i dzierżawę przed przejęciem i przyjmuje wynik powiązany z wykonawcą. [Scheduler][a-scheduler] | `HolomosaicBroker` zapisuje wymiany w SQLite. Odbiorca przejmuje wiadomość przez `claim`. Po niepewnej wysyłce broker zachowuje stan i umożliwia odczyt wyniku tej samej sprawy. [Kolejka wiadomości][s-holo] | **Lokalnie działa kolejka wiadomości.** Próby objęły restart i odzyskanie wyniku bez ponownej wysyłki. Pełne globalne planowanie, dzierżawy materialnej floty i sprawiedliwość między misjami mają odrębny zakres. [Test restartu i odczytu][t-holo] |
| **Worker materialny i zewnętrzny scheduler** — „Flota”, „Połączenie” | Runtime workera weryfikuje jego tożsamość i kopertę zadania. `process_once` wybiera przydział dla konkretnego workera i obsługuje role zapisu lub weryfikacji. Gotowość ma własne kryterium świeżości. [Tożsamość][a-worker] · [Pętla pracy][a-coop] · [Gotowość][a-ready] | `project_runtime_fleet` przekształca odczyt runtime w artefakty sceny. `RuntimeBridge.snapshot` pobiera stan skonfigurowanych usług. Widok pokazuje zgłoszone role i procesy. [Scena][s-projection] · [Most][s-bridge] | **Widok lokalny, procesy zewnętrzne.** Test pustego odczytu potwierdził brak domyślnie tworzonych workerów. W kodzie pakietu Studio R1 nie znaleziono lokalnego odpowiednika całej ścieżki dawcy od `next_dispatch` przez `claim_assignment` do pokwitowania materialnego workera. [Test projekcji][t-projection] |
| **Obliczenie na workerze HTTP** — „Broker 0!n”, trasa `WORKER` | Kontrakt materialny dawcy wiąże przydział i rodzaj operacji z tożsamością wykonawcy. [Runtime workera][a-worker] | `WorkerAdapters.submit` wysyła przypięte zadanie do `/v1/artifact/compute`, a `observe` odczytuje wynik według identyfikatora i skrótu. Dołączony worker obsługuje m.in. `json.digest`, `json.inspect` i `graph.analyze`. [Adapter][s-http-worker] · [Program workera][s-worker-tool] | **Działa na lokalnym serwerze HTTP.** Wynik zachował powiązanie z zadaniem po restarcie. Równoległy duplikat dał jedno pokwitowanie. Nie testowano przypisania tego procesu do puli lub dzierżawy schedulera ai_platform. [Test HTTP][t-http-worker] |
| **Wywołanie modelu LOCAL** — „Modele R9”, „Połączenie SaaS / LOCAL” | `route_task` wybiera trasę zgodnie z polityką i profilem. `create_intent` zapisuje oczekiwany model, dostawcę, kontekst i wejście. Późniejsze zdarzenia zapisują wynik wywołania. [Wybór trasy][a-route] · [Rejestr wywołań][a-calls] | `RuntimeBridge.invoke_model` sprawdza identyfikator w `/v1/models` przed wysłaniem do `/v1/chat/completions`. Zachowuje informację o modelu zadeklarowanym przez dostawcę. Rzeczywista inferencja należy do serwera modelu. [Klient LOCAL][s-bridge] | **Adapter potwierdzony przez HTTP** z kontrolowanym serwerem. Sprawdzono wybór zaobserwowanego modelu oraz odrzucenie uciętej odpowiedzi jako ukończonej zmiany. Zdolność GPU do rozwiązania zadania na MOON wymaga próby z rzeczywistym modelem. [Test klienta][t-local] |
| **SaaS i powrót odpowiedzi** — „Rozmowy”, „Broker 0!n” | Konsument rozmów przeglądarki obsługuje wiadomość z przypiętego wątku. Rejestr rozmowy wiąże ją z tożsamością i historią. [Konsument][a-browser] · [Rozmowa][a-chat] | `CanonicalSaaSBroker` prowadzi ścieżkę kanoniczną przez skonfigurowany runtime. W ścieżce natywnej `HolomosaicBroker.complete` sprawdza identyfikator wymiany, skrót wysłanego tekstu i odpowiedzi oraz odczyt po ponownym otwarciu wątku, po czym zapisuje wynik. [Ścieżka kanoniczna][s-canonical] · [Odczyt natywny][s-holo] | **Lokalny protokół i zapis sprawdzone z kontrolowanym odbiorcą.** Rzeczywista odpowiedź SaaS wymaga gotowej sesji, faktycznej wysyłki i zgodnego odczytu treści dla tej samej sprawy. [Test zapisu i odzyskania][t-holo] |
| **Ocena wyniku i zamknięcie zadania** — „Misja rozwoju” | `evaluate_completion_predicates` zestawia warunki fazy z rekordami misji, powiązaniami i pokwitowaniami wykonawców. [Rozliczenie fazy][a-evaluation] | `development_verification` wiąże wymagania z zarejestrowanymi sprawdzeniami kandydata. `FleetWorkflow.require_review` sprawdza tożsamość i skrót recenzowanego pakietu. Odczyt po zapisie ma osobny wynik w META-SBOM. [Weryfikacja][s-verify] · [Recenzja][s-fleet] · [Ochrona zapisu][meta] | **Potwierdzone dla wybranych lokalnych sprawdzeń** — 22 przypadki wiązania weryfikatora. Uruchomienie niezależnego materialnego weryfikatora dawcy na tej samej misji pozostaje osobnym krokiem. [Test weryfikacji][t-verify] |
| **Artefakty, pliki i Git** — „Misja rozwoju”, „META-SBOM” | `materialize_bundle` zapisuje paczkę w nowym katalogu po sprawdzeniu oczekiwanego wiązania i skrótu. `verify_workspace` weryfikuje pliki po zapisie. Plan synchronizacji repozytoriów opiera się na odczycie referencji. [Przekazanie artefaktu][a-artifact] · [Plan synchronizacji][a-git] | `FunctionalChanges` przekazuje przypięte zmiany właścicielowi `SourceWorkspace`. Dla chronionego drzewa potrzebna jest zgoda na dokładny plan. `DevelopmentGit` sprawdza historię integracji względem zatwierdzonego drzewa. Publikacja PR jest osobną, jawną operacją. [Zmiany][s-changes] · [Git][s-git] | **Lokalnie potwierdzono** pierwszy rodzic i drzewo scalenia, wykrywanie błędnej linii historii oraz brak pustego commita przy braku zmian. Kampania parytetu nie publikowała PR. Pełny protokół przenoszenia paczki między dwoma fizycznymi workerami wymaga oddzielnej próby. [Test Git][t-git] |

## Co wydarzyło się na stanowisku

30 listopada 2026 r. odczytano jedną istniejącą misję na MOON. Studio przyjęło próbę przekazania do dostawcy, po czym zapisało stan `DEFERRED` z powodu zablokowanego połączenia. Pokwitowanie tej sprawy miało licznik wysyłek równy **0**. Misja nie potwierdziła realizacji celu i nie odnotowała zmiany źródeł. To obserwacja tej sprawy sprzed naprawy połączenia. Stan późniejszej sesji wymaga nowego odczytu.

Jeśli operator widzi obiekty w zakładce „Flota”, może sprawdzić w „Misji rozwoju” identyfikator zadania oraz osiągniętą fazę. Następnie w widoku połączenia lub brokera warto prześledzić tę samą wymianę do odbiorcy i wyniku. Dla workera HTTP dowodem jest ponowny odczyt pokwitowania z jego usługi. Dla SaaS dowodem dostarczenia odpowiedzi jest zgodna treść z przypisanego wątku.

## Zakres sprawdzenia

30 listopada 2026 r. wykonano **59 testów Studio R1. Wszystkie przeszły**. Sprawdzenia obejmowały 8 przypadków kompilatora LPCL, 14 projekcji i szablonów floty, po jednej próbie zależnych konstruktorów i misji w tle, 2 próby workera HTTP, 3 brokera rozmów, 3 klienta modelu, 22 weryfikatora oraz 5 finalizacji Git. Testy zapisywały pliki i bazy w katalogach testowych. Połączenia sieciowe w tej próbie ograniczono do pętli zwrotnej. Dla operacji modelowych użyto przygotowanych odpowiedzi.

Tabela obejmuje dziewięć funkcji potrzebnych do przejścia od celu do wyniku. Pozostałe przepływy ai_platform, wszystkie aplikacje federacji, pełna topologia workerów oraz awarie w działającym klastrze pozostają poza tą kwalifikacją. Najwięcej informacji o brakującym parytecie da **jedno jawnie dopuszczone, odczytowe zadanie**. Pozwoli ono zarejestrować identyfikator w schedulerze, ustalić, kto przejął pracę, odczytać wynik u wykonawcy, a następnie powiązać tę samą odpowiedź z misją w Studio. Dopiero te punkty pozwolą ustalić, czy brak leży w przydziale, uruchomieniu wykonawcy, powrocie odpowiedzi czy w prezentacji stanu.

[donor]: https://github.com/DonkeyJJLove/ai_platform/tree/d367e47cf4f72e450cc212908b2cdfed14ceb805
[target]: https://github.com/DonkeyJJLove/0n/tree/5a58deeb0114846792f9d62de0297cdd4f83b208
[a-program]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/application_factory_program.py#L314
[a-driver]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/execution_driver.py#L227
[a-assignment]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/app_coordination/task_assignment.py#L187
[a-scheduler]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/global_scheduler.py#L526
[a-worker]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/material_worker_runtime.py#L140
[a-coop]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/cooperative_worker_runtime.py#L45
[a-ready]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/cooperative_readiness.py#L17
[a-route]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/app_coordination/hybrid_routing.py#L65
[a-calls]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/model_calls.py#L89
[a-evaluation]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/mission_reconciliation.py#L105
[a-artifact]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/mission_control/artifact_transfer.py#L194
[a-git]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/app_coordination/repository_sync.py
[a-browser]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/browser_broker/src/canonical-conversation-consumer.cjs
[a-chat]: https://github.com/DonkeyJJLove/ai_platform/blob/d367e47cf4f72e450cc212908b2cdfed14ceb805/cyber_lion/app_coordination/conversation_chat.py
[s-dev]: ../../src/lion_studio/branch_development.py
[s-bridge]: ../../src/lion_studio/runtime_bridge.py
[s-fleet]: ../../src/lion_studio/development_fleet.py
[s-projection]: ../../src/lion_studio/fleet.py
[s-http-worker]: ../../src/lion_studio/communication_workers.py
[s-worker-tool]: ../../tools/communication_worker.py
[s-holo]: ../../src/lion_studio/holomosaic.py
[s-canonical]: ../../src/lion_studio/canonical_saas.py
[s-verify]: ../../src/lion_studio/development_verification.py
[s-changes]: ../../src/lion_studio/functional_changes.py
[s-git]: ../../src/lion_studio/development_git.py
[meta]: META-SBOM.md
[t-lpcl]: ../../tests/test_studio_lpcl.py
[t-mission]: ../../tests/test_background_missions_http_r16.py
[t-fleet]: ../../tests/test_fleet_r16_7.py
[t-projection]: ../../tests/test_studio_fleet.py
[t-holo]: ../../tests/test_holomosaic_r10.py
[t-http-worker]: ../../tests/test_studio_communication_worker_r9.py
[t-local]: ../../tests/test_runtime_bridge.py
[t-verify]: ../../tests/test_verification_bindings_r16_9_7.py
[t-git]: ../../tests/test_git_finalization_r95.py
