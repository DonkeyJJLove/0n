# R16 — misje rozwojowe SaaS w tle

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja rozpoznaje **64 dokładne, opublikowane warianty R13, R13.1, R13.2, R14, R15, R15.1 i R15.2**. Zawiera także wcześniejsze zmiany potrzebne starszym obsługiwanym instalacjom. Manifest oraz wszystkie zarządzane pliki muszą odpowiadać znanemu wydaniu. Własne zmiany zatrzymują nadpisanie.

Rozpakuj ZIP w Downloads, poza projektem. Otwórz katalog `LION_BACKGROUND_MISSIONS_R16`, obok `APPLY_R16.py`. Zatrzymaj Studio w PyCharm oraz natywne okno brokera tego projektu. Instalator obserwuje procesy; ich nie kończy.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16.py
```

Zastosowanie:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16.py -Apply
```

Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. Inny katalog wskaż przez `-Target 'pełna ścieżka'`. Plik `.py` uruchamia Python. Nie trzeba zmieniać polityki wykonywania PowerShell.

Kopie zmienianych plików i dziennik powstają w `.lion-upgrade-backups`. Workspace, `.git`, `.venv`, wyniki i pliki użytkownika poza aktualizacją pozostają zachowane. Sam instalator nie uruchamia misji ani nie wysyła wiadomości do SaaS.

Po instalacji uruchom Studio i odśwież interfejs przez **Ctrl+F5**. Zasady uruchamiania misji, wymagania działającego połączenia SaaS i scenariusze odbioru znajdują się w [R16_MISJE_W_TLE_PL.md](R16_MISJE_W_TLE_PL.md). Powstanie planu modelu i zastosowanie zmiany źródeł pozostają osobnymi stanami.

## Powrót do poprzedniego kodu

Po zatrzymaniu Studio użyj dokładnej ścieżki kopii podanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16.py -RollbackBackup 'ścieżka kopii podana przez instalator' -Apply
```

Bez `-Apply` rollback tylko pokazuje plan. Późniejsze własne zmiany plików blokują automatyczne nadpisanie. Przywrócenie kodu zachowuje dane workspace, historię i wyniki wcześniejszych działań. Nie cofa wiadomości już wysłanych do SaaS.
