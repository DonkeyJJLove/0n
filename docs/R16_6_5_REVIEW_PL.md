# Kontrakt wykonania i weryfikacji R16.6.5

## Rzeczywisty błąd odbioru

W obserwowanej misji SaaS ukończył turę o 13:22:16 UTC. Broker przyjął odpowiedź o 13:22:18, a gateway zapisał DELIVERED o 13:22:19. Studio oczekiwało jednak `event.provider` i `event.request_message_id`. Natywny gateway zwraca `event.message_id`, a provider i alias żądania są w `response_message.metadata.request_leg` oraz `request_message_id`. Odpowiedź była dostępna przed limitem; pomijał ją adapter. Misja wygasła o 13:30.

Nowy adapter sprawdza tożsamość rozmowy, epoki, korelacji, lane i wiadomości, akceptuje natywny kontrakt oraz zgodne starsze aliasy. Sprzeczne aliasy są błędem, nie podstawą do zgadywania. Stare kursory są raz odczytywane od początku konkretnej rozmowy, bez ACK i bez ponownego wysyłania. Wygasłe misje mogą zachować odczytaną odpowiedź bez odnowienia ich zgody, programu czy terminu.

## Podział odpowiedzialności

| Wykonawca | Praca | Weryfikacja |
| --- | --- | --- |
| SaaS — plan | Cel, kolejność, ograniczone zlecenie worker.source.local | Warunki akceptacji, brakujące informacje |
| Worker LOCAL | Jedna propozycja zmian w przypiętych plikach | Nie ma narzędzi do wykonywania testów; jego deklaracje nie są dowodem |
| Aplikacja | Zbudowanie istniejących planów właściciela źródeł | Hash źródła, zakres, jednoznaczne kotwice, składnia Python/JSON; przy dodaniu komentarza także niezmieniona semantyka AST |
| SaaS — ocena | Drugi, osobny request w tej samej kanonicznej i natywnej rozmowie | Pełny kod przed i po, cel operatora, warunki oraz rzeczywiste wyniki kontroli i ograniczenia |
| Właściciel źródeł | Zapis wyłącznie zatwierdzonego pakietu | Ponowna kontrola bieżących przypięć, zgodności pakietu z oceną, potwierdzenia zapisu i niezależny odczyt plików |

Nowe misje IMPLEMENT mają dziewięć jawnych faz: BIND_CONTEXT, SAAS_PLAN, VALIDATE_PLAN, ARCHIVE_PLAN, LOCAL_WORKER, VERIFY_CHANGES, SAAS_REVIEW, APPLY_CHANGES, RECONCILE_CHANGES. To nowy program `BRANCH_SOURCE_REVIEWED_IMPLEMENTATION`; historyczne programy pozostają niezmienione.

Zgoda startowa przypina program, źródła i cel. SaaS zwraca `lion.source-worker-review/v1` z request_id i dokładnym review_digest. APPROVE dopuszcza jedynie oceniony pakiet; REJECT i NEEDS_EVIDENCE kończą ścieżkę bez zapisu. APPROVE z nierozstrzygniętymi findings lub unverified również nie dopuszcza zapisu. Model nie nadaje uprawnień i nie wykonuje poleceń shell. Maksymalnie jedna próba planowania, jedna inferencja workera i jedna ocena; bez automatycznego reworku.

Suma faz korzysta z dotychczasowego limitu misji (maksymalnie 600 s). Kod nie jest obcinany, aby zmieścić ocenę. Pełny przegląd powyżej budżetu transportu zatrzymuje wykonanie z jawnym powodem; trzeba wybrać mniejszą zmianę. Obecny worker przyjmuje do czterech małych plików Python/JSON, łącznie do 5400 znaków kontekstu. Ograniczony transport nie zapewnia przeglądu dowolnie dużych plików.

## Ograniczenia dowodów

Kontrole składni nie są testami zachowania programu. Pakiet oceny zawiera `behavioral_tests=NOT_RUN`; nie przepisuje deklaracji modelu na PASS. Jeżeli wymagany efekt wymaga dodatkowego dowodu działania, ocena może zatrzymać zmianę jako NEEDS_EVIDENCE. Zakończenie inferencji lub tury transportowej nie oznacza zakończenia misji.

Odbiór rzeczywistego zdarzenia z Windows sprawdzono bez ponownego wysłania. Pełny przepływ plan → worker → ocena → zapis został sprawdzony testami integracyjnymi z kontrolowanymi granicami modeli, także na Windows. Nie jest to potwierdzenie nowego kompletnego przebiegu na rzeczywistym SaaS i lokalnym modelu użytkownika po instalacji R16.6.5.

## Odbiór w tle

Obserwator w tle czeka na świeży odczyt właściciela, zamiast kończyć pracę na starym can_dispatch, gdy UI równolegle czyta stan. Jeśli odczyt UI pierwszy utrwali DELIVERED, obserwator nadal publikuje wynik do misji. Odczyt UI sam nie wywołuje callbacku misji. Te dwie kolejności zdarzeń mają osobne testy.

## Diagnostyka

Połączenia SQLite rejestratora są teraz zamykane po każdym kontekście, także po błędzie. Poprzedni kontekst SQLite wykonywał commit/rollback, lecz pozostawiał uchwyt do czasu GC, co blokowało usuwanie bazy na Windows. Błędy downstreamowego odczytu odpowiedzi trafiają do diagnostyki jako CANONICAL_DOWNSTREAM_READBACK zamiast być bezgłośnie pomijane. Treści promptów i dane uwierzytelniające pozostają wyłączone z logowania.
