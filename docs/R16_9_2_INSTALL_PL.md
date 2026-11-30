# R16.9.2 — instalacja i próba odbiorcza

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wersja: `0.16.9.post2`, panel: `16.9.2-rc1`. Pakiet aktualizuje dokładną bazę R16.9 albo R16.9.1. Zawiera również poprawki odczytu poprzedniej wysyłki z R16.9.1.

## Instalacja

1. Zatrzymaj `run_studio.py` w PyCharm i zakończ proces brokera tego projektu. Zamknięcie karty przeglądarki pozostawia backend uruchomiony. Instalator wskaże pozostałe procesy przed zapisem.
2. Rozpakuj `LION_FIX_R16_9_2.zip` do osobnego folderu w Downloads.
3. Otwórz PowerShell w folderze zawierającym `APPLY_R16_9_2.py` i wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_2.py -Apply
```

Wywołanie bez `-Apply` wyświetla plan. Plik `.py` uruchamia interpreter Pythona. Instalator weryfikuje bazę i konflikty, tworzy kopię zmienianych plików, a manifest zapisuje na końcu. Dane workspace, historia misji, lokalna konfiguracja modelu i sesja logowania są zachowywane.

4. Uruchom Studio i przeładuj panel przez **Ctrl+F5**. Sprawdź wersję `16.9.2-rc1`.

## Zadanie ze zrzutu: wynik LOCAL wymagający odczytu

Dla historycznego błędu `RUNTIME_MODEL_OUTPUT_TRUNCATED`:

1. Otwórz dotychczasowe zadanie i wybierz **Odczytaj wywołanie LOCAL**. Aplikacja sprawdzi dokładny zapis wcześniejszego wywołania. Utracona w poprzedniej wersji treść odpowiedzi pozostaje niedostępna; odczyt potwierdza przyczynę odrzucenia.
2. Po potwierdzeniu znanego błędu wybierz **Przygotuj nowy zarys**. Następca zachowuje opis, wybrane źródła i odwołanie do poprzednika. Sprawdź pokazany zakres.
3. Wybierz **Rozpisz lokalnie**. Nowy program ma fazę zarysu i fazę korekty. Przy prawidłowej pierwszej odpowiedzi korekta przechodzi bez inferencji. Przy znanym błędnym wyniku wykonuje jedną odrębną próbę korekty.
4. Po stanie **Zarys gotowy** wybierz **Uruchom flotę**. To oddzielny krok planowania SaaS i wykonania zadania.

Jeżeli przy odczycie nie ma dokładnego potwierdzenia wcześniejszej próby, panel zachowuje stan niepewny z przyczyną. Zakończenie wywołania lokalnego i zakończenie poprzedniego oczekiwania SaaS są osobnymi operacjami.

## Nowe zadania

Zaznacz artefakt, wpisz zmianę i wybierz **Rozpisz lokalnie**. Panel pokazuje aktywną próbę, budżet oraz stan wyniku. Zarys jest krótką interpretacją celu; pełny plan implementacji nadal sporządza SaaS.

Budżet zarysu obejmuje maksymalnie dwie odrębne inferencje: żądane limity odpowiedzi 2048 i 4096 tokenów, łącznie najwyżej 6144. Runtime mierzy rzeczywistą pojemność kontekstu i zapisuje limit efektywny. Obie próby mają wspólny termin. Trzecia próba nie uruchamia się. Po utracie potwierdzenia dostępny jest odczyt dokładnie tej próby; odczyt nie generuje nowej odpowiedzi. Gdy odczyt przywróci znany odrzucony wynik pierwszej próby i pozostał czas, akcja **Dokończ korektę LOCAL** uruchamia dopuszczoną fazę korekty.

Plan SaaS, zadania workerów, deterministyczna kontrola, recenzja SaaS oraz zapis przez SourceWorkspace zachowują osobne wyniki i potwierdzenia. Sam zarys ani receipt modelu nie są potwierdzeniem wykonania zmiany.

## Jak ocenić próbę

Na małym przypiętym pliku zleć konkretną zmianę. Sprawdź kolejno poprawny zarys, plan SaaS, zadanie workera, wynik kontroli, ocenę i odczytaną zmianę pliku. Przy błędzie zachowaj identyfikator misji oraz panel przyczyny i potwierdzeń. Nie trzeba usuwać poprzednich misji.

Testy wydania oraz ich ograniczenia są w `reports/r16_9_2/validation.json` i osobnym raporcie QA. Testy kontrolowanych odpowiedzi HTTP sprawdzają mechanikę procesu; rzeczywista odpowiedź modelu oraz pełny obieg SaaS wymagają próby po instalacji.

Znana granica tej wersji: przerwanie procesu podczas pracy workera, po zapisaniu jego propozycji, lecz przed zamknięciem fazy, może nadal zatrzymać misję w stanie nieznanym. Ta ścieżka wymaga nowej, osobno dopuszczonej misji; aplikacja nie powtarza samoczynnie inferencji ani nie zapisuje propozycji bez recenzji. Odzyskiwanie zarysu LOCAL i odczyt dokonanego zapisu pliku mają osobne, sprawdzone ścieżki.

Obieg SaaS wymaga również dostępnego transportu zwrotnego. Dostępność lokalnych portów i poprawny zarys LOCAL nie potwierdzają działania tego transportu; bieżącą obserwację hostów opisuje raport QA.

## Cofnięcie plików aktualizacji

Instalator zapisuje kopię poprzednich plików i dziennik. W razie potrzeby użyj opcji `-RollbackBackup` z pełną ścieżką folderu kopii wskazaną po instalacji. Bez `-Apply` otrzymasz plan cofnięcia; dodanie `-Apply` wykona ten plan. Cofnięcie dotyczy plików źródłowych tej aktualizacji; nie usuwa historii misji ani już wykonanych zmian zadaniowych. Sprawdzenia rollbacku i kompensacji zapisu są opisane osobno w raporcie QA.
