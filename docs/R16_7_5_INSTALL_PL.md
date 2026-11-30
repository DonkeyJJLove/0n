# R16.7.5 — nowe misje, automatyczny kontekst

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja obejmuje poprawki R16.7.4 i działa na zweryfikowanej instalacji R16.7.3 lub R16.7.4. Zachowuje workspace, historię misji, sesję SaaS i konfigurację transportu. Nie uruchamia ani nie usuwa wcześniejszych misji.

## Instalacja

Rozpakuj ZIP poza projektem. Zatrzymaj run_studio.py przyciskiem Stop w PyCharm i zamknij natywne okno brokera, jeśli działa. W katalogu zawierającym APPLY_R16_7_5.py wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_5.py -Apply
```

Bez -Apply otrzymasz tylko plan. Instalator zapisuje kopię zmienianych plików, odmawia nadpisania nieznanych zmian i sprawdza działające procesy projektu. Nie zamyka ich siłą. Uruchom Studio ponownie normalnym sposobem. Wersja serwera: 16.7.5-rc1.

## Nowy test

1. Zaznacz artefakt, otwórz Rozwój gałęzi i wpisz nowy cel, np. „Stwórz podsumowanie wykonania programu, takie ogólne statystyki”. Nie trzeba wracać do starej misji.
2. Wybierz „Podgląd promptu”. Dla celu funkcjonalnego system sam analizuje źródła, importy i symbole oraz przypina dostępne pliki implementacji i interfejsu. Lista pojawia się nad promptem. „Źródła funkcjonalności” pozwalają skorygować wybór; „Automatyczny dobór źródeł” przywraca dobór automatyczny.
3. Wybierz „Zaplanuj w tle”. SaaS dostaje przypięty kontekst, planuje zadania dronów, LOCAL proponuje zmiany, SaaS ocenia wspólny wynik, a właściciel źródeł kontroluje i zapisuje dopuszczony bundle. Prompt jest projekcją LPCL 1.2 bez samodzielnej władzy zapisu.

Można też bezpośrednio użyć „Zaplanuj w tle”: przygotowanie kontekstu odbywa się przed pierwszą wysyłką. Ręczny wybór ma pierwszeństwo. Precyzyjne polecenie dodania komentarza zachowuje zakres wybranego pliku.

Dobór to ograniczona analiza heurystyczna, nie dowód kompletności zależności. Budżet to 16 istniejących plików i 512 KiB pełnych źródeł. Większe pliki są pokazywane modelom jako oznaczone fragmenty, pełne hashe służą kontroli zmian. Pominięcia są jawne. Brak wystarczających źródeł pozostawia czytelny plan w NEEDS_SOURCE i nie uruchamia pozornych workerów. Powtórzony podgląd tego samego żądania zachowuje program; zmiana przypiętych źródeł blokuje start zamiast podmieniać kontekst.

## Weryfikacja

WYNIK_TESTOW.json podaje wyniki testów procesu, Windows, interfejsu Electron i instalatora. Testy providerów są kontrolowane; nowa tura na rzeczywistym koncie SaaS wymaga uruchomienia przez użytkownika i nie jest deklarowana jako wykonana przez instalator.
