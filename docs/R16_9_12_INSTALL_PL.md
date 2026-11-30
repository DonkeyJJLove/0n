# R16.9.12 — instalacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagana kompletna, niezmieniona instalacja R16.9.11. Rozpakuj ZIP poza projektem, np. w Downloads. Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij natywnego brokera; zamknięcie karty nie zatrzymuje serwera. Instalator nie zabija procesów.

W folderze zawierającym APPLY_R16_9_12.py uruchom w PowerShell:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_12.py -Apply
```

Bez `-Apply` powstaje wyłącznie plan. Nie uruchamiaj pliku Python przez `powershell.exe -File`. Instalator sprawdza hash manifestu i wszystkie zarządzane pliki (poza wykluczonym historycznym HTML), zapisuje kopię przyrostową i manifest na końcu. Nie nadpisuje nieznanych zmian. Zachowuje workspace, misje, sesje i pliki użytkownika. Ponowne zastosowanie jest idempotentne.

Po instalacji uruchom Studio, odśwież interfejs Ctrl+F5. Wersja: 16.9.12-rc1. Utwórz nową misję i uruchom ją jawnie; wcześniejsze programy zachowują swój kontrakt i historię. Nie wznawiaj odrzuconego programu z oczekiwaniem, że zostanie automatycznie przepisany.

Wycofanie przez `-RollbackBackup <katalog kopii wskazany po instalacji>` wymaga zatrzymanych procesów i niezmienionych od instalacji plików. Użyj tego samego skryptu oraz interpretera. Raport WYNIK_TESTOW.json opisuje kwalifikację regresji; osobny raport QA obejmuje dokładny dostarczony ZIP i testy instalacji.
