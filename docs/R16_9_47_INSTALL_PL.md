# LION 0!n · R16.9.47 · instalacja z Downloads

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Status wersji: **TEST_READY_WITH_FAILED_AUTONOMOUS_ACCEPTANCE**. Testy regresji przeszły, ale pełna próba misji z manipulatorem oraz próba zmiany API w dwóch plikach nadal nie zakończyły się publikacją. Pakiet poprawia protokół planowania i obieg danych między rolami; weryfikacja celu wymaga dalszej pracy.

Aktualizacja wymaga zweryfikowanej instalacji R16.9.46. Rozpakuj paczkę w Downloads, poza katalogiem projektu. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm i zamknij natywne okno brokera tego projektu.

W PowerShell, w rozpakowanym katalogu `LION_UPGRADE_R16_9_47_TEST`, wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_47.py -Apply
```

Bez `-Apply` otrzymasz plan bez zapisu. Instalator sprawdza pliki, konflikty i pojemność, tworzy kopię zmienianych plików, a manifest zapisuje na końcu. Przy działającym runtime przerywa zapis. Nie kończy obcych procesów. W razie przerwania zatrzymaj wskazany projekt w jego oknie PyCharm i ponów to samo polecenie Python.

Po instalacji uruchom Studio w PyCharm i odśwież UI przez Ctrl+F5. Utwórz nową misję, opracuj zarys i jawnie uruchom dopuszczony program. Historyczne misje i kandydaci pozostają zachowani; aktualizacja ich automatycznie nie ponawia.

Paczka poprawia pętlę recenzowania i korygowania planu dla LOCAL i SaaS. Nowy plan nadal wymaga osobnej recenzji, a kod — rzeczywistej pracy workera, sprawdzeń, oceny i potwierdzenia zapisu. Szczegółowe wyniki oraz ograniczenia zawiera `WYNIK_TESTOW.json`.

Instalator zachowuje `workspace`, sesje, kolejkę SaaS, profile runtime, `.venv`, lokalny `run_studio.py` oraz pliki spoza aktualizacji. Nie zawiera modeli ani plików wykonywalnych. Cofnięcie: `--rollback` ze ścieżką kopii wypisaną po instalacji i `-Apply`.
