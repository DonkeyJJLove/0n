# R16.9.29 — instalacja i test

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Paczka przyjmuje osiem dokładnie zweryfikowanych wariantów: R16.9.26 i R16.9.27 z oryginalnym lub zachowanym własnym `run_studio.py` oraz wszystkie cztery warianty instalacji R16.9.28. Nie trzeba instalować wersji pośrednich. Inna lokalna zmiana pliku zarządzanego zatrzymuje instalację przed zapisem.

1. Rozpakuj ZIP do osobnego katalogu w Downloads, poza projektem 0!n. Otwórz PowerShell w katalogu zawierającym `APPLY_R16_9_29.py`.
2. Możesz sprawdzić instalację bez jej zmieniania:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_29.py
```

3. Zatrzymaj `run_studio.py` w PyCharm i zamknij broker tego projektu. Zamknięcie karty przeglądarki nie zatrzymuje backendu. Następnie wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_29.py -Apply
```

Bez `-Apply` powstaje wyłącznie odczytowy PLAN. Pliku `.py` nie uruchamia się przez `powershell.exe -File`. Opcjonalny `-Target` wskazuje inną zgodną instalację. Instalator sprawdza pliki zarządzane, zachowuje kopię do rollbacku i zapisuje `MANIFEST.json` jako ostatni plik. Nie zatrzymuje procesów. Nieudany zapis uruchamia kompensację; powtórne zastosowanie tego samego pakietu jest idempotentne.

Ze względu na zaobserwowaną krytycznie małą ilość miejsca na `C:` instalator przed nową instalacją sprawdza wolną przestrzeń dysku projektu. Wymaga sumy dokładnych rozmiarów zmienianego payloadu i kopii nadpisywanych plików oraz 64 MiB rezerwy. PLAN pokazuje `free_bytes`, `required_bytes` i status pojemności również przy niedoborze. `-Apply` przy niedoborze kończy się przed utworzeniem kopii i zapisem. Powtórzenie już zastosowanego pakietu nie wymaga dodatkowej rezerwy.

4. Uruchom Studio, odśwież interfejs przez Ctrl+F5 i sprawdź wersję `16.9.29-rc1` w `/api/health`. Przed zadaniem używającym SaaS zapewnij odpowiednią wolną przestrzeń na `C:` i sprawdź dokładny status transportu brokera; sam healthcheck HTTP 200 nie potwierdza jego gotowości. Bieżąca kwalifikacja LOCAL jest odrębna, a pełny aktualny obieg SaaS nie został potwierdzony przy obserwowanym krytycznie małym miejscu i `RemoteDisconnected`. Po przywróceniu gotowości użyj istniejącej sesji Windows i jawnie uruchom nowe zadanie. Stare misje zachowują swój stan; aktualizacja ich nie uruchamia ponownie.

Workspace, historia misji, wyniki, konfiguracja modelu, przypięty własny launcher i pliki użytkownika spoza manifestu pozostają zachowane. Wykluczony historyczny fixture HTML nie jest odczytywany, kopiowany ani wymagany do instalacji. Paczka zawiera tekstowe źródła i instalator Python; nie zawiera plików EXE, DLL ani PS1 i nie zmienia ustawień ochrony antywirusowej.

## Zakres aktualizacji

Nowy mechanizm wiąże cel z obowiązkami implementacji i weryfikacji, a postęp opisuje zmianą dostępnych dowodów. Informacje z odczytów, propozycje workerów, kandydaci i uwagi krytyka pozostają dostępne w kolejnych decyzjach. Odrębna weryfikacja zachowania nie jest zastępowana samą opinią modelu. Globalne budżety programu pozostają stałe.

Dokładne wyniki, nieudane próby i ograniczenia kwalifikacji są w `WYNIK_TESTOW.json` oraz osobnym raporcie QA. Testy kontrolowane potwierdzają sprawdzone scenariusze; nie są deklaracją rozwiązywania dowolnego problemu. Status rzeczywistej wymiany LOCAL/SaaS i testów natywnych należy odczytać z dołączonego raportu.

## Rollback

Ścieżkę kopii wypisuje zakończony instalator. Najpierw zatrzymaj Studio i broker. Zastąp ścieżkę kopii rzeczywistą wartością:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_29.py -RollbackBackup 'C:\Users\OPERATOR\PycharmProjects\0!n\.lion-upgrade-backups\SCIEZKA_Z_WYNIKU' -Apply
```

Rollback bez `-Apply` pokazuje PLAN. Późniejsza lokalna edycja zarządzanego pliku blokuje przywracanie tego pliku, aby nie nadpisać nowej pracy.
