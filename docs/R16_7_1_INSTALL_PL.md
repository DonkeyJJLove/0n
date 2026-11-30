# R16.7.1 — format odpowiedzi, dziennik i czas oczekiwania

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja zweryfikowanej instalacji R16.7. Profil gateway/Node, zalogowana sesja SaaS, workspace i archiwum misji pozostają zachowane.

1. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm i poczekaj na zakończenie jego usług.
2. Rozpakuj ZIP w Downloads, poza projektem. W folderze z `APPLY_R16_7_1.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_1.py -Apply
```

3. Uruchom dotychczasowy `run_studio.py` i odśwież UI przez Ctrl+F5.
4. Przygotuj nową misję w istniejącym panelu Rozwój gałęzi. Pod flotą pojawi się **Ostatnie działania**: przewijany dziennik, liczniki i prognoza oczekiwania. Rozwiń **Czasy i statystyki**, aby zobaczyć średnią, medianę, p90 i liczbę próbek.
5. Historyczna odpowiedź z błędnym verification jest zachowana. Jej zakończona misja nie jest samoczynnie ponawiana. Nowy prompt pokazuje pełny przykład typów. Gdy wybrane źródła nie wystarczają do celu, SaaS ma wskazać braki; wybierz właściwą gałąź zamiast oczekiwać zmian całej aplikacji po wybraniu samego launchera.

Pojedynczy tekst `verification` może być zachowany jako jeden element listy. Nie zmienia to zakresu, zależności, treści warunku ani uprawnień. Oryginał i ślad konwersji są zapisane oddzielnie. Błędne typy pozostałych pól, cykle, nieaktualne SHA i konfliktujące zadania nadal zatrzymują wykonanie.

Dziennik jest trwały i działa przy zamkniętym panelu. Odczyty statusu nie tworzą dodatkowych pomiarów. Prognoza jest wyliczana z zakończonych prób danego etapu i binda; przy małej próbie pozostaje wstępnym odniesieniem. Nie przedłuża twardego budżetu, nie uruchamia retry i nie potwierdza ukończenia.

Bez `-Apply` instalator pokazuje plan i niczego nie zapisuje. Plik `.py` uruchamia się Pythonem, nie przez PowerShell `-File`. Wymagane jest konto właściciela projektu. Działający backend, nieznany manifest lub zmienione pliki blokują zapis. Instalator tworzy kopię i zachowuje pliki użytkownika.

Rollback kodu, po zatrzymaniu Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_1.py -RollbackBackup 'dokładna ścieżka kopii z instalatora' -Apply
```

Rollback nie usuwa nowego dziennika i historii. Żaden model nie jest wywoływany przez instalator. Nowy pełny obieg zalogowanego SaaS wymaga sprawdzenia po instalacji.
