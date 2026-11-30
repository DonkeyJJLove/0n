# R16.7 — kontrakt wykonania i zakres dowodu

## Usterka

Zgłoszona misja R16.6.5 odebrała plan SaaS i rzeczywistą inferencję LOCAL. Jej recenzja zatrzymała się na `CANONICAL_BROKER_QUESTION_8000_LIMIT`: producent gateway dodawał całą wcześniejszą historię do nowego pytania. Sam bieżący tekst recenzji miał 3878 znaków. Limit dotyczył całej koperty, a testy poprzednika nie odwzorowywały rosnącej historii.

Nowy adapter V4 działa wyłącznie dla jawnie oznaczonych tur Studio. Do pytania dołącza dokładne bieżące dane i digest wcześniejszej historii, zachowując pełny dziennik kanoniczny i tę samą rozmowę SaaS. Inne klienty gateway zachowują dotychczasowy kontrakt. Ostateczna koperta nadal musi zmieścić się w 8000 znaków; przekroczenie odmawia wysyłki, nigdy nie ucina treści.

## Istniejący właściciel procesu

Flota korzysta z dotychczasowego HelpMission i kanonicznego drivera faz, Hub, CanonicalSaaSBroker, ingress, Node i transportu `CHATGPT_SENTINELX_MCP`. Nie ma nowego globalnego schedulera ani zastępczego kanału. Pierwszy jawny start wiąże zakres, SHA źródeł, budżet, program i lokalny endpoint. Artefakty floty i dronów oraz uczestnicy bindu powstają przed pierwszym pakietem SaaS.

Koordynator i architekt SaaS tworzą pełny plan, zadania konstruktorów LOCAL mają jawne `depends_on`, a recenzent ocenia złożony wynik. Role są odrębne logicznie; nie oznaczają odrębnych modeli, hostów ani niezależnego eksperymentu. Udostępniony endpoint LOCAL może obsługiwać wiele osobnych wywołań.

## Dane i budżety

| Zakres | Wartość domyślna / granica |
|---|---|
| Misja | 60 min; jawnie 10–120 min przez API, 30/60/120 min w UI |
| Zadania / konstruktorzy | 4, wybór 1–8 |
| Równoległe wywołania LOCAL | 2, wybór 1–4 |
| Jedna tura planu i recenzji | 600 s; wybór 120/300/600 s w UI |
| Jedno zadanie LOCAL | 300 s; limit przekazywany do HTTP, maks. 600 s |
| Bieżący pakiet danych | 2200 znaków fragmentu; pełna koperta kontrolowana oddzielnie |
| Pakiety na etap | do 128 domyślnie, wraz z pytaniem końcowym; API maks. 256 |
| Wejście etapu | 256000 bajtów; API maks. 512000 |
| Wynik planu i zbiorcze wyniki LOCAL | 192000 bajtów; API maks. 384000 |
| Źródła | 1–16 bieżących plików Python/JSON, do 5000 znaków pliku ze ścieżką |
| Kontekst jednego workera | maks. 4 pliki i 5000 znaków łącznie; cały prompt maks. 8000 |
| Wyjście jednego LOCAL | 2048 tokenów i 48000 bajtów; `finish_reason=length` z treścią jest błędem |

Limity są częścią przypiętego programu. Odczyt nie przedłuża czasu. Liczba workerów jest granicą, nie poleceniem sztucznego dzielenia prostego komentarza. SaaS może poprawnie wybrać jedno zadanie albo wiele. Treść nie jest obcinana. Dane większe od jednego pytania są dzielone bezstratnie; każde potwierdzenie musi pasować do digestu części. Digesty w odpowiedzi modelu są kontrolą kontraktu, nie dowodem niezależnej oceny semantycznej.

## Wykonanie i zapis

Walidacja odrzuca zadania poza zakresem, cykle, nieznane zależności i równoległe prawa do tego samego pliku. Zadania zależne otrzymują wirtualny wynik poprzedników; źródła projektu nadal pozostają niezmienione. Zadania niezależne mogą wykonywać się równolegle. LOCAL nie otrzymuje narzędzi ani poleceń powłoki.

Każde wywołanie ma własną tożsamość, digest zlecenia i rzeczywiste potwierdzenie inferencji. Aplikacja sprawdza SHA, jednoznaczne podmiany, składnię i warunek komentarza/AST. Do recenzenta trafiają pełne wersje przed/po, zadania i rzeczywisty stan kontroli. `APPROVE` bez findings/unverified dopuszcza wyłącznie dokładnie oceniony bundle. Istniejący FunctionalChanges/SourceWorkspace zapisuje i niezależnie odczytuje pliki. Kontrola składni i opinia SaaS nie są wykonaniem testów zachowania.

Wyniki faz kanonicznych zawierają referencje i digesty pełnych trwałych wyników, aby wielozadaniowa implementacja nie przekroczyła limitu małego checkpointu przez kopiowanie kodu. Anulowanie nie czeka na inferencję trzymającą zamek fazy; spóźniony wynik jest odgradzany przez wycofany epoch. Po nieznanym wyniku nie ponawia się modelu. Jawne wznowienie dotyczy wyłącznie tego samego potwierdzonego niewysłanego żądania, z dotychczasowym terminem.

## UI i kwalifikacja

Istniejący panel zawiera zwartą siatkę ról, zależności zadań, inspektory, licznik pakietów i czas. Animacja oznacza obserwowane oczekiwanie/inferencję i wyłącza się dla misji zakończonej; respektuje ograniczenie animacji systemu. Nie powstaje osobna podstrona.

Raport wydania rozróżnia testy produkcyjnych właścicieli procesu z kontrolowanym SaaS/LOCAL, odczyt realnej usterki oraz pełny nowy przebieg zalogowanego SaaS. Ten ostatni wymaga instalacji i jawnego uruchomienia nowej misji. Stare programy i konfiguracje pozostają w historii; nie są przepisywane na nowy kontrakt.
