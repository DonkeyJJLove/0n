# R16.9.25 — od rozważania do kandydata i materializacji

Rozwijamy ogólną maszynę rozwiązywania problemów. Przebudowa nie rozpoznaje nazw
manipulatora, zadań CSS ani określonych tekstów poleceń. Wybór działania pozostaje
decyzją modelu w jednej adaptacyjnej agendzie Tygrysa: problem, hipoteza,
kontrhipoteza, rozstrzygające sprawdzenie, zaobserwowany wynik i zmiana strategii.
Dotychczasowy HelpMission zarządza uruchomieniem i fazami, a SourceWorkspace zapisem.

## Rzeczywisty kontrprzykład

Odczytano dokładny publiczny wynik wywołania
`tiger-2da3e437f24645f3614904cf297d7d374d8e7f14` z archiwum operatora.
SaaS zakończył odpowiedź; zachowany transport wskazuje jeden send i przypięty wątek.
Lokalny walidator odrzucił pełną decyzję przez `core.order` dłuższe niż 500 znaków.
Wcześniejsze kroki pokazały utratę znanego indeksu źródeł, błędne adresy obserwacji,
zgadywanie ścieżek oraz rekurencyjne odczyty dużych wyników. Do workera nie doszło.
Fixture regresji zawiera publiczny końcowy JSON, bez prywatnego toku rozumowania.

## Zmiany wspólne dla rodzin problemów

1. Opis znaczenia ma jeden budżet całej odpowiedzi, 96 000 bajtów. Nie ma
   odrębnego limitu zdania, który unieważnia poprawną operację. Pełny opis pozostaje
   zachowany. Pola działania, argumenty, ścieżki, tożsamości i katalog pozostają typowane.
2. LOCAL i SaaS dostają adresy z tej samej przestrzeni `context.read`.
   `/input_context` wskazuje pełne wejście; `/observations/<dokładny-id>/result`
   rzeczywisty wynik. Duży obiekt zwraca indeks pól, a teksty i tablice przyjmują
   `offset` i `limit`. Wybrane ścieżki źródeł nie znikają wraz z dużym opisem UI.
3. Odkrywanie źródeł pokazuje ścieżki i status obserwacji, zamiast samego `null`.
   Zmiana nazwy roli, błąd walidacji ani ponowny odczyt archiwalnego faktu nie tworzą
   nowego dowodu odblokowującego powtarzanie działania. Nowy kandydat lub rzeczywista
   nowa obserwacja zmieniają podstawę decyzji.
4. `source.worker` jest osobnym portem propozycji. Koordynator wybiera zadanie,
   rolę, LOCAL/SaaS, artefakt kandydata i do czterech dokładnych zakresów źródeł.
   Właściciel odczytuje i przypina wejścia oraz wersję szkicu przed inferencją.
   Model zwraca małe kotwice `{source_index,old_text,new_text}`; ścieżki, hashe
   i zlecenie wiąże aplikacja przez istniejący kontrakt kompaktowego patcha.
5. Wszystkie kotwice są weryfikowane na tej samej pełnej podstawie, także poza
   pokazanym oknem. Nakładanie zmian, niejednoznaczność, zmiana źródła podczas
   inferencji, błędna składnia i obce pola odrzucają całą propozycję bez częściowego
   kandydata. Można tworzyć nowe pliki i poprawiać istniejące szkice.
6. Wynik workera jest propozycją, nie zapisem ani dowodem działania funkcji.
   Obowiązują aktualne kryteria odbioru, zarejestrowane weryfikatory,
   odrębna krytyka i zapis planów przez SourceWorkspace z odczytem rezultatu.
   Uwagi krytyka wracają do tej samej agendy; nie oznaczają nowej pętli źródeł.
7. Znana odmowa limitu wejścia SaaS może przenieść rolę rozważającą lub krytyka
   do LOCAL z pełnym wejściem, zanim powstanie zlecenie transportowe.
   Niejednoznaczna wysyłka nadal wymaga odczytu tego samego wywołania.
   Rozdzielenie transportu i walidacji dotyczy również workera.

## Granice i dalsza rozbudowa

Prompty obu lokalizacji pozostają LPCL/1.2. Wygenerowany kod lub nazwa zdolności
nie stają się automatycznie nowym wykonawcą. Czyste operacje można komponować,
a brakującą implementację wytworzyć jako sprawdzany kandydat źródeł. Rejestracja
nowego rodzaju efektu wymaga właściwego właściciela i kontraktu wykonawczego.

Kontroler wykonuje po jednej operacji z agendy; role logiczne nie są deklaracją
równoległych procesów systemowych. Recenzja modelu nie dowodzi zachowania UI.
`goal_verified` wymaga jawnych kryteriów potwierdzonych aktualnymi obserwacjami;
bez nich użyteczny wynik może być zachowany z `goal_verified=false`.

Wersja nie zmienia terminów starych misji, nie powtarza wysyłek i nie kasuje historii.
Kontrprzykłady są danymi regresji, a nie szczególnymi regułami produkcyjnego kontrolera.

## Uzupełnienia po próbie z rzeczywistym LOCAL

Koordynator otrzymuje małe aktualne treści kandydatów, nie tylko hashe.
Worker może zwrócić pustą propozycję, jeśli szkic już zawiera żądaną zmianę;
to informacja INFER, bez potwierdzenia celu i bez zapisu. Wskazane
`context_refs` przekazują pełne wybrane dane, np. konkretną uwagę recenzenta
z `/problem/last_review/value/findings/0`. Odmowa limitu nie obcina tych wejść.
Znana odmowa SaaS przed wysłaniem pozwala wrócić do LOCAL w tej samej agendzie;
wynik nieznanej wysyłki nadal nie pozwala na taki skrót.

## Cykl życia wyniku jest obowiązkiem aplikacji

Po propozycji workera albo odpowiedzi bez dalszych zmian właściciel uruchamia
statyczne sprawdzenia i istniejące jawne predykaty odbioru. Bieżący kandydat
przechodzi do odrębnej recenzji i istniejącego protokołu publikacji. To przejście
ma jawny zapis `BOUND_RESULT_PROTOCOL`; nie jest przypisywane rozumowaniu modelu
ani nie omija limitu działań. Negatywna recenzja wraca do tej samej agendy,
a nie uruchamia ponownego zbierania całego projektu. Ten sam niezmieniony
kandydat nie powoduje automatycznie kolejnej identycznej recenzji.
Recenzent otrzymuje kontekst zadania i aktualne odczytane zakresy źródeł.
Znana odmowa sesji przed wysłaniem pozwala zmienić lokalizację recenzenta
wybranego przez aplikację; jawny wybór providera i nieznane wysyłki zachowują swoje granice.

## Recenzja: obserwacje, usterki i dowody

`findings` oznacza uwagi recenzenta, również pozytywne. Wymagane poprawki mają
osobne pole `blocking_issues`, a braki wymaganych dowodów — `unverified`.
Pozytywne uwagi nie blokują `APPROVE`. Puste pola blokad nie zastępują
aktualnych sprawdzeń ani odczytu zapisu. LOCAL otrzymuje typowaną gramatykę
tego kontraktu, jednakowo mierzoną przy preflight i wysyłaną do modelu.
Dawne niejednoznaczne `APPROVE` z nieklasyfikowanymi uwagami wymaga jednego
doprecyzowania przez recenzenta w globalnym budżecie; nie jest interpretowane
regexem ani zamieniane na polecenie ponownej pracy workera.
