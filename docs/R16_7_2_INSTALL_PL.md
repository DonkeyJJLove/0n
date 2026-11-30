# R16.7.2 — stabilny podgląd, geometria floty i LPCL 1.2

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Pakiet zbiorczy dla zweryfikowanego R16.7 albo R16.7.1. Nie trzeba najpierw instalować R16.7.1. Dotychczasowy transport Node/SentinelX i profile sesji pozostają zachowane. Pakiet zawiera również dziennik oraz statystyki z R16.7.1.

Zakończ bieżącą misję przed aktualizacją. Następnie zatrzymaj run_studio.py przyciskiem Stop w PyCharm, rozpakuj ZIP w Downloads, poza projektem, i w katalogu zawierającym instalator wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_2.py -Apply
```

Uruchom dotychczasowy run_studio.py i odśwież UI przez Ctrl+F5. W Rozwoju gałęzi widoczny będzie mały widok brył ze stałą kamerą: przypięte artefakty, role dronów oraz osobne wywołania zadań. Wybierz bryłę myszą albo Tab i Enter, aby odczytać jej stan i JSON. „Role i zadania” rozwija dotychczasowe szczegóły. Ruch pokazuje tylko oczekiwanie/inferencję wynikające ze stanu misji; nie oznacza ukończenia ani utworzenia osobnej maszyny.

Rozwiń JSON, przewiń go i pozostaw panel otwarty podczas pracy. Odczyty stanu powinny zachować element, fokus, pozycję przewijania i inspektor. Ręcznie otwarty podgląd konkretnego kroku pozostaje migawką z chwili wyboru; wybierz krok ponownie, aby odczytać nowszy JSON. Dziennik działa nadal i nie powiela zdarzeń.

Nowe misje mają prompty LPCL 1.2, kompilowane przed przekazaniem do istniejącego brokera lub lokalnego modelu. Wynik modelu nadal ma uzgodniony kontrakt JSON. Zapisane pakiety rozpoczętych misji nie są przepisywane do nowej wersji ani automatycznie ponawiane. Dla nowego formatu przygotuj nową misję. LPCL jest projekcją zadania, nie osobnym uruchamianym schedulerem ani źródłem zgody na zapis.

Bez -Apply instalator pokazuje PLAN bez zapisu. Nieznane zmiany źródeł, inny manifest albo działający runtime blokują aktualizację; dane workspace i pliki użytkownika są zachowane. Skrypt .py uruchamia Python, nie PowerShell -File. Instalację wykonaj jako właściciel projektu.

Rollback kodu, po zatrzymaniu Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_2.py -RollbackBackup 'dokładna ścieżka kopii z instalatora' -Apply
```

Instalator nie wysyła zapytań do modeli. Nowy pełny obieg zalogowanego SaaS na hostach operatora pozostaje osobnym testem po instalacji.
