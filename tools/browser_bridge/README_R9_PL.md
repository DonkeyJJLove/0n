# Most SaaS R9: uruchomienie, sesja i transport

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Most korzysta z istniejącego profilu `C:\Users\OPERATOR\AppData\Local\LION\r24-c2-staging-browser` i przypiętego Electron 44.4.3. Oryginalnego Desktopu, jego źródeł ani `node_modules` nie zmienia. Nowa kopia ma 41 plików; własny serwer na `127.0.0.1:8794` wykorzystuje wbudowany `node:http`. Nie wymaga Express ani `NODE_PATH`. To usuwa zaobserwowany błąd `Cannot find module 'express'` występujący w skopiowanym runtime R8.2.

Przed otwarciem okna launcher weryfikuje bajty źródeł, kopii i `electron.exe`, następnie uruchamia ten sam Electron w trybie Node. Preflight sprawdza składnię 18 modułów JavaScript, odrzuca zewnętrzne importy spoza Electron/builtinów, ładuje moduły aplikacji i sprawdza `node:sqlite` na bazie w pamięci. Błąd kończy się JSON `BLOCKED` przed otwarciem GUI. `--check` wykonuje wyłącznie ten odczyt:

```powershell
.\.venv\Scripts\python.exe .\tools\browser_bridge\launch_scoped_browser.py --workspace .\workspace --check
```

`PREFLIGHT_READY` nie oznacza zalogowania do SaaS ani gotowości odpowiedzi modelu.

## Rozdzielone stany

| Odczyt | Co potwierdza | Czego wymaga oddzielnego dowodu |
| --- | --- | --- |
| `/health` | Własny proces, zgodny SHA źródła, zatrzymana automatyczna kolejka | Sesja konta, powiązanie rozmowy, odpowiedź SaaS |
| `/v1/session/status` | Chwilową obserwację interfejsu własnej przeglądarki | Tożsamość konta, MCP attestation, canonical external bridge |
| `/v1/canonical/status` | Stan dokładnego transportu i odczyt receiptów własnych przyjętych żądań | Pełna odpowiedź modelu i wykonanie zadania |
| Kanoniczne wiadomości i events | Tożsamość rozmowy, epokę bindingu i poszczególne legi | Zgoda na materialne wykonanie kodu |

`session_observed` przyjmuje `COMPOSER_OBSERVED`, `AUTH_OR_UI_REQUIRED`, `WORK_MODE_FORBIDDEN` lub `RENDERER_UNAVAILABLE`. Sygnał edytora jest heurystyką UI, a nie poświadczeniem zalogowania. Odpowiedź zawsze oznacza `session_attestation: NOT_ASSERTED`, `canonical_binding: NOT_ASSERTED`, `observation_source: UI_HEURISTIC`. Nie zwraca treści DOM, cookies, tokenów, promptu ani pełnych adresów z parametrami logowania.

## Logowanie operatora

Pokład Sterowania może wywołać `POST /v1/session/open` z dokładnym body `{"target":"login"}` albo `{"target":"project"}`. Żaden inny adres ani dodatkowe pole nie jest akceptowane. Operacja pokazuje własne okno, wybiera SaaS i kieruje do stałego `https://chatgpt.com/auth/login` albo przypiętego projektu. Zwraca `OPEN_REQUESTED`; operator sam wybiera konto, podaje dane i kończy logowanie w tym oknie. Należy używać metody logowania obsługiwanej przez widoczną stronę i istniejący profil. Nie otwiera to sesji w arbitralnej karcie zewnętrznej przeglądarki.

Te same polecenia są w menu **Intelligence**: „Pokaż sesję SaaS (bez nawigacji)”, „Otwórz projekt SaaS (bez wysyłania)”, „Zaloguj do ChatGPT (operator)” i „Stan sesji SaaS (obserwacja UI)”. Pierwsza operacja tylko pokazuje okno, więc nie przekierowuje trwającej rozmowy. Nawigacja logowania/projektu wymaga zatrzymanej kolejki i braku aktywnej lub niepewnej wysyłki. Podczas ładowania strony blokada wyklucza równoległy dispatch.

Endpointy sesji i canonical wymagają backendowego `X-LION-Token` z istniejącego pliku ingressu. Przeglądarka WWW z dowolnym nagłówkiem `Origin` nie może korzystać z tego API. Token nie trafia do frontendowego JavaScript Studio. Logowanie nie włącza mediatora, automatycznego opróżniania kolejki ani wysyłania zaległych wiadomości.

## Aktualizacja R8.2

Przed Apply zamknij Run Studio w PyCharm oraz osobne okno **LION Broker** przez **LION → Zakończ** lub przycisk X. Nie trzeba zamykać innych okien Chrome/Electron. Builder odmówi migracji, jeśli port 8794 ma aktywnego właściciela.

Znany poprzedni profil R8.2 `4edce1d875b1832a0417352fcf3e8a78379818e1b04bdba21f3a37073d773597` jest migrowany tylko po weryfikacji całego starego zestawu 39 plików. Plan zwraca `UPDATE_PREPARED_FROM_R8_2`; Apply zwraca `UPDATED_PREPARED_FROM_R8_2`. Nowa kopia powstaje obok poprzedniej; zmienia się atomowo tylko własny `prepared.json`. Stara kopia zostaje. Nieznany wskaźnik, lokalnie zmieniona kopia lub zmiana wskaźnika w trakcie operacji blokują podmianę.

Nawet po zalogowaniu każde wysłanie SaaS nadal wymaga dokładnego kanonicznego żądania i jawnego przyjęcia jednej próby. Niepewny wynik wysyłki wymaga odczytu i rekonsyliacji; nie uprawnia do ponownego kliknięcia wyślij.
