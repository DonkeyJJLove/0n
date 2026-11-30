# Studio R8.1 — poprawka pustej odpowiedzi HTTP

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R8.1 zachowuje funkcje R8 i format danych. Poprawka obejmuje obsługę HTTP oraz uruchamianie: awaria zapisu do konsoli nie może przerwać odpowiedzi, niepełne żądanie ma otrzymać odpowiedź błędu, a na Windows port jest zajmowany wyłącznie przez jeden serwer. Instalator PowerShell sprawdza również, czy wskazany projekt nadal ma działający proces Studio, zanim rozpocznie aktualizację.

## Ustalenia z MOON

Zrzut pokazał `ERR_EMPTY_RESPONSE` pod `http://127.0.0.1:18765/`. Bezpośredni odczyt na MOON, z pominięciem proxy, potwierdził zamknięcie połączenia bez odpowiedzi dla `/`, `/api/health` i `/app.js`. Port należał do Pythona uruchamiającego właściwy `run_studio.py`; hash zainstalowanego `server.py` był zgodny z R8.

Ten sam handler R8 uruchomiony osobno na tym samym Windows, pod Pythonem 3.13.13 i na wolnym porcie, zwrócił trzy poprawne odpowiedzi 200. Próba nie otwierała bazy danych użytkownika. Nie uzyskano tracebacku procesu obsługującego 18765, dlatego konkretna przyczyna incydentu pozostaje niepotwierdzona.

W kodzie potwierdzono mechanizm pozwalający uzyskać identyczny objaw: `send_response()` wywołuje logowanie przed wysłaniem nagłówków, a wcześniejszy logger mógł zgłosić wyjątek przy zapisie do zamkniętego lub uszkodzonego stdout. R8.1 odseparowuje tę diagnostykę od odpowiedzi. Usuwa także zależność logowania błędnego żądania od obecności jeszcze nieustalonej ścieżki.

Na Windows R8.1 wyłącza `SO_REUSEADDR` i stosuje `SO_EXCLUSIVEADDRUSE`, jeżeli opcja jest dostępna. Konflikt portu ma zakończyć start czytelnym błędem, aby operator mógł zatrzymać poprzedni proces albo wybrać inny port. Współdzielenie portu nie zostało potwierdzone jako przyczyna tego incydentu.

## Zastosowanie w dotychczasowym projekcie

Zapisz pracę i zatrzymaj wszystkie uruchomienia Studio oraz osobny broker w PyCharm. Zamknięcie karty przeglądarki pozostawia serwer aktywny. Zachowaj kopię aktywnego workspace po zatrzymaniu procesów. Instalator nie usuwa bazy i nie resetuje modeli.

Rozpakuj pełny ZIP R8.1 obok projektu. W PowerShell przejdź do folderu zawierającego `APPLY_R8_1.ps1`. Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R8_1.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R8_1.ps1" -Apply
```

Pierwsza komenda wyświetla plan. Druga sprawdza uruchomione procesy wskazanego projektu, stosuje sprawdzony manifest, tworzy kopię zastępowanych plików i weryfikuje wynik. Gdy zgłosi działające PID, zakończ wskazane uruchomienia Studio w PyCharm albo sprawdź je w Menedżerze zadań. Nie kończ zbiorczo wszystkich procesów Python. Przy innym katalogu podaj `-Target` w obu komendach. Lokalnie zmienione pliki pozostają konfliktem wymagającym scalenia.

## Pierwszy start kontrolny

Do pierwszej próby wybierz nowy port 18766. W konfiguracji Run w PyCharm ustaw skrypt `run_studio.py`, dotychczasowy interpreter `.venv` i parametry:

```text
--port 18766 --no-browser
```

Możesz też uruchomić bezpośrednio interpreter z PowerShell:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -u 'C:\Users\OPERATOR\PycharmProjects\0!n\run_studio.py' --port 18766 --no-browser
```

Oczekiwany komunikat startowy zawiera `LION Polyhedral Studio 8.1`. Otwórz najpierw:

```text
http://127.0.0.1:18766/api/health
```

Odpowiedź JSON powinna zawierać `ok: true` i `version: "8.1"`. Następnie otwórz `http://127.0.0.1:18766/` i wykonaj Ctrl+F5. Otwarcie starego adresu 18765 może nadal kierować do innego pozostawionego procesu.

Można wrócić do portu 18765 po zatrzymaniu jego poprzedniego właściciela. Bieżącego właściciela sprawdzisz odczytowo:

```powershell
Get-NetTCPConnection -LocalPort 18765 -State Listen |
    Select-Object LocalAddress, LocalPort, OwningProcess
```

Jeżeli po uruchomieniu 8.1 na nowym porcie nadal wystąpi pusta odpowiedź, zachowaj pełny komunikat z konsoli PyCharm pojawiający się po odświeżeniu `/api/health`. Sam początkowy banner nie wskazuje miejsca awarii. Nie kasuj workspace ani plików SQLite w celu diagnozy.

## Wykonane próby i ograniczenia

Sześć nowych testów sprawdza zamknięte i uszkodzone stdout, odpowiedzi 200/400/500, ochronę danych logów i konfigurację bind. Kolejne 23 testy regresji obejmują HTTP, wnętrza źródeł, modelowanie i archiwizację.

Bezpośrednia próba na Windows MOON/Python 3.13.13 wykonała zmieniony handler na tymczasowym porcie bez otwierania bazy użytkownika. Dla zamkniętej i uszkodzonej konsoli strona główna, health oraz JavaScript zwróciły 200; obcy Host zwrócił 403, a błędne żądanie odpowiedź 400. Ponowne zajęcie portu zostało odrzucone błędem Windows 10048. Nie zmieniono działającego procesu, plików projektu ani bazy użytkownika. Ta próba potwierdza poprawione mechanizmy HTTP; nie zastępuje odbioru całego interfejsu w przeglądarce ani ustalenia tracebacku pierwotnego procesu.

R8.1 nie zmienia konfiguracji Mission Control, gatewaya lub transportu SaaS. Wcześniejsze raporty R8 opisują właściwy im snapshot. Bieżący zapis poprawki znajduje się w `reports/R8_1_HTTP_VALIDATION.json`.

Instalator przeszedł sześć prób na odizolowanych poprzednikach: autentycznej przesłanej kopii projektu oraz R4–R8. W każdej sprawdzono plan bez zapisów, hashe, zachowanie plików prywatnych, ponowną instalację bez zmian, dokładny rollback i blokadę lokalnych edycji. Dodatkowo PowerShell 5.1 na MOON poprawnie sparsował nowy skrypt i wykonał samą blokadę aktywnego projektu; instalator nie został wtedy uruchomiony.
