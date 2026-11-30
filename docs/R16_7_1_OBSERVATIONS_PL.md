# R16.7.1 — kontrakt formatu i obserwacji

## Odtworzony błąd

Wskazana odpowiedź kanoniczna została dostarczona. Zawiera siedem tekstowych pól `steps[*].verification` i cztery tekstowe pola `worker_tasks[*].order.verification`. Kontrakt wymaga list tekstów. W R16.7 projekcja schematu usuwała pełny schema, uznając samo wymienienie nazw pól w prompt za pełny opis; prompt nie podawał ich typów. Poprzednie testy podawały poprawne listy, więc nie odtwarzały tej odpowiedzi.

Nowy prompt zawiera `FLEET_TYPED_OUTPUT_V1`, wzór JSON z rzeczywistymi typami i ograniczenia zlecenia. Projekcja pełnego schematu planu jest dozwolona tylko z tym wzorem. Wąski adapter zamienia wyłącznie tekst `verification` na jednoelementową listę, zachowując tekst bez dzielenia, skracania i interpretacji. Przechowuje digest oryginalnej wartości JSON, digest wartości po konwersji, ścieżki pól i referencję do dokładnej odpowiedzi brokera. Oryginalne bajty odpowiedzi i jej receipt nie są przepisywane. Inne typy i pola nie są zgadywane. Duplikaty kluczy JSON i wartości niefinitywne są odrzucane.

Po konwersji obowiązuje cały schema oraz walidacja intencji, aktualności źródeł, zasięgu, DAG, długości kontekstu i kolizji plików. Dany historyczny plan ma dodatkowo zadania W02 i W03 współdzielące jedyny plik bez wzajemnej zależności. Poprawny format nie czyni takiego planu wykonywalnym. Aplikacja nie poszerza zakresu z samego run_studio.py na nieprzekazane źródła ani nie uruchamia historycznej odrzuconej misji. Nowy prompt wymaga wykonalnych propozycji; jeśli brak źródeł, dopuszcza jawny plan braków z pustą listą zadań, który zatrzymuje realizację komunikatem FLEET_PLAN_NEEDS_SOURCE.

## Właściciel i retencja

DevelopmentObservations jest obserwatorem istniejącego procesu. Nie zastępuje HelpMission, drivera, CommunicationHub, CanonicalSaaSBroker, SourceWorkspace ani diagnostyki całej aplikacji. W `studio.sqlite3` zapisuje `development_activity`, `development_timings` i znacznik importu. Brak nowej usługi, strony, kolejki, schedulera, poświadczeń lub transportu.

Zdarzenia powstają przy rzeczywistych dopuszczeniach, dostarczeniu odpowiedzi, zmianach stanu zadań, kontroli, zapisie i odczycie. Klucze zdarzeń oraz tożsamość wywołania zapewniają deduplikację przy callbackach i odświeżaniu. Dziennik przechowuje identyfikatory, statusy, czasy i bezpieczne kody błędów; nie kopiuje promptów, kodu, sekretów ani dowolnych komunikatów wyjątku. UI pokazuje ostatnie 40 wpisów i zachowuje pozycję podczas czytania starszych; można wrócić do przewijania na żywo. Pełne wyniki modeli pozostają u dotychczasowych właścicieli.

Pierwsze uruchomienie importuje maksymalnie 512 ostatnich wpisów brokera, z których wybiera zakończone, dokładnie przypięte wywołania floty z czasami utworzenia i ukończenia. To odczyt historycznych receipt, bez wysłania i wznowienia. Nie odtwarza nieznanych czasów z animacji lub tekstu modelu. Import jest jednorazowy i idempotentny.

## Statystyki

Oddzielne kohorty obejmują plan SaaS, pakiety kontekstu planu, ocenę SaaS, pakiety kontekstu oceny, LOCAL, kontrolę propozycji, zapis oraz readback. Klucz to etap, provider i digest konfiguracji binda. Działania APP odnoszą się do przypiętego korzenia źródeł. To konfiguracja i historyczny kontekst operacji, nie poświadczenie aktualnego wydania modelu ani równej złożoności zadań.

Średnia arytmetyczna, mediana i p90 korzystają z kwalifikujących się obserwacji w ostatnich 128 zakończonych próbach kohorty. Interfejs podaje liczebność i liczbę wykluczonych. Próba poniżej pięciu pomiarów ma klasę PRELIMINARY; brak danych daje null, nie zero. Timeouty, anulowania, błędy wywołania, nieznane bindingi, niepoprawne czasy i wyniki po limicie nie są próbkami średniej. Nieudane działania i błędy walidacji pozostają w licznikach i dzienniku.

Dostarczenie SaaS mierzy czas transportu do odpowiedzi także wtedy, gdy treść odpowiedzi nie przejdzie walidacji. Poprawność planu, propozycja LOCAL, kontrola składni, ocena SaaS i potwierdzony zapis mają odrębne znaczenia. Średnia dostarczenia nie jest współczynnikiem sukcesu implementacji. Czasy LOCAL i callbacków APP są mierzone zegarem monotonicznym; receipt SaaS zachowuje daty właściciela brokera. Niezgodność czasu wyklucza próbkę zamiast wymyślać czas.

## Odniesienie podczas oczekiwania

Dla trwającego wywołania odczyt pokazuje czas, który upłynął, średnią historyczną i empiryczny pozostały czas: średnią z reszt tych zakończonych prób, które trwały dłużej niż bieżący czas oczekiwania. Gdy bieżące oczekiwanie przekracza wszystkie pomiary, prognoza staje się nieznana i UI pokazuje przekroczenie zakresu odniesienia. Wartość nigdy nie jest gwarancją zakończenia ani dowodem zdrowia providera.

Budżet misji oraz deadline wywołania są niezależne i niezmienne. Statystyki nie modyfikują LPCL, admission, lease, efektów, timeoutów ani polityki ponawiania. Anulowanie zamyka aktywną obserwację jako wykluczoną; późny receipt nie nadpisuje jej sukcesem. Wynik nieznany wymaga istniejącego readbacku, a nie nowej inferencji. Odczyt statystyk jest bez efektów wykonawczych.

## Kwalifikacja

Testy obejmują dokładny błędny JSON z natywnej odpowiedzi, zachowanie danych po konwersji, negatywne typy, duplikaty JSON, matematykę średniej/percentyla/reszty, rozdzielenie bindów, odrzucenie timeoutów, restart, deduplikację i import receipt. Test przepływu obejmuje dwa zadania LOCAL przy verification jako tekst, następnie ocenę i rzeczywisty zapis do izolowanych plików. SaaS/LOCAL w tych testach mają kontrolowane granice HTTP. Raport oddziela je od nowego live SaaS. Stan instalacji użytkownika jest odczytywany; zapis projektu wykonuje właściciel przez -Apply.
