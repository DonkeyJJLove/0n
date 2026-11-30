# R15.1 — zwarty panel kontekstowy

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta poprawka rozpoznaje **16 opublikowanych wariantów R13, R13.1, R13.2, R14 i R15**. W przypadku starszej instalacji zawiera także wcześniejszy kod R15 potrzebny do działania nowego panelu; nie trzeba osobno instalować R15. Manifest znajdujący się w instalacji oraz wszystkie zarządzane pliki muszą odpowiadać znanemu wydaniu. Własne zmiany w plikach zatrzymują nadpisanie.

Rozpakuj ZIP w Downloads, poza projektem. Przejdź do katalogu `LION_CONTEXT_PANEL_PATCH_R15_1`. Zatrzymaj Studio w PyCharm i zamknij natywne okno brokera tego projektu. Instalator sprawdza procesy projektu, ale ich nie kończy.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15_1.py
```

Zastosowanie:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15_1.py -Apply
```

Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. Inny katalog wskaż przez `-Target 'pełna ścieżka'`. Plik `.py` uruchamia Python. Nie trzeba zmieniać polityki wykonywania PowerShell.

Instalator zapisuje kopie zmienianych plików i dziennik w `.lion-upgrade-backups`. Workspace, `.git`, `.venv`, wyniki i pliki użytkownika poza aktualizacją są zachowane. Aktualizacja nie wysyła wiadomości do SaaS ani nie uruchamia zadań modeli.

Po instalacji uruchom Studio i odśwież stronę przez **Ctrl+F5**. Otwórz prawym przyciskiem narzędzia artefaktu, relacji i pustej sceny. Sprawdź także dolny prawy róg okna, rozwinięcie sekcji oraz obsługę klawiaturą. Szczegóły nowego panelu opisuje dokumentacja aktualizacji dołączona do projektu.

## Powrót do poprzedniej wersji

Po zatrzymaniu Studio użyj dokładnej ścieżki kopii podanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15_1.py -RollbackBackup 'ścieżka kopii podana przez instalator' -Apply
```

Bez `-Apply` rollback tylko pokazuje plan. Późniejsze własne zmiany plików blokują automatyczne nadpisanie. Przywrócenie kodu zachowuje workspace i historię wcześniejszych działań.
