# R14 - upgrade kodu 0!n

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

To paczka instalacyjna z działającą implementacją przestrzeni funkcjonalności, rozszerzeniem edytora i integracją migawek z brokerem. Wersja pakietu: 0.14.0rc1; wersja HTTP: 14.0-rc1. Aktualizacja obejmuje wcześniejsze poprawki menu R13.2.

Rozpakuj ZIP w Downloads i przejdź do katalogu `LION_FUNCTIONAL_UPGRADE_R14`. Przed instalacją zatrzymaj uruchomione Studio oraz broker tego projektu. Instalator rozpoznaje procesy projektu; sam ich nie kończy.

W PowerShell sprawdź plan:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R14.py
```

Zastosuj aktualizację:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R14.py -Apply
```

Domyślnym celem jest `C:\Users\OPERATOR\PycharmProjects\0!n`. Inny katalog wybiera parametr `-Target 'pełna ścieżka'`. Plik `.py` uruchamia Python; `powershell.exe -File` nie jest jego interpreterem.

Bez `-Apply` instalator pokazuje PLAN i niczego nie zapisuje. Z `-Apply` sprawdza znany wariant poprzednika, piny plików i integralność paczki, tworzy kopię zmienianych plików, wykonuje zapis i weryfikuje wynik. Konflikt z lokalną zmianą zatrzymuje nadpisanie. Pliki użytkownika poza zarządzanym zakresem, workspace, `.git`, `.venv`, results i wcześniejsze kopie pozostają zachowane.

Obsługiwane są opublikowane R13, R13.1 oraz dwa warianty pochodzenia R13.2. Nie należy podmieniać ręcznie manifestu, aby wymusić dopasowanie innej instalacji. Przy konflikcie zachowaj raport i lokalną zmianę do uzgodnienia.

Po instalacji uruchom `run_studio.py` tak jak dotychczas i odśwież interfejs przez Ctrl+F5. Szczegóły odbioru funkcji znajdują się w `docs/R14_FUNKCJONALNOSCI_PL.md`.

## Pierwszy przebieg

Otwórz **Przestrzenie funkcjonalności** w głównym pasku aplikacji i wybierz **Przykład Broker**. Powstaną trwała funkcjonalność, jej zakres i migawka rzeczywistych źródeł. Kolejne wywołanie zachowa tożsamość oraz ręczne zmiany zakresu.

W zakładce **Artefakty i relacje** sprawdź przyczyny członkostwa i ograniczenia, otwórz scenę albo przypięty plik. Edytor pokazuje numery wierszy i dokładną treść migawki. Do pracy na aktualnym pliku służy osobna akcja **Odczytaj bieżący plik**.

Zakładki **Migawki**, **Różnicowanie**, **Kompendium** i **Pakiety zmian** korzystają z tych samych danych. Akcja **Utwórz bind z tej migawki** otwiera konfigurator istniejącego backendu komunikacji. Samo otwarcie konfiguratora nie wysyła wiadomości do SaaS.

## Powrót do poprzedniej wersji kodu

Instalator poda pełną ścieżkę kopii w `.lion-upgrade-backups`. Po zatrzymaniu Studio użyj jej dokładnie:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R14.py -RollbackBackup 'ścieżka kopii podana przez instalator' -Apply
```

Bez `-Apply` rollback jest tylko planem. Późniejsza własna zmiana pliku blokuje jego automatyczne nadpisanie. Przywrócenie kodu zachowuje workspace oraz dane utworzone podczas korzystania z R14; nie oznacza usunięcia historii ani cofnięcia efektów wykonanych przez broker.
