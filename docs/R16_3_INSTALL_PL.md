# R16.3 — przygotowanie misji po przejściu przez JSON przeglądarki

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta poprawka wymaga zainstalowanego R16.2. Obsługuje 128 dokładnych manifestów z opublikowanego LION_BACKGROUND_SESSION_FIX_R16_2.zip. Nie wymaga ponownego tworzenia profilu połączenia ani logowania.

Naprawiony błąd DEVELOPMENT_SAVE_PROJECT_FIRST występował również dla zapisanego projektu: JSON.stringify w przeglądarce zapisuje 1.0 jako 1, podczas gdy porównanie SHA-256 obu serializacji uznawało je za różne. Przy dopuszczeniu przygotowania porównywane są teraz wartości JSON, z zachowaniem rozróżnienia liczb, wartości logicznych, tekstu i brakujących pól. Rzeczywiste zmiany nadal wymagają zapisu. Zapisane skróty, historia i format danych nie są zmieniane.

Start Studio zachowuje konkretny, oczyszczony kod błędu profilu zamiast samej nazwy RuntimeProfileError. Nie ujawnia treści poświadczeń. Ta zmiana diagnostyczna nie usuwa dowolnych błędów konfiguracji.

Rozpakuj paczkę w Downloads, poza projektem. Zatrzymaj run_studio.py w PyCharm. Następnie w katalogu zawierającym APPLY_R16_3.py wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_3.py -Apply
```

Bez -Apply otrzymasz plan bez zapisu. Instalator zachowuje workspace, profil połączenia, profil logowania, własne pliki, .git i .venv; odmawia nadpisania zmienionych plików. Jeżeli wykryje działający broker projektu, zakończ go poleceniem Zakończ w jego menu — przycisk X jedynie ukrywa okno. Instalator nie uruchamia usług i nie wysyła pytań do SaaS.

Po instalacji uruchom dotychczasowy run_studio.py i odśwież UI przez Ctrl+F5. Ponownie wskaż artefakt, otwórz Rozwój gałęzi, wpisz cel i użyj Podgląd promptu. PREPARED potwierdza lokalne przygotowanie. Dopiero Zaplanuj w tle uruchamia zapytanie. Jeżeli projekt rzeczywiście zawiera niezapisane zmiany, zapisz je najpierw w Studio.

Świeży odczyt MOON podczas przygotowania R16.3 wykazał cztery dostępne lokalne usługi, READY i COMPOSER_OBSERVED. Nie wysłano pytania ani nie potwierdzono odpowiedzi lub utworzenia wątku SaaS. R16.3 zachowuje istniejący transport Node/Electron i MCP; nie dodaje bezpośredniego klienta HTTP ChatGPT.

Po zatrzymaniu Studio można przywrócić kod za pomocą dokładnej ścieżki kopii podanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_3.py -RollbackBackup 'ścieżka kopii' -Apply
```

Późniejsze własne zmiany blokują ich nadpisanie podczas rollbacku. Sam plan lub odczyt stanu nie ponawia wysyłki.
