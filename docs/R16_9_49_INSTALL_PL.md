# LION 0!n · R16.9.49 · instalacja z Downloads

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wersja do testów koordynacji modeli, dziennika i monitoringu. Bieżące wyniki rzeczywistych misji są w `WYNIK_TESTOW.json`; wyniki regresji są oddzielne od skuteczności pełnego zadania. Szczegóły zmian: `docs/R16_9_49_SYSTEM_PL.md`.

Paczka wymaga zweryfikowanej instalacji R16.9.48. Rozpakuj ją w Downloads, poza katalogiem projektu. Zatrzymaj `run_studio.py` przyciskiem **Stop w PyCharm** i zamknij natywne okno brokera tego projektu.

W PowerShell, w folderze zawierającym `APPLY_R16_9_49.py`:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_49.py -Apply
```

Bez `-Apply` wyświetlany jest plan. Instalator sprawdza pełny znany stan, konflikty i miejsce, wykonuje kopię zmienianych plików, a manifest zapisuje na końcu. Przy działającym runtime przerywa zapis i podaje przyczynę. Zachowuje workspace, misje, sesję SaaS, profile, modele, `.venv`, lokalny `run_studio.py` i pliki spoza aktualizacji.

Uruchom Studio w PyCharm i odśwież UI przez Ctrl+F5. Backend powinien zgłosić `16.9.49-rc1`. W monitoringu nazwy i opisy mają osobne pola połączone linią z bryłą. W dzienniku wybierz fazę lub wyszukaj kod odmowy. Rozwinięte szczegóły i odczytywany JSON pozostają otwarte przy odświeżaniu. Przycisk **Eksportuj dziennik JSON** zapisuje lokalną kopię historii i odnośników do wywołań.

Nową misję przygotuj i jawnie uruchom. Aktualizacja nie ponawia zachowanych misji i nie zwiększa ich budżetów. Cofnięcie: ten sam instalator z `--rollback`, ścieżką kopii wypisaną przy instalacji i `-Apply`.
