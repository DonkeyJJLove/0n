# R16.9.9 — rzeczywisty brak i dopuszczony następny krok

Aktualizacja dotyczy rozpoznania blokady oraz przejścia do właściwej operacji. Zachowuje skończony kontrakt wyjścia `FINITE_WORKER_FRAMES_V1` i jawne kontynuacje R16.9.8. Nie zmienia modelu, konfiguracji runtime, cookies ani limitów w celu zamaskowania innego rodzaju braku.

Ogólny komunikat dotyczący workera nie wystarcza do stwierdzenia, że bieżąca runda wywołała model lub wyczerpała jego wyjście. Runda może zatrzymać się podczas sprawdzania wejścia, zanim powstanie jej pierwsza dopuszczona próba. Nie usuwa to wcześniejszych prób i wyników. W analizowanym przypadku pierwsza propozycja LOCAL oraz recenzja już istniały; kontrola wejścia drugiej rundy próbowała stosować pierwotne przypięcie absolutnego zakresu do zmienionego kandydata. Stan misji, runda, typed needs, etap, liczba prób i istniejące dowody muszą prowadzić do tego samego rozpoznania.

Polityka `VERIFIED_CANDIDATE_RANGES_V1` wiąże zakresy źródeł korekty z ponownie sprawdzonym kandydatem. Dotyczy nowych programów oraz osobno przygotowanej kontynuacji zachowanej korekty. Nie zamienia dowolnego tekstu lub nieaktualnego hasha w nowy zakres i nie zmienia po cichu umowy starego programu. Kandydat, jego pochodzenie i aktualne źródła muszą pozostać zgodne z dopuszczonymi przypięciami.

`KNOWN_ANCHOR_FEEDBACK_V1` jest jawnym kontraktem nowego programu dla znanego błędu kompletnej propozycji. Gdy dokładna kontrola zwróci `NOT_FOUND` lub `AMBIGUOUS`, model może otrzymać ten wynik i poprawić propozycję w drugiej z dwóch już przewidzianych prób danej jednostki. Nie powstaje dodatkowa próba, większy limit ani przybliżone dopasowanie kodu. Zapis nadal wymaga dokładnej, jednoznacznej kotwicy względem przypiętego szkicu oraz późniejszych kontroli i recenzji. Nieustalony wynik wywołania nadal wymaga odczytu istniejącej próby; nie jest błędem uprawniającym do takiej korekty. Starsze programy zachowują dotychczasowy kontrakt.

Pierwsza rzeczywista próba LOCAL podczas przygotowania R16.9.9 zwróciła kompletną propozycję z nieprawidłową kotwicą. Została zachowana jako `KNOWN_REJECTED`; nie potwierdziła ukończenia zadania i nie została zastosowana do źródeł. Późniejsze próby mają własne wyniki, a raport wydania musi rozliczać wszystkie rzeczywiste wywołania zamiast przedstawiać pierwszy probe jako `PASS`.

| Stan | Co trzeba rozróżnić | Dalsze działanie |
| --- | --- | --- |
| `NEEDS_SOURCE` | Wskazany plik lub zakres nie jest dostępny albo jego przypięcie nie odpowiada podstawie bieżącej rundy; liczba prób tej rundy może wynosić zero. | Odczytaj konkretną potrzebę, aktualny zakres i zachowaną podstawę korekty. Uzupełnienie lub kontynuacja musi przejść przez operację udostępnioną przez backend i jej przypięcia. |
| `NEEDS_VERIFICATION` | Kandydat jest zachowany, lecz brakuje wymaganego dowodu. | Jeśli backend na to pozwala, przygotuj i jawnie uruchom osobny program weryfikacji zachowanego kandydata. |
| `OUTCOME_UNKNOWN` | Istniejąca próba nie ma ustalonego wyniku. | Odczytaj jej dokładną tożsamość i zapis właściciela; nie powtarzaj inferencji. |
| `NEEDS_CAPABILITY` | Brakuje wskazanego wykonawcy lub dopuszczonej zdolności, ewentualnie konkretnego budżetu. | Odczytaj nazwę i zakres braku. Dodanie źródeł lub ogólne ponowienie nie tworzy wymaganej zdolności. |

Operacja przygotowania i operacja startu pozostają odrębne. Widoczność przycisku nie zastępuje dopuszczenia backendu. UI korzysta z aktualnego `can_prepare`, `can_start`, `can_readback` i odpowiednich przypięć programu; nie wyprowadza prawa do wykonania ze słowa „worker”, aktywnej karty ani tekstu błędu. Jeżeli zachowany program dochodzi do `NEEDS_VERIFICATION`, jego pochodzenie nie powinno przesłaniać dopuszczonej operacji weryfikacji.

Zachowaną misję można odczytać w **Backend / komunikacja → Funkcje → Misja rozwoju → Zapisane misje… → Odczytaj stan**. Dopuszczone **Przygotuj kontynuację workera** tworzy podgląd; dopiero **Uruchom kontynuację workera** rozpoczyna nowy program. Ta ścieżka zachowuje plan i istniejący kandydat drugiej rundy. Dalsze działanie dla `NEEDS_VERIFICATION` pozostaje operacją weryfikacji wskazaną przez backend.

Zachowana misja, plan, kandydat, przypięcia źródeł i dowody nie są usuwane podczas aktualizacji. Wyjaśnienie blokady nie przyznaje nowego zakresu, nie przedłuża dawnego deadline i nie uruchamia kolejnej próby. Nowa praca wymaga właściwego programu i jawnego startu. Nieustalony wynik wysyłki nadal wymaga dokładnego odczytu, nawet jeśli inny ekran proponuje dalsze działanie.

Kontrola składni, zarejestrowany tester, ocena SaaS oraz dopuszczenie i odczyt zapisu pełnią różne role. Samo przejście do następnego stanu nie oznacza spełnienia celu operatora. `PASS` testera obejmuje opisane przez niego przypadki. Aktualizacja nie jest ogólnym wykonawcą dowolnych testów lub poleceń wygenerowanych przez model.

Kwalifikacja wydania znajduje się w `reports/r16_9_9/validation.json`. Odczyt rzeczywistej zatrzymanej misji potwierdza zapisany stan i istniejące dowody. Testy kontraktów oraz UI z kontrolowanymi odpowiedziami potwierdzają sprawdzone przejścia. Nie należy przedstawiać ich jako nowego pomyślnego obiegu z żywym SaaS ani jako gwarancji realizacji wszystkich możliwych zadań.
