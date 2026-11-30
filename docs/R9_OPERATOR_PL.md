# R9 — obsługa Pokładu Sterowania

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Nowym punktem wejścia jest zakładka **Komunikacja**. W jednym formularzu wybierasz cel, odbiorcę, kanał oraz wersję promptu. Najpierw zapisujesz plan, potem wykonujesz dokładnie ten plan. **Modele**, **Rozmowy**, **LPCL Panel**, **Mission Control** i pozostałe dotychczasowe zakładki pozostają dostępne.

## Aktualizacja istniejącego projektu

Zatrzymaj Run Studio w PyCharm. Zamknij także osobne okno **LION Broker** przez jego menu **LION → Zakończ** albo przycisk X. Zamknięcie Studio nie jest wystarczającym potwierdzeniem końca osobnego procesu przeglądarki. Nie kończ wszystkich procesów Electron, Chrome lub innych aplikacji.

Zachowaj kopię aktywnego `workspace` przy zatrzymanym Studio i rozpakuj kompletne `LION_POLYHEDRAL_STUDIO_R9.zip` obok istniejącego projektu. W folderze rozpakowanego wydania wykonaj:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9.ps1" -Apply
```

Cel pozostaje `C:\Users\OPERATOR\PycharmProjects\0!n`. Zwykły plan odczytuje zmiany zarządzanych plików. Tryb `-Apply`, zanim zapisze pierwszy plik kodu, dodatkowo sprawdza tożsamość użytkownika Windows, host, aktywne Run Studio, plan mostu przeglądarkowego i plan runtime. Każdy nieznany konflikt zatrzymuje aktualizację. Nie jest potrzebna trwała zmiana Execution Policy.

R9 rozpoznaje dokładny poprzednik R8.2 i zachowuje jego bajty w kopiach. Przygotowaną kopię mostu migruje tylko po weryfikacji wszystkich przypiętych plików. Stara kopia pozostaje zachowana, a aktywne wskazanie jest zmieniane atomowo. Profil runtime jest migrowany tylko ze znanej konfiguracji poprzednika i z zachowaniem jej dokładnej kopii. Własny profil, zmieniony bridge lub błędna tożsamość są konfliktem do uzgodnienia. Instalator nie wymusza zastąpienia konfiguracji.

`workspace`, `.git`, `.idea`, `.venv`, `uv.lock`, lokalne pliki spoza manifestu i wcześniejsze kopie pozostają zachowane. Jeżeli etap po zapisaniu kodu nie zostanie ukończony, komunikat wyraźnie opisuje częściowy stan i ścieżkę logów. Zachowaj te logi; ponowny Apply najpierw ponownie sprawdza plan.

Profil zewnętrznego runtime jest przypisany do użytkownika OPERATOR na MOON i projektu `0!n`. Inny `-Target` służy do odczytu planu plików, nie przenosi automatycznie przypięć DPAPI, WSL i istniejącej sesji SaaS. Sam Apply konfiguruje środowisko, ale nie uruchamia usług i nie wysyła wiadomości.

Uruchom dotychczasowy `run_studio.py` w PyCharm. Otwórz adres z konsoli, domyślnie `http://127.0.0.1:18765/`, i odśwież przez **Ctrl+F5**. Health Studio powinien pokazywać wersję `9.0`. Zimne usługi WSL mogą wymagać do 90 sekund. Zakładka **Usługi** pokazuje osobne wyniki Mission Control, ingressu, modelu, gatewaya i mostu przeglądarkowego.

## Pierwsza rozmowa z modelem lokalnym

W **Komunikacja** wpisz **Wiadomość / cel operacji**. Dla jednej gałęzi wybierz **Rozmowa operatora z modelem** oraz **Model lokalny · API**. Nadawca jest wiązany z zaznaczonym artefaktem; bez zaznaczenia będzie nim operator Studio. Rozwiń adres nadawcy, jeżeli chcesz sprawdzić zapis tego wiązania.

Naciśnij **Przygotuj plan komunikacji**. Obejrzyj gałęzie, ramkę, identyfikator żądania i digests. Planowanie utrwala opis, ale nie wysyła wiadomości. Następnie naciśnij **Wykonaj dokładny plan**. Panel pokazuje osobno przyjęcie, transport i wynik każdej gałęzi.

Zmiana treści, odbiorcy, promptu, dodatkowego kontekstu lub zaznaczonego artefaktu unieważnia przygotowany plan. Przygotuj wtedy nowy. Zapobiega to wykonaniu starego opisu z inną treścią widoczną w formularzu.

Do dalszego odczytu używaj **Odczytaj stan bez ponownego wysyłania**. Opcjonalny odczyt co trzy sekundy działa tylko wtedy, gdy panel jest widoczny. Historia zapisanych żądań pozwala wrócić do konkretnego identyfikatora po zmianie zakładki lub ponownym otwarciu interfejsu.

`NO_FINAL_TEXT` oznacza brak końcowej odpowiedzi modelu. Treść wewnętrznego rozumowania nie jest pokazywana jako odpowiedź końcowa. Sprawdź zwróconą diagnostykę oraz budżet modelu w dotychczasowym panelu **Modele**.

## SaaS i własna sesja przeglądarki

Otwórz **Sesja / przeglądarka** i wybierz **Sprawdź przeglądarkę i sesję**. Jeśli potrzebna jest interakcja, użyj **Otwórz własną przeglądarkę · logowanie**, a następnie zaloguj się samodzielnie w oknie LION Broker. **Otwórz projekt SaaS w przeglądarce** prowadzi do ustalonego projektu. Te przyciski otwierają widok; nie wysyłają promptu.

Stan `COMPOSER_OBSERVED` znaczy, że most zobaczył formularz rozmowy. Nie poświadcza konta, poprawnego logowania, kanonicznego thread binding ani możliwości zakończenia żądania. Panel zachowuje `session_attestation=NOT_ASSERTED` i `canonical_binding=NOT_ASSERTED` do czasu niezależnego dowodu właściwego poziomu.

Wróć do **Komunikacja**, wybierz **SaaS · własna przeglądarka**, przygotuj i wykonaj plan. Opcjonalne pole istniejącej rozmowy kanonicznej służy do jawnego wskazania ID. Puste pole tworzy rozmowę dla żądania. Aktywna karta w oknie przeglądarki nie wybiera rozmowy w imieniu brokera.

Jeżeli broker potwierdził, że żadna próba transportu nie została przyjęta (`transport_attempt_admitted=false`), po zalogowaniu lub osiągnięciu gotowości w tej gałęzi pojawi się **Wykonaj transport tej gałęzi po sprawdzeniu sesji**. Użyj tego przycisku. Pierwotny przycisk wykonania planu zostaje wyłączony po dopuszczeniu żądania. Kontynuacja dotyczy wyłącznie istniejącego żądania; nie tworzy kolejnego kanonicznego POST. Niepewne lub przyjęte wcześniej próby pozostają wyłącznie do odczytu i uzgodnienia.

Wykonanie jest ograniczone do gałęzi tego planu. Broker zachowuje kanoniczne identyfikatory i może podjąć wyłącznie próbę transportu dokładnego własnego żądania. Automatyczny consumer całej kolejki pozostaje wyłączony. Samo `SAAS_QUEUED`, przyjęcie przez HTTP lub próba transportu nie jest odpowiedzią SaaS. Obserwuj wynik gałęzi i właściwy transcript w **Rozmowy**.

## Rozmowa z dronem logicznym

Zmień rodzaj gałęzi na **Dron logiczny · prompt i model**. Wybierz kanał LOCAL albo SAAS oraz dokładną wersję profilu. Wbudowany **Dron architekt** przygotowuje ograniczoną propozycję zmiany, a **Dron weryfikator** poszukuje brakujących dowodów i kontrprzykładów. Rozwinięcie profilu pokazuje instrukcję i digest.

Dron jest rolą poznawczą przypisaną do wywołania modelu. Nie tworzy kontenera ani trwałego autonomicznego workera. Wynik analizy i propozycja działania są przypisane do gałęzi oraz jej źródeł, a nie automatycznie do wykonania w repozytorium.

Sekcja **Profile dronów i LPCL · dodaj niezmienną wersję promptu** pozwala dodać własne instrukcje. Podaj stałe ID, nowy numer wersji, nazwę, zastosowanie i treść. Naciśnięcie **Zapisz wersję promptu** nie wykonuje żadnej gałęzi. Zmienione instrukcje wymagają nowej wersji; nie nadpisują poprzednich planów.

## LPCL przez ten sam broker

Wybierz **Propozycja programu LPCL**, kanał **SaaS · własna przeglądarka** i wersję profilu. Ten rodzaj gałęzi wymaga SaaS. W celu oraz kontekście podaj rzeczywisty dialekt, ograniczenia i odniesienia do parsera lub szablonu. Jeżeli tych danych brakuje, oczekiwanym wynikiem jest informacja o brakach, a nie zmyślone enumy faz.

Otrzymany program jest kandydatem. Wybierz **Przenieś pełną odpowiedź do LPCL Panel**. Studio otworzy powierzchnię **LION Panel · klucz=wartość / LPCL 1.2** i przeniesie cały tekst bez zmiany zakończeń wierszy ani usuwania znaczników Markdown. Jeżeli odpowiedź zawiera objaśnienia lub bloki kodu, usuń je ręcznie przed osobną walidacją. Samo przeniesienie niczego nie parsuje ani nie rejestruje. W sekcji pochodzenia znajdziesz request_id, leg_id, answer_digest i digest dokładnych bajtów. **Przywróć poprzedni szkic LPCL** odtwarza wcześniejszą treść i powierzchnię; oryginalna odpowiedź pozostaje dostępna do pobrania. Następnie wybierz **Sprawdź w LION Panel**. Zachowaj source digest i IR. Wygenerowanie tekstu nie rejestruje, nie aktywuje i nie wykonuje misji Mission Control. Poszczególne te kroki mają własny zakres, binding i wynik.

## Kilka gałęzi równolegle

**Dodaj równoległą gałąź** rozszerza plan maksymalnie do czterech odbiorców. Możesz zestawić lokalnego architekta, weryfikatora SaaS i ograniczoną funkcję deterministyczną, zachowując wspólny cel i kontekst. Każda gałąź otrzymuje własną tożsamość, stan i wynik.

`ALL` zbiera wyniki wszystkich gałęzi. `FIRST_SUCCESS` kwalifikuje pierwszy poprawny wynik, zachowując jawny stan pozostałych. Spełnienie warunku `FIRST_SUCCESS` nie zmienia oczekujących gałęzi w zakończone: całe żądanie może nadal mieć `PENDING`, a agregacja `SATISFIED`. Nie oznacza to automatycznego cofnięcia już przyjętych prób ani usunięcia ich pochodzenia. Rozbieżne odpowiedzi nie są automatycznie scalane w jedną prawdę. Wybierz konkretne wyniki jako kontekst kolejnej analizy, jeśli potrzebujesz ich uzgodnienia.

## Wewnętrzne funkcje i workery

Rodzaj **Funkcja wewnętrzna · deterministyczna** udostępnia zamknięty katalog funkcji odczytanych przez brokera. Wybierz funkcję i podaj argumenty JSON według jej kontraktu. Nie jest to pole dowolnego kodu Python lub shell. Wynik deterministyczny pozostaje osobnym wynikiem gałęzi.

Rodzaj **Worker · zarejestrowany kontrakt** korzysta z konfiguracji hosta `workspace/communication-workers.json`. Wybierasz zarejestrowanego workera, capability i argumenty. Brak wpisu oznacza brak podłączonego wykonawcy. Stan `CONFIGURED_NOT_LIVE_ATTESTED` poświadcza konfigurację, a nie rzeczywistą liczbę kontenerów.

W R9 adapter wymaga kontraktu `lion.studio-worker-compute/v1` i obliczeń bez efektu materialnego. Usługa kontenerowa może zaimplementować ten kontrakt. Sam wpis nie tworzy jej procesu i nie uruchamia Docker API. Szczegóły pól oraz weryfikacji odpowiedzi zawiera [architektura brokera](R9_BROKER_ARCHITECTURE_PL.md). Wydanie zawiera gotowy, opcjonalny worker JSON z trzema capabilities: `json.digest`, `json.inspect`, `graph.analyze`. Dokładne uruchomienie lokalne, rejestracja i przepis kontenera są w [instrukcji workera](../docker/communication-worker/README.md). Studio nie uruchamia go automatycznie.

## Gdy odpowiedź nie przychodzi

| Stan | Następny odczyt |
|---|---|
| `NOT_CONFIGURED` / `WORKER_NOT_BOUND` | Sprawdź właściwy profil lub rejestr; model i adres same nie tworzą kontraktu |
| `WAITING_SESSION` | Sprawdź zakładkę sesji i własne okno brokera |
| `WAITING_TRANSPORT_SLOT` | Przeglądarka obsługuje inną przyjętą próbę. Po jej odczycie można jawnie uruchomić transport własnej gałęzi |
| `WAITING_TURN_READY` | Odczytaj zapis dokładnego żądania; consumer całej kolejki nie zostaje wznowiony |
| `CANONICAL_QUEUED` / `SAAS_QUEUED` | Sprawdź kanoniczny transcript i zdarzenia; odpowiedź nie jest jeszcze potwierdzona |
| `TRANSPORT_ATTEMPTED` | Odczytaj odpowiedź właściwej gałęzi; nie wysyłaj kopii promptu inną drogą |
| `SUBMISSION_UNCONFIRMED` / `DISPATCH_UNCONFIRMED` | Zachowaj identyfikator i uzgadniaj istniejącą próbę; unikaj ślepego ponowienia |
| `PARTIAL` | Obejrzyj osobno każdą gałąź i jej błąd |
| `COMPLETED` | Sprawdź wynik, jego źródło oraz zakres; odpowiedź poznawcza nadal nie dowodzi zmiany kodu |

Nie kasuj bazy, nie zmieniaj starej rozmowy na inną i nie uruchamiaj całej wcześniejszej kolejki, aby ukryć brak odpowiedzi. Stan usług, otwarte okno i przyjęty request są potrzebnymi obserwacjami, ale mają inny zakres niż zakończona odpowiedź.

## Powrót i zakres weryfikacji

Rollback instalatora odtwarza zarządzane pliki kodu. Nie cofa automatycznie zmian bazy, konfiguracji hosta ani już dostarczonych wiadomości. Kopie starego runtime profile i mostu są zachowane oddzielnie; ich świadome przywrócenie wymaga zatrzymania własnych procesów i sprawdzenia przypięć.

Raport `reports/STUDIO_R9_ACCEPTANCE.json` opisuje rzeczywiście wykonane próby R9 i pozostawione luki. Wcześniejsze 721 testów oraz natywny start usług R8.2 pozostają historycznymi wynikami R8.2. Nie są samodzielnym dowodem nowej inferencji SaaS, pracy klastra ani wykonania LPCL. Rzeczywisty odbiór wymaga właściwej sesji, odpowiedzi, jej przypięć oraz zapisu w tej samej rozmowie i próbie.
