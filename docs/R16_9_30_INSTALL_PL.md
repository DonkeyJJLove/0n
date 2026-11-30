# R16.9.30 — instalacja i dalsze testy

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Pakiet aktualizuje osiem dokładnych wariantów R16.9.29 do R16.9.30. Uwzględnia manifest `77a86b5315ff6d94e903e04ee880cbeb39e64c94b84979b4ab5a6615f2c00911`, odczytany z bieżącej instalacji 0!n, i zachowuje przypięty własny `run_studio.py`. Inna lokalna edycja pliku zarządzanego zatrzymuje instalację przed zapisem.

1. Rozpakuj ZIP do osobnego katalogu w Downloads, poza projektem 0!n. Otwórz PowerShell w katalogu zawierającym `APPLY_R16_9_30.py`.
2. Sprawdzenie bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_30.py
```

3. Zatrzymaj `run_studio.py` w PyCharm i zamknij broker tego projektu. Zamknięcie samej karty przeglądarki nie zatrzymuje backendu. Wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_30.py -Apply
```

4. Uruchom Studio, odśwież UI przez Ctrl+F5 i sprawdź wersję `16.9.30-rc1` w `/api/health`. Uruchom nowe zadanie z formularza. Stare misje zachowują wyniki i stan; instalator ich nie wznawia ani nie usuwa.

Plik `.py` uruchamia Python, a nie `powershell.exe -File`. Bez `-Apply` powstaje wyłącznie odczytowy PLAN. Instalator zachowuje kopię zmienianych plików, sprawdza miejsce przed zapisem i zapisuje `MANIFEST.json` jako ostatni plik. Nie zatrzymuje procesów. Nieudany zapis uruchamia kompensację, a ponowne zastosowanie tego samego pakietu jest idempotentne. Instalację wykonuj w zwykłym kontekście właściciela projektu, nie jako SYSTEM.

Workspace, historia misji, konfiguracja modeli, własny launcher i pliki użytkownika spoza manifestu pozostają zachowane. Paczka zawiera tekstowe źródła oraz instalator Python; nie zawiera EXE, DLL ani PS1. Nie zmienia ustawień antywirusa. Wykluczony historyczny fixture HTML nie jest odczytywany, kopiowany ani wymagany.

## Co sprawdzić

Końcowe źródła przeszły 672 metody Linux, 640 metod Windows, sześć natywnych kontroli i cztery świeże zadania LOCAL w odizolowanych projektach: dwa niezależne wykonania licznika, nowy moduł Python i obliczenie danych. Zmiany źródeł zapisano i potwierdzono niezależnym sprawdzeniem po zapisie. Aktualny SaaS i produkcyjny manipulator nie były przedmiotem tej końcowej serii. Po instalacji rozpocznij własne nowe zadanie; wcześniejsze misje pozostają historią.

W poprzednim rzeczywistym przebiegu formularz nie przekazywał gotowego identyfikatora wyniku ani kryteriów odbioru. Model tworzył oddzielne tożsamości implementacji i jej dowodu; walidator poprawnie odrzucał takie powiązanie. R16.9.30 wprowadza zgrupowany pierwszy plan: praca i jej późniejsza weryfikacja należą do tego samego wyniku, a właściciel agendy wyprowadza ich identyfikatory i zależności. Pełna propozycja modelu i wynik kompilacji pozostają w archiwum wywołania. Kompilacja planu nie oznacza wykonania zadania ani uzyskania dowodu.

Nowa reprezentacja narzędzi ogranicza także powtarzane odczyty kompletnego wejścia i podaje właściwy format odkrywania zdolności oraz sprawdzeń. Reprezentacja wskazuje też rzeczywiste katalogi, strony odkrywania, istniejące wskaźniki artefaktów i typy danych. Osobna rola może zaprojektować sprawdzenie DATA, ale nie może sama uznać go za wykonane ani tworzyć wyniku poza swoim kontraktem. Nie zastępuje to poprawnego rozumowania modelu. Trzy nieudane pośrednie próby LOCAL pozostają w QA wraz z pełnymi odpowiedziami; nie są przenoszone do wyników zaliczonych po zmianie kodu.

Osobna ramka rejestracji rozdziela istniejące operacje od dopuszczenia w bieżącej roli. Model planujący widzi, że worker istnieje, oraz warunki jego późniejszego użycia. Sama bezpodstawna deklaracja braku zarejestrowanej operacji nie kończy misji; model musi uwzględnić aktualny warunek albo wskazać rzeczywiste ograniczenie. Żaden z tych opisów nie uruchamia operacji ani nie nadaje prawa zapisu.

Agenda podaje też wymagane, lecz jeszcze niepozyskane ścieżki i dokładny odczyt u właściciela. Zachowanie niezmienianego pliku nie wymusza jego edycji. Dostępność checkera jest oceniana na bieżącym kandydacie, z jawną diagnostyką odmowy; nie jest to sprawdzenie zachowania. Znane odrzucenie formatu odpowiedzi dostawcy przechodzi granicę kontrolera bez potwierdzenia inferencji wyłącznie przy dokładnej tożsamości, kompletności i zgodnych pokwitowaniach.

Nowe zadania formularza jawnie włączają `MODEL_PLAN_REVIEW_V1`. Odrębna rola modelu sprawdza rozkład celu przed konstrukcją, proponuje jawną rewizję albo zachowuje ocenę dokładnego planu. Ocena nie zastępuje dowodu, recenzji kandydata ani prawa publikacji. Po rewizji wymagana jest aktualna ocena, w tym samym globalnym budżecie. Stare misje nie otrzymują tej polityki wstecznie. W nowym zadaniu sprawdź osobno ocenę planu, rzeczywistą pracę workera, sprawdzenie kandydata, publikację i odczyt wyniku.

FAIL sprawdzenia powinien wrócić do rozróżnienia błędu implementacji i założenia testowego. Projektant może zlecić właściwemu workerowi naprawę tego samego wyniku, przekazując bieżący kontrprzykład oraz dokładne referencje oryginalnych bajtów. Jawnie skorygowana generacja błędnego testu wymaga rewizji związanych obowiązków, nowej konfiguracji i rzeczywistego PASS; historyczny FAIL nadal widzi końcowy krytyk. Znany, kompletny błąd formatu `peg-native` HTTP 500 jest odrzuceniem wyjścia dostawcy bez automatycznej powtórki i bez twierdzenia, że zaobserwowano odpowiedź modelu.

Dokładny zakres zaliczonych i niezaliczonych testów podaje `WYNIK_TESTOW.json` oraz osobny raport QA. Poprawne utworzenie planu jest odrębnym wynikiem od działającego kodu, niezależnej weryfikacji, publikacji i aktualnej wymiany z SaaS. Pakiet nie deklaruje rozwiązania każdego zadania.

Historia QA zachowuje również trzy sukcesy pośredniego zamrożenia 744 oraz nieudaną świeżą powtórkę na tych samych bajtach. W powtórce kandydat przeszedł sprawdzenie zachowania, ale błędnie zaplanowany dodatkowy DATA i późniejsze ucięcie odpowiedzi zatrzymały publikację. Nie należy odczytywać tej kontroli kandydata jako ukończonego zadania. Późniejsze źródła wymagają własnych aktualnych testów.

Historia 747 zachowuje dwa sukcesy i dwie porażki świeżych zadań, mimo zaliczenia szerokich testów Linux i Windows. Pierwszy licznik nie został opublikowany po prawidłowo wykrytej destrukcyjnej propozycji workera; oddzielna powtórka przeszła. Próba DATA otrzymała dokładny błąd formatu wyjścia HTTP 500 bez obserwacji końcowej odpowiedzi modelu. Aktualnej kwalifikacji nie wolno wyprowadzać wyłącznie z zaliczonych przykładów tej serii.

W historii 750 trzy z czterech zadań przeszły, lecz nowy moduł zatrzymał się po pomyleniu ograniczeń roli planowania z brakiem workera. Pełne źródła 750, wyniki 645/613 testów Linux/Windows oraz dokładne widoczne wejście tej porażki są zachowane jako historia. Bieżąca poprawka wymaga nowej pełnej serii na swoich bajtach.

Seria 751 zachowuje wynik 2/4. Nowy moduł utknął na błędnie zaplanowanym obowiązku odczytu niezmienianego README, zanim uruchomiono checker. Powtórka licznika została zatrzymana przy zgłoszeniu znanego błędu formatu dostawcy, ponieważ warunek kontrolera wymagał zaobserwowanej inferencji. Tożsamość publicznego żądania pozostała zachowana; nie potwierdzono odpowiedzi modelu i nie odtwarzano żądania. Zaliczonych 651/619 metod Linux/Windows nie należy przedstawiać jako ukończenia tych zadań.

Dla mieszanych wyników budowniczy DATA otrzymuje także bieżący kandydat źródłowy i rzeczywiste fakty sprawdzeń. Dołączony adapter czystych funkcji Python obserwuje wyłącznie ograniczony podzbiór IR i zadeklarowane próbki; nie uruchamia dowolnego kodu projektu i nie jest pełnym środowiskiem CPython. Zakres oraz ograniczenia opisuje `docs/R16_9_30_INITIAL_PLAN_PL.md`.

Do ponownego badania całego mechanizmu dołączono `docs/R16_9_30_AUDIT_PROMPT_PL.md`. Prompt wymaga porównania surowych archiwów, rzeczywistych kontraktów i przejść stanu oraz odróżnienia przyjęcia planu od ukończonego zadania.

## Rollback

Po zatrzymaniu Studio i brokera użyj rzeczywistej ścieżki kopii wypisanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_30.py -RollbackBackup 'C:\Users\OPERATOR\PycharmProjects\0!n\.lion-upgrade-backups\SCIEZKA_Z_WYNIKU' -Apply
```

Rollback bez `-Apply` pokazuje PLAN. Późniejsza lokalna edycja zarządzanego pliku blokuje jego przywrócenie, aby nie nadpisać nowej pracy.
