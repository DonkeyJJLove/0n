# R16.9.26 — instalacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Pakiet wymaga zainstalowanego R16.9.25. Rozpakuj ZIP w Downloads, poza projektem 0!n.
Zatrzymaj `run_studio.py` w PyCharm i broker tego projektu. Zamknięcie karty nie zatrzymuje
backendu. Instalator sprawdza procesy i nie wyłącza innych aplikacji ani ochrony systemu.

W PowerShell, w katalogu zawierającym skrypt:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_26.py
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_26.py -Apply
```

Pierwsze polecenie pokazuje plan, drugie stosuje aktualizację. Powstaje kopia zmienianych
plików; manifest jest zapisywany na końcu. Ponowne zastosowanie jest idempotentne.
Własny launcher, workspace, historia misji, wyniki i pliki spoza manifestu są zachowane.
Historyczny wykluczony fixture HTML nie jest odczytywany, kopiowany ani dostarczany.

Uruchom zwykły `run_studio.py`, odśwież UI przez Ctrl+F5. W **Backend / Komunikacja →
Pętla Tygrysa** wybierz **Nowe zadanie**, opisz rezultat, przygotuj program i uruchom go.
Starej zatrzymanej misji nie należy wysyłać ponownie: jej obserwacje pozostają historią.
Aktualizacja kontraktu adapterów nie nadaje staremu programowi nowej zgody.

Dziennik pokaże teraz jednoznaczne zakończenie lub zatrzymanie. Sekcja realizacji celu
rozróżnia odczyt źródła, propozycję workera, sprawdzenia, ocenę i potwierdzony zapis.

Wycofanie korzysta ze ścieżki kopii wypisanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_26.py -RollbackBackup '<ścieżka-kopii>' -Apply
```

Raport testów i ograniczeń znajduje się w `WYNIK_TESTOW.json`. Kod instalatora jest
tekstem Python korzystającym z biblioteki standardowej; pakiet nie zawiera nowych EXE,
DLL, skryptów PowerShell, kluczy ani sekretów.
