# LION 0!n · R16.9.48 · instalacja z Downloads

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wersja do dalszych testów pętli LOCAL/SaaS. Aktualny wynik pełnych misji i ograniczenia znajdują się w `WYNIK_TESTOW.json`. Wynik regresji kontraktów jest podany osobno od wyniku rzeczywistych misji.

Status: **TEST_READY_WITH_FAILED_AUTONOMOUS_ACCEPTANCE**. Regresja 835/835 Linux i 803/803 Windows przeszła. Obie aktualne misje na rzeczywistych modelach zakończyły się bez publikacji kodu. Ta paczka zawiera poprawki potwierdzonych błędów obiegu wejścia i diagnostyki; nie stanowi potwierdzenia sprawnego wykonania całych zadań.

Paczka wymaga zweryfikowanej instalacji R16.9.47. Rozpakuj ją w Downloads, poza katalogiem projektu. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm i zamknij natywne okno brokera tego projektu.

W PowerShell, w folderze zawierającym `APPLY_R16_9_48.py`, wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_48.py -Apply
```

Bez `-Apply` instalator pokazuje plan i niczego nie zapisuje. Sprawdza konflikty i miejsce na dysku, wykonuje kopię zmienianych plików, a manifest zapisuje na końcu. Przy działającym runtime przerywa zapis i podaje przyczynę. Nie zamyka obcych procesów.

Po instalacji uruchom Studio w PyCharm i odśwież UI przez Ctrl+F5. Backend powinien zgłosić wersję `16.9.48-rc1`. Przygotuj nową misję i jawnie uruchom jej program. Zachowane misje i kandydaci nie są automatycznie ponawiani.

Aktualizacja obejmuje rozpoznanie źródeł, typowany wybór operacji, mały protokół edycji workera oraz przekazywanie odmów do koordynacji. Zachowuje `workspace`, sesje SaaS, profile runtime, modele, `.venv`, lokalny `run_studio.py` i pliki spoza aktualizacji. Opis kontraktów: `docs/R16_9_48_COORDINATION_PL.md`.

Cofnięcie: uruchom ten sam instalator z `--rollback`, ścieżką kopii wypisaną podczas instalacji i `-Apply`.
