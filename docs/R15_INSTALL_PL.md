# R15 — aktualizacja kodu 0!n

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wersja testowa 0.15.0rc1. Rozpakuj ZIP w Downloads i przejdź do katalogu `LION_FUNCTIONAL_UPGRADE_R15`. Przed instalacją zatrzymaj Studio w PyCharm przyciskiem Stop oraz natywne okno brokera tego projektu. Instalator obserwuje procesy projektu; nie kończy ich automatycznie.

Sprawdź plan w PowerShell:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15.py
```

Zastosuj aktualizację:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15.py -Apply
```

Domyślnym celem jest `C:\Users\OPERATOR\PycharmProjects\0!n`. Inny katalog wskaż parametrem `-Target 'pełna ścieżka'`. Plik `.py` uruchamia Python; `powershell.exe -File` wymaga pliku PowerShell.

Bez `-Apply` polecenie wyświetla plan i nie zapisuje plików. Aktualizacja rozpoznaje opublikowane R13, R13.1, oba warianty R13.2 oraz wszystkie cztery warianty R14. Weryfikuje pełny manifest poprzednika i integralność paczki. Lokalna zmiana zarządzanego pliku zatrzymuje nadpisanie. Nie podmieniaj manifestu ręcznie, aby ominąć konflikt.

Instalator tworzy kopię zmienianych plików i dziennik w `.lion-upgrade-backups`. Workspace, `.git`, `.venv`, results i pliki użytkownika poza zakresem aktualizacji pozostają zachowane. Instalacja nie wysyła wiadomości do SaaS.

Po instalacji uruchom `run_studio.py` tak jak dotychczas i odśwież interfejs przez Ctrl+F5.

## Przywrócenie poprzedniego kodu

Po zatrzymaniu Studio użyj dokładnej ścieżki kopii podanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15.py -RollbackBackup 'ścieżka kopii podana przez instalator' -Apply
```

Bez `-Apply` rollback jest planem. Późniejsza własna zmiana pliku blokuje automatyczne nadpisanie. Przywrócenie kodu zachowuje workspace, historię oraz efekty wykonane wcześniej przez broker; nie cofa ich.
