# R13 — program budowy zdolności i misje pojedynczego Help

R13 rozdziela dwa obiegi. Pierwszy opisuje skończoną budowę i odbiór samej zdolności Help. Drugi obsługuje późniejsze utworzenie opisu wybranego obiektu. Program budowy został rzeczywiście skompilowany, lecz nie był aktywowany ani wykonywany przez globalny Mission Control. Implementację, testy i przygotowanie paczki wykonano w ramach zleconego upgrade’u; ich osobne dowody nie stają się wstecznie dowodem wykonania LPCL.

Plik `reports/r13/build_mission_plan.json` zawiera dokładne źródło obu dialektów, wynik kompilatora, kontrakty faz, preflight, kryteria i digest wejścia. `build-source-pins.json` wskazuje bajty źródeł, testów, launcherów, konfiguracji, narzędzi oraz schematów. Raporty i dokumenty opisowe wyłączono z tego konkretnego digestu, aby uniknąć samoodwołania; finalną paczkę niezależnie opisuje manifest wydania. Kopie tekstowe programów to `build-canonical.lpcl` oraz `build-panel.lpcl`.

| Faza budowy | Klasa kanoniczna | Zakończenie wymagające osobnego dowodu |
| --- | --- | --- |
| READ_CURRENT_SOURCES | OBSERVE | Związany bieżący baseline źródeł |
| ANALYZE_HELP_DELTA | COGNITIVE | Związany, skonfrontowany projekt przyrostu |
| IMPLEMENT_HELP_CANDIDATE | MUTATE | Odczyt bajtów odizolowanego kandydata |
| VERIFY_HELP_BEHAVIOR | VERIFY | Odczyt wyników niezależnej weryfikacji |
| PACKAGE_HELP_UPGRADE | MUTATE | Dokładne bajty paczki do odbioru |
| VERIFY_APPLY_ROLLBACK | VALIDATE | Wynik zakresowanego zastosowania i cofnięcia |

Oba formaty powstają z jednej definicji faz i przechodzą rzeczywiste kompilatory `PhaseExecutionContract`. Porównywane są całe kanoniczne kontrakty i ich digests. `RUN/PHASE` jest powierzchnią semantyczną Studio; `CONTROL_LANGUAGE=LPCL/1.2` i `PHASE_01_*` są powierzchnią panelową. Sam fakt poprawnej składni oraz równoważności nie rejestruje misji, nie wiąże providera i nie nadaje uprawnień. Preflight programu budowy używa pustego rejestru: zdolności pozostają nieprzypisane, a status oczekiwania nie jest PASS gotowości.

Późniejsze generowanie Help korzysta z czterech faz: `BIND_CONTEXT`, `SAAS_CANDIDATE`, `CONFRONT_CANDIDATE` oraz `PUBLISH_DESCRIPTION`. Przygotowanie zamraża przedmiot, kontekst, kryteria, budżet i dokładny program. Dopiero jawne **Wyślij dokładną analizę do SaaS** wiąże zdarzenie `EXPLICIT_HELP_GENERATE` z hashem jego dokładnego źródła. Otwieranie opisu, menu i pokazywanie artefaktu na scenie nie uruchamiają żadnej fazy ani inferencji. `help_program_example.json` oraz odpowiadające mu pliki LPCL są skompilowanym przykładem; rzeczywisty program powstaje dla konkretnego przedmiotu i jego bieżących źródeł.

Wykonanie tych faz obsługuje przypięty kanoniczny `execution_driver` z `ai_platform`, wywoływany przez ograniczony adapter aplikacji. Adapter nie tworzy samodzielnego schedulera ani pętli rozsyłającej zadania. Handler SaaS korzysta z istniejącego natywnego transportu i jego bindu; handler publikacji zapisuje zweryfikowaną wersję w `KnowledgeStore`. Odpowiedź modelu pozostaje kandydatem. Warunkiem przejścia jest deterministyczny wynik odpowiedniego konsumenta, związany z próbą, epoką i przedmiotem.

Logiczny `mission_id` może pozostać ten sam dla skończonej, dozwolonej kontynuacji opisu. Każda generacja ma jednak osobne `execution_id` i `RUN`, wynikające ze swojej tożsamości; zachowuje własny dokładny program oraz wymaga jawnej aktywacji. Kontynuacja zachowuje właściwą sesję, konwersację, bind i początkowy limit prób oraz bezwzględny deadline. Zmiana kontekstu lub trasy nie dziedziczy poprzedniej aktywacji. Nieznanego rezultatu wysłania nie ponawia się automatycznie: najpierw następuje odczyt i rekonsyliacja. Dziennik wyniku oraz CAS chronią zatwierdzony wynik przed spóźnionym stanem WAITING; wycofana epoka nie publikuje nowej treści.

Globalny provider jest odrębnym ograniczeniem. Odczytana wersja panelu `ai_platform` wybiera runtime Docker M32 albo historyczny M64 i nie zawiera zaobserwowanego wdrożonego bindu globalnych faz Studio Help. R13 nie materializuje takiej floty, nie rejestruje programu w globalnym schedulerze i nie deklaruje aktywacji zdalnej misji. Działający lokalny adapter kanonicznego drivera, test z atrapą transportu, rzeczywiste dostarczenie do SaaS oraz zastosowanie aktualizacji są czterema osobnymi wynikami odbioru. Weryfikację rzeczywistego SaaS należy odczytać w raporcie wydania; brak sesji lub usługi pozostaje nieukończonym scenariuszem.

Źródłowym właścicielem semantyki pozostaje `DonkeyJJLove/ai_platform`, odczytany commit `d367e47cf4f72e450cc212908b2cdfed14ceb805`, tree `b92133d258b6fbf2c7f1d16d992e08d2a3609a0c`. Licencja Apache 2.0 i dokładne hashe vendora są zachowane w `lpcl_compiler_provenance.json`. Pełne i częściowe odczyty oraz nierozstrzygnięte zależności rozlicza rejestr federacyjny dołączony do materiału odbiorowego.
