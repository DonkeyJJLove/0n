# R16.9.4 — wymagania planu i kontrola odbioru

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Baza: R16.9.3 (`0.16.9.post3`). Wynik: `0.16.9.post4`, panel `16.9.4-rc1`.

1. Zatrzymaj Studio przyciskiem Stop w PyCharm i broker tego projektu.
2. Rozpakuj `LION_FIX_R16_9_4.zip` do Downloads, poza projektem.
3. Otwórz PowerShell w folderze zawierającym `APPLY_R16_9_4.py` i wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_4.py -Apply
```

Bez `-Apply` powstaje tylko plan. Uruchamiaj skrypt przez Python, nie `powershell -File`.
Instalator sprawdza bazę, tworzy kopię i zapisuje manifest na końcu. Przy konflikcie niczego nie nadpisuje. Nie kończy procesów ani nie zmienia profilu modelu, sesji, workspace i historycznych misji. Wykluczony historyczny fixture HTML nie jest czytany ani zawarty w paczce; nie są potrzebne wyjątki antywirusowe.

Po instalacji uruchom Studio, naciśnij Ctrl+F5 i sprawdź wersję. Utwórz nową misję dla `run_studio.py` z tym samym poleceniem: „Niech na końcu wykonania programu sporządzone zostanie jego podsumowanie.” Rozpisz lokalnie, następnie uruchom flotę. Podsumowanie końcowe dotyczy zakończenia `main()`, a nie momentu uruchomienia serwera.

Plan ma rozróżnić brak wejścia, planowany wynik i warunki odbioru. Dostępny kontrakt sprawdza raport czasu i wyniku w dziewięciu kontrolowanych przypadkach launchera. Model wybiera kontrakt jawnie, jeżeli pasuje do celu. Worker dostaje ten sam kontrakt. Brak koniecznego dowodu pozostawia kandydata i recenzję w stanie `NEEDS_VERIFICATION`, bez kolejnej korekty tylko z powodu braku testera i bez zapisu.

Stara misja z `COORDINATION_NEED_PATH` pozostaje niezmieniona. Paczka nie uruchamia ani nie powtarza jej żądań.

Cofnięcie: ten sam skrypt z `-RollbackBackup` i pełną ścieżką kopii podaną przez instalator; bez `-Apply` pokaże plan, z `-Apply` przywróci pliki. Przed cofnięciem zatrzymaj Studio i broker.

Zakres testów oraz ograniczenia: `reports/r16_9_4/validation.json`. Testy używają kontrolowanych odpowiedzi modeli i plików tymczasowych. Nowy obieg z rzeczywistym kontem SaaS wymaga próby po instalacji.
