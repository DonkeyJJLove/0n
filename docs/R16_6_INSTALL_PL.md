# R16.6 — aktualizacja i test polecenia

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Paczka aktualizuje dokładne instalacje R16.5.1, zachowując workspace, logowanie, pliki użytkownika i historię. Nieznane zmiany plików są zgłaszane, nie nadpisywane. Archiwum zawiera źródła UTF-8, bez plików EXE, DLL, PS1 i PYC. Instalator nie wysyła pytań i nie uruchamia aplikacji.

1. Zatrzymaj run_studio.py przyciskiem Stop w PyCharm. Zakończ broker tego projektu przez Zakończ; X jedynie ukrywa okno. Samo zamknięcie karty nie zatrzymuje serwera. Instalator sprawdza też pozostawiony gateway runtime_gateway.py. Jeśli pokaże PID, zatrzymaj wskazane procesy tego projektu w Menedżerze zadań; nie kończ wszystkich procesów Python ani cudzych usług.
2. Rozpakuj ZIP w Downloads, poza katalogiem 0!n. Otwórz PowerShell w katalogu z APPLY_R16_6.py.
3. Opcjonalny plan bez zmian:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6.py
```

4. Zastosuj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6.py -Apply
```

5. Uruchom run_studio.py i odśwież stronę Ctrl+F5. Dokładny znany profil runtime zostanie zaktualizowany z kopią; profil zalogowanej przeglądarki pozostaje ten sam. Nie otwieraj logowania, jeśli sesja jest już rozpoznana.
6. Zaznacz bieżący plik run_studio.py. W Backend / komunikacja → Rozwój gałęzi użyj nowego opisu, wybierz „SaaS → worker LOCAL → zapis plików”, wpisz `Dodaj komentarz: Coś tam`, opcjonalnie sprawdź podgląd i naciśnij „Wykonaj w tle”. Ten przycisk obejmuje zapis wskazanych plików, nie tylko pytanie o plan. Poprzednie misje pozostają historyczne i nie zmieniają trybu.
7. Oczekiwany wynik to „Zmiana zapisana i sprawdzona”, sześć etapów, różnica pliku i potwierdzenia zapisu/odczytu. Sam READY połączenia nie jest tym wynikiem. „Przywróć zmienione pliki” używa istniejącego właściciela źródeł.

Worker używa wyłącznie skonfigurowanego modelu lokalnego (na obecnym hoście 8772), bez przełączenia na SaaS. Automatyczny zapis obsługuje Python i JSON; zakres do czterech plików, łącznie do 5400 znaków pełnego kodu i ścieżek. Dla większych gałęzi użyj trybu „Tylko plan rozwoju”. Modele nie zlecają poleceń powłoki. Odpowiedź SaaS zawiera zlecenie, nie kod do wykonania w powłoce.

Przy niepewnym zapisie użyj „Uzgodnij wynik workera”: czyta istniejący pakiet i potwierdzenia; nie ponawia SaaS ani modelu lokalnego. Brak trwałego wyniku modelu pozostaje niepewny. Niezgodna składnia, zakres, SHA lub niejednoznaczny fragment zatrzymują zapis. Zlecenie dodania komentarza wymaga dodatkowo niezmienionego AST Python.

W Diagnostyka dostępna jest karta Worker LOCAL. Zdarzenia nie zawierają promptu, treści kodu ani tokenów. Cały kontekst i odpowiedzi dostępne są w powiązanych artefaktach misji.

Wycofanie: instalator wypisze katalog kopii. Z tego samego katalogu paczki:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6.py -RollbackBackup 'DOKLADNA_SCIEZKA_KOPII' -Apply
```

Potwierdzono rzeczywiste wnioskowanie modelu gpt-oss-20b na 8772, weryfikację jego wyniku i zapis/odczyt/restore w kopii izolowanej. Nowego pełnego przebiegu przez zalogowaną sesję ChatGPT na Windows jeszcze nie potwierdzono. Wyniki kontroli znajdują się w WYNIK_TESTOW.json i reports/r16_6.
