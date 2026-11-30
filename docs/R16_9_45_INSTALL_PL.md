# LION 0!n · R16.9.45 · aktualizacja do testów

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wersja przeszła 768 testów Linux i 736 Windows. Wcześniejsza próba R44 wykonała i zweryfikowała zmianę dwóch plików z rzeczywistymi workerami LOCAL; misja mieszana SaaS na R44 nie zakończyła zadania. W R45 poprawiono i odtworzono przyczynę odmowy rozmiaru wejścia, ale końcowy test z SaaS nie wystartował, ponieważ Studio na porcie 18765 nie odpowiadało. Ta paczka służy dalszym testom, a nie stanowi potwierdzenia naprawy całego rozwiązania.

Rozpakuj ZIP w Downloads, poza katalogiem projektu. Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij natywne okno brokera tego projektu. Zamknięcie karty przeglądarki nie zatrzymuje backendu.

W PowerShell przejdź do rozpakowanego katalogu `LION_UPGRADE_R16_9_45_TEST`, a następnie wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_45.py -Apply
```

Bez `-Apply` skrypt jedynie sprawdza pliki i wyświetla plan. Plik `.py` uruchamia Python. Skrypt nie wymaga `ExecutionPolicy Bypass`.

Uruchom ponownie `run_studio.py` w PyCharm i odśwież interfejs przez Ctrl+F5. Utwórz nową misję; historia pozostaje dostępna, a poprzednie wykonania nie są ponawiane automatycznie.

Instalator sprawdza integralność obsługiwanej instalacji R16.9.30, tworzy kopię zmienianych plików i zapisuje manifest na końcu. Zachowuje katalog `workspace`, dane misji i sesji, konfigurację użytkownika, `.venv`, pliki spoza pakietu oraz lokalny `run_studio.py`. Cofnięcie aktualizacji jest dostępne przez `--rollback` ze ścieżką kopii wypisaną przez instalator.

Jeżeli skrypt zgłosi konflikt plików lub działający proces, przerwie zapis i poda przyczynę. Szczegółowe wyniki i granice sprawdzeń zawiera `WYNIK_TESTOW.json`.
