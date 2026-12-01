# Interfejs HTTP, zapisy i odczyt wyniku

Domyślny adres Studio to `http://127.0.0.1:18765/`. Do sprawdzenia działającego projektu służą dwa osobne odczyty. Pierwszy zwraca wersję i tryb serwera. Drugi identyfikuje źródło oraz bazę projektu, do którego podłączony jest proces.

```powershell
$studio = 'http://127.0.0.1:18765'
Invoke-RestMethod "$studio/api/health"
Invoke-RestMethod "$studio/api/registry/workspace" | Select-Object root, database, default_project_id
```

## Rodziny interfejsu

| Obszar | Wejście przykładowe | Co można ustalić |
| --- | --- | --- |
| Projekt i stan | `GET /api/projects`, `GET /api/project`, `GET /api/events` | Lista projektów, dokument wybranego projektu i historia jego rewizji. |
| Model źródeł | `GET /api/source/info`, `GET /api/documentation/status` | Zakres skonfigurowanego źródła oraz stan modelu dokumentacji. |
| Katalog i rejestr | `GET /api/architecture/catalogs`, `GET /api/registry/history` | Lista katalogów i historia konkretnego artefaktu. Liczba węzłów wizualizacji zależy od zakresu indeksowania. |
| Kompilacja | `GET /api/lpcl/default`, `POST /api/lpcl/compile` | Tekst wejściowy programu, poprawność jego reprezentacji oraz wynik kontroli przed wykonaniem. |
| Funkcje i urządzenia | `GET /api/devices/schema`, `GET /api/devices/record` | Kontrakt API oraz konkretna rewizja funkcji, powiązania, kontraktu lub urządzenia. |
| Komunikacja | `GET /api/devices/invocation`, `GET /api/devices/timeline` | Stan wywołania o danym `id` i lista wywołań dla `session_id`. |
| Runtime | `GET /api/services/status`, `GET /api/canonical/status` | Obserwacja usług, bramki i wymagań sesji. Nasłuch TCP, zdrowie HTTP i ukończone wywołanie modelu odpowiadają na trzy osobne pytania. |
| Rozwój i Help | `GET /api/development/problem/control`, `GET /api/help/history` | Stan wskazanej misji i jej kontynuacji lub historia opisu wskazanego podmiotu. |
| META-SBOM R1 | `GET /api/meta-sbom/status`, `POST /api/meta-sbom/control` | Odczyt chronionego zakresu, decyzje dla generacji i wyniki porównania plików. Obie trasy wymagają tokenu Studio. Decyzja w przeglądarce wymaga również jednorazowego kodu operatora. [Procedura](META-SBOM.md) |
| Nadzór startowy | `GET /api/supervision`, `GET /api/supervision/activity`, `GET /api/supervision/events?run_id=…` | Wynik startu, incydenty z rejestratora i zdarzenia wskazanego testu. [Znaczenie stanów](NADZOR.md) |
| Obserwacja projektu | `GET /api/live/status?project_id=…`, `POST /api/live/reconcile` z polem `project_id` | Stan ostatniego uzgodnienia, generacja i zakres. Wymuszenie ponownego odczytu pozostawia historię decyzji operatora. |
| Widok i pliki obserwacji | `GET /api/live/view`, `GET /api/live/files`, `GET /api/live/read` | Wskaż `project_id` i `generation`. Dla odczytu pliku podaj dodatkowo względne `path`. Lista obsługuje opcjonalne `path`, `q`, `offset` i `limit`. |
| Przenośna definicja | `GET /api/project-definition?project_id=…`, `POST /api/project-definition/import` | Eksport publicznych pól, import ze sprawdzeniem schematu i oczekiwanej rewizji. [Format](../model/README.md) |
| Ślad i diagnostyka | `GET /api/debug/status`, `GET /api/debug/events` | Bieżąca konfiguracja rejestratora i zdarzenia wybranego komponentu. Interfejs debug stosuje kontrolę tokenu. |

### Jak czytać indeks

W tablicy `http_declarations` pliku [indeks-zrodel-api.json](indeks-zrodel-api.json) zapisano pary metoda–ścieżka dostępne w analizowanych deklaracjach publicznego drzewa. Pola `routes` i `verbs` podają liczbę par oraz podział według metody HTTP. Każdy rekord wskazuje plik Pythona, symbol i numer linii. Przykładowo rodzina `/api/development/` prowadzi do odrębnych właścicieli historii, analizy i sterowania problemem. Wykaz uwzględnia ścieżki jawne, rodziny z przekazaniem sufiksu i rejestr operacji przestrzeni funkcjonalnych. Zewnętrzne API bramki oraz wewnętrzne identyfikatory poleceń brokera mają własne kontrakty. Indeks jest odczytem deklaracji z kodu. Test konkretnej trasy powinien sprawdzać jej parametry, odpowiedź oraz wymagany stan wykonawcy.

W PowerShellu można wyszukać deklaracje interesującej funkcji bez uruchamiania serwera.

```powershell
$index = Get-Content -Raw -Encoding UTF8 .\docs\podrecznik\indeks-zrodel-api.json | ConvertFrom-Json
$index.http_declarations |
    Where-Object { $_.path -like '/api/devices/*' } |
    Select-Object method, path
```

### Kontrakt sesji i wywołania

1. Odczyt rekordu `FUNCTION` zwraca jego `id`, `revision` i `digest`. Wskazane powiązanie wybiera wersję kontraktu i urządzenia.
2. `POST /api/devices/session/create` przyjmuje `session_id` i referencję do funkcji. Odpowiedź wiąże sesję z wybranymi wersjami.
3. `POST /api/devices/plan` przyjmuje `request_id`, `session_id` i obiekt `input`. Plan zwraca m.in. sterownik oraz `plan_digest`. Na tym etapie operator może sprawdzić adresata i kontekst.
4. `POST /api/devices/execute` przyjmuje identyfikator żądania i zaakceptowany skrót planu. Po wysłaniu właściciel transportu rejestruje przebieg. Powrót klienta po przerwie polega na odczycie istniejącego identyfikatora.
5. `GET /api/devices/invocation?id=…` oraz `GET /api/devices/timeline?session_id=…` pozwalają sprawdzić stan transportu, odpowiedź, wynik walidacji i powiązanie z właściwą sesją. Stan `OUTPUT_INVALID` oznacza, że przekazana odpowiedź nie spełniła schematu wyjścia.

Referencyjny klient przeglądarkowy znajduje się w [communication-devices.js](../../src/lion_studio/web/communication-devices.js), a reguły planowania i wykonania w [communication_devices.py](../../src/lion_studio/communication_devices.py).

## Dane trwałe

W tabeli ścieżki względem katalogu roboczego oznaczają domyślny katalog `workspace/` albo inny katalog wskazany parametrem `--workspace`.

| Magazyn | Właściciel i zawartość |
| --- | --- |
| `studio.sqlite3` | Wspólna baza projektów i rewizji, katalogów, wiedzy, odczytów, programów, rejestru artefaktów oraz wybranych dzienników. Poszczególne moduły zarządzają własnymi tabelami. [workspace_db.py](../../src/lion_studio/workspace_db.py) koordynuje połączenia i migracje. |
| `communication/devices.sqlite3` | [CommunicationDevices](../../src/lion_studio/communication_devices.py) przechowuje wersje obiektów, przestrzenie, sesje, wywołania, zdarzenia oraz kolejkę odwzorowań do rejestru. Transakcje korzystają z WAL i `BEGIN IMMEDIATE`. |
| `holomosaic/broker.sqlite3` | [Holomosaic](../../src/lion_studio/holomosaic.py) utrwala rozmowy, wymiany, artefakty, relacje i zdarzenia transportu. Przy starcie wybrane nieukończone stany przechodzą do `RECOVERY_REQUIRED`. |
| `logs/supervision/<run_id>.jsonl` | [Supervisor](../../src/lion_studio/supervision.py) rejestruje przebieg testu, wyniki sond i wynik analizy LOCAL. |
| `diagnostics.sqlite3` | [diagnostics.py](../../src/lion_studio/diagnostics.py) zapisuje ustawienia i zdarzenia ze znacznikiem sesji i śladu. Utrata szczegółowego logu ma inne znaczenie niż utrata rewizji projektu. |
| Baza SQLite wskazana przez `r24_conversations.py --db` | Dedykowany interfejs rozmów R24. `verify`, `messages` i `events` obsługują sprawdzanie oraz odczyt danych. Zapis wymaga bazy roboczej rozpoznawanej przez program. Stan `PERSISTED` rozlicza zapis wiadomości, a stan odpowiedzi obok urządzeń komunikacyjnych wymaga odczytu od providera. |

Zapis projektu i publikacja rewizji w rejestrze korzystają z oczekiwanej rewizji. Przy konflikcie klient powinien odczytać bieżącą wersję i porównać własną zmianę z historią. Projekt, katalog, urządzenie komunikacyjne i rozmowa R24 mają odrębne przestrzenie identyfikatorów.

W pobliżu wspólnej bazy mogą istnieć wcześniejsze pliki `architecture.sqlite3`, `knowledge.sqlite3`, `readings.sqlite3`, `control.sqlite3`, `broker.sqlite3` i `routing.sqlite3`. Mechanizm migracji odczytuje znane tabele i rejestruje import. Zmianę starych danych po migracji raportuje ostrzeżeniem. Plik `broker.sqlite3` w głównym katalogu roboczym i plik o tej samej nazwie w podkatalogu `holomosaic` pełnią różne role.

Kopia repozytorium Git zabezpiecza wersjonowane źródła. Kopia działającego projektu wymaga także spójnego stanu używanych baz i konfiguracji lokalnej. Dla SQLite w trybie WAL używa się mechanizmu kopii SQLite albo kopii wykonanej po poprawnym zatrzymaniu wszystkich właścicieli zapisów. Surowe bazy mogą zawierać rozmowy, treść artefaktów i identyfikatory połączeń.

## Dostęp i błędy

Serwer wiąże się z `127.0.0.1`, sprawdza nagłówek `Host` oraz obecny w żądaniu `Origin`. Zwykłe operacje POST wymagają `application/json` i `X-Lion-Token` sesji Studio. Wybrane operacje wykonawcy transportowego mają odrębne uwierzytelnienie. Odpowiedź `/api/state` zawiera token sesji, dlatego do raportów zdrowia należy odczytywać `/api/health` lub wybrane pola z `/api/registry/workspace`. Posiadanie tokenu UI nie potwierdza tożsamości zewnętrznego providera ani ukończenia dyspozycji.

| Kod odpowiedzi z handlera Studio | Sprawdzenie klienta |
| --- | --- |
| 400 / 422 | Porównaj pola wejściowe i ich typy z kontraktem operacji. Dla błędu walidacji projektu sprawdź pole `issues`. |
| 403 | Sprawdź lokalny adres, pochodzenie oraz aktualność sesji. |
| 404 | Sprawdź istnienie żądanej trasy, zasobu lub wersji. |
| 409 | Odczytaj aktualną rewizję i historię przed ponowieniem. |
| 413 / 415 | Sprawdź rozmiar żądania i typ jego zawartości. |
| 500 | Powiąż obserwację klienta z diagnostyką serwera i identyfikatorem żądania. |
