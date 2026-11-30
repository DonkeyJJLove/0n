# R16.9.27 — instalacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagana jest kompletna instalacja R16.9.26. Rozpakuj ZIP w Downloads poza projektem.
Zatrzymaj run_studio.py w PyCharm i broker tego projektu. Samo zamknięcie karty nie
zatrzymuje backendu. Instalator nie wyłącza innych aplikacji.

W PowerShell, w katalogu zawierającym skrypt:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_27.py -Apply
```

Bez -Apply skrypt pokazuje wyłącznie plan. Instalator sprawdza bazę, tworzy kopię
zmienianych plików i zapisuje manifest na końcu. Własny launcher, workspace, historia
misji i nieobjęte pakietem pliki pozostają zachowane. Ponowne zastosowanie jest idempotentne.

Uruchom run_studio.py i odśwież UI przez Ctrl+F5. W Backend / Komunikacja → Pętla Tygrysa
wybierz Nowe zadanie, opisz cały oczekiwany rezultat, przygotuj program i uruchom go.
Stare zatrzymane misje pozostają historią; aktualizacja nie wysyła ich ponownie.

W rozwijanym Zakres i budżet dostępny jest wybór lokalizacji recenzenta (Automatycznie,
LOCAL, SaaS), wiązany przed startem. Kolejne workery rozwijają jeden wspólny szkic. Dziennik odróżnia krok częściowy od
przekazania całego celu do recenzji. Uwagi krytyka są przekazywane do następnych zleceń,
a ich rozwinięte okno pozostaje otwarte podczas aktualizacji. Ostateczny zapis nadal
wymaga osobnej oceny, sprawdzeń i potwierdzenia przez właściciela plików.

Wycofanie — użyj ścieżki kopii wypisanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_27.py -RollbackBackup '<ścieżka-kopii>' -Apply
```

WYNIK_TESTOW.json opisuje dokładny zakres testów i ograniczenia. Pakiet zawiera kod
tekstowy Python/JS/CSS i dokumentację; nie dodaje EXE, DLL, skryptów PowerShell ani
sekretów. Wykluczony historyczny fixture HTML nie jest odczytywany ani dostarczany.
