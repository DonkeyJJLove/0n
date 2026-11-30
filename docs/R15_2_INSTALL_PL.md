# R15.2 — edytor źródeł i interaktywna nawigacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta poprawka rozpoznaje **32 opublikowane warianty R13, R13.1, R13.2, R14, R15 i R15.1**. W przypadku starszej instalacji zawiera także wcześniejszy kod R15 i R15.1 potrzebny do działania edytora; nie trzeba osobno instalować poprzednich aktualizacji. Manifest znajdujący się w instalacji oraz wszystkie zarządzane pliki muszą odpowiadać znanemu wydaniu. Własne zmiany w plikach zatrzymują nadpisanie.

Rozpakuj ZIP w Downloads, poza projektem. Przejdź do katalogu `LION_SOURCE_EDITOR_UPGRADE_R15_2`. Zatrzymaj Studio w PyCharm i zamknij natywne okno brokera tego projektu. Instalator sprawdza procesy projektu, ale ich nie kończy.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15_2.py
```

Zastosowanie:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15_2.py -Apply
```

Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. Inny katalog wskaż przez `-Target 'pełna ścieżka'`. Plik `.py` uruchamia Python. Nie trzeba zmieniać polityki wykonywania PowerShell.

Instalator zapisuje kopie zmienianych plików i dziennik w `.lion-upgrade-backups`. Workspace, `.git`, `.venv`, wyniki i pliki użytkownika poza aktualizacją są zachowane. Aktualizacja nie wysyła wiadomości do SaaS ani nie uruchamia zadań modeli.

Po instalacji uruchom Studio i odśwież stronę przez **Ctrl+F5**. Otwórz **Edytor źródeł** z głównego interfejsu Studio. Wybierz plik i sprawdź przewijanie numeracji, przejście do wiersza, wyszukiwanie oraz wybór symbolu na mapie struktury. Dla własnego szkicu użyj „Przygotuj zapis” i obejrzyj plan przed zastosowaniem. Odczyt migawki historycznej pozostaje tylko do odczytu. Szczegóły zmian opisuje dokumentacja aktualizacji dołączona do projektu.

## Powrót do poprzedniej wersji

Po zatrzymaniu Studio użyj dokładnej ścieżki kopii podanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R15_2.py -RollbackBackup 'ścieżka kopii podana przez instalator' -Apply
```

Bez `-Apply` rollback tylko pokazuje plan. Późniejsze własne zmiany plików blokują automatyczne nadpisanie. Przywrócenie kodu zachowuje workspace i historię wcześniejszych działań.
