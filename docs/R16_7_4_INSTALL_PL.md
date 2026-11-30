# R16.7.4 — źródła funkcjonalności i plan wymagający kontekstu

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja kompletnej, niezmienionej instalacji R16.7.3. Rozpakuj do Downloads poza projektem, zatrzymaj run_studio.py w PyCharm i zakończ procesy Studio należące do tego projektu. Instalator nie kończy obcych procesów i odmówi zapisu, jeśli właściwy runtime wciąż działa.

W katalogu rozpakowanego pakietu uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_4.py -Apply
```

Bez -Apply otrzymasz plan, bez zapisu. Aktualizacja sprawdza pełny manifest, tworzy kopię i zachowuje workspace, historię, sesję i pliki użytkownika. Wycofanie: ten sam skrypt z -RollbackBackup i ścieżką kopii wypisaną przez instalator, następnie -Apply. Nie uruchamiaj pliku .py przez powershell.exe -File.

Po uruchomieniu Studio i Ctrl+F5 otwórz zapisaną misję zakończoną FLEET_PLAN_NEEDS_SOURCE. Jej plan i powód pozostają w historii; widok pokaże „Plan potrzebuje źródeł funkcjonalności”. Wybierz „Dobierz źródła funkcjonalności”, przejrzyj sugestie i zaznaczone pliki, następnie „Przygotuj misję z wybranymi źródłami”. Przejrzyj zakres i uruchom nową misję przyciskiem planowania. Ten sam konfigurator „Źródła funkcjonalności” jest dostępny przed pierwszym zapytaniem SaaS.

Sugestie korzystają z importów, nazw symboli i opisu celu w obrębie lokalnego projektu. Nie są dowodem pełnego zamknięcia zależności. Analiza pokazuje zakres i ograniczenia, pomija chronione katalogi i pliki poświadczeń, korzysta z istniejącego SourceWorkspace. Zaznaczenie jest wiązane z pełnymi SHA plików i sprawdzane ponownie przed uruchomieniem. Zmiana zakresu tworzy nową misję; nie rozszerza uprawnień zakończonej ani działającej misji.

## Większe pliki i praca workerów

Nowe misje akceptują do 16 istniejących plików, łącznie do 512 KiB kodu. Python, JSON i JavaScript mają sprawdzanie składni; JavaScript wymaga istniejącego Node.js dostępnego lokalnie. Parser --check nie wykonuje kodu ani importów.

Dla większych modułów SaaS otrzymuje jawnie oznaczone fragmenty, linie, symbole oraz hash całego pliku. Worker otrzymuje osobny fragment dobrany do konkretnej instrukcji, przy dotychczasowym budżecie promptu. Każda kotwica zmiany musi mieścić się w pokazanym fragmencie i być jednoznaczna w pełnym przypiętym pliku. Reszta pliku pozostaje zachowana. Kontrola składni obejmuje pełny wynik. Ocena SaaS otrzymuje cały diff, jawny ograniczony kontekst i hashe obu pełnych wersji; nie udaje pełnego odczytu ani testów zachowania.

SaaS nadal planuje i ocenia, LOCAL proponuje zmiany, a istniejący właściciel źródeł kontroluje zapis i odczyt. Prompty pozostają LPCL 1.2. Transport, logowanie i profil sesji R16.7.3 pozostają używane bez nowej migracji transportu.

## Weryfikacja i ograniczenia

Testy obejmują zachowany rzeczywisty JSON zgłoszonej odpowiedzi, brak pracy workerów przy brakujących źródłach, podgląd historycznej misji bez zmiany archiwum, dobór źródeł i odmowę zmienionego SHA, wykonanie celu statystyk przy kontrolowanych modelach, większy moduł z oceną i zapisem, odrzucenie kotwicy spoza fragmentu i parser JavaScript bez wykonania kodu. Wyniki testów są w reports/r16_7_4.

Nie wysyłano nowego pytania do konta SaaS podczas tych testów. Pełny wynik wybranej przez Ciebie funkcjonalności wymaga nowej misji po instalacji. Brak danych modelu pozostaje widoczny jako potrzeba źródeł, a nie fikcyjne zadania workerów.
