# LION / 0!n R16.7.7 — odbiór odpowiedzi i diagnostyka

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Dla kompletnej, niezmienionej instalacji R16.7.6. Rozpakuj ZIP w Downloads, poza projektem.
Zatrzymaj uruchomienie run_studio.py w PyCharm i zakończ broker projektu. Zamknięcie samej karty nie zatrzymuje backendu. Instalator sprawdza procesy, niczego sam nie zabija.

Z katalogu zawierającego APPLY_R16_7_7.py uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_7.py -Apply
```

Bez -Apply otrzymasz tylko plan. Po instalacji uruchom run_studio.py jako dotychczasowy użytkownik Windows OPERATOR i odśwież UI Ctrl+F5. Istniejąca konfiguracja usług i przypięta kopia brokera zostaną przygotowane przez dotychczasowy mechanizm aplikacji. Nie trzeba otwierać panelu SaaS, jeżeli sesja jest już dostępna. Nie zmieniaj ręcznie profilu ani tokenów.

Utwórz nową misję. Poprzednia pozostała TIMED_OUT i nie zostanie odtworzona. Dla małego polecenia wybierz plik lub gałąź obejmującą właściwe źródła. Widok ma rozróżniać oczekiwanie na model od odbioru gotowej odpowiedzi przez broker; w razie kolejnej awarii zachowa kod przyczyny.

Pełna diagnoza: docs/R16_7_7_AUDYT_PL.md. Wyniki i ograniczenia testów: WYNIK_TESTOW.json. Pakiet zawiera źródła tekstowe; nie dołączamy binariów ani historycznego pliku HTML, który poprzednio blokował antywirus. Nie gwarantujemy klasyfikacji pakietu przez antywirus.

Instalacja tworzy kopię wyłącznie zastępowanych plików. Workspace, dane misji, sesja przeglądarki i repozytorium użytkownika pozostają poza ładunkiem instalatora. Wycofanie wymaga wskazania konkretnego katalogu backupu przez -RollbackBackup oraz -Apply; nie zmienia historii wykonanych misji.
