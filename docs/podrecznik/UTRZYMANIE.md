# Utrzymanie, testy i odtwarzanie

## Sprawdzenie działającego Studio

Jeśli używasz ikony obok zegara, stan i polecenia dla swojej instancji znajdziesz w [instrukcji zasobnika Windows](ZASOBNIK-WINDOWS.md).

Bieżący przebieg testu znajdziesz w **Projekt i pliki**. Otwórz ikonę elementu, odczytaj obserwację i porównaj ją z poprzednim przebiegiem. Stan `BLOCKED` oznacza, że Studio pozostawiło blokadę pracy po teście. [Procedura diagnostyczna i lokalny dziennik](NADZOR.md)

Poniższe polecenia w PowerShellu odczytują adres lokalny. Pierwsze potwierdza odpowiedź serwera. Drugie wskazuje katalog źródeł i bazę obsługiwaną przez tę instancję. Trzecie pokazuje stan połączenia SaaS. Kontrolę wykonaj na komputerze, na którym pracuje Studio.

```powershell
$url = 'http://127.0.0.1:18765'
Invoke-RestMethod "$url/api/health"
Invoke-RestMethod "$url/api/registry/workspace" | Select-Object root,database,default_project_id
Invoke-RestMethod "$url/api/canonical/status" | Select-Object status,reason,readiness_phase,live_saas_roundtrip
```

| Objaw | Co sprawdzić | Jak kontynuować |
| --- | --- | --- |
| `WinError 10048` | `Get-NetTCPConnection -State Listen -LocalPort 18765` i pole `OwningProcess`. Dla instancji Studio sprawdź jej katalog i bazę powyższymi poleceniami. | Jeśli jest to właściwa instancja, otwórz jej adres lub użyj zwykłego **Run** bez argumentów. Dla niezależnej demonstracji wskaż osobny port i workspace. |
| `/api/health` odpowiada, ale brak odpowiedzi modelu | Zobacz **Połączenie SaaS / LOCAL**, właściwy kanał, identyfikator żądania i historię. | Sprawdź gotowość wybranego modelu, następnie wykonaj pojedynczą próbę w jego kanale. |
| `LOGIN_REQUIRED` lub `CANONICAL_SESSION_NOT_OBSERVED` | Stan sesji u właściciela integracji SaaS. | Zaloguj się w odpowiednim oknie i odczytaj ponownie stan połączenia. |
| Upłynął czas obserwacji, a odpowiedź może nadal nadejść | Identyfikator pierwotnej sesji, żądania, aktualnego wywołania i jego zapis transportowy. | Wybierz **Odczytaj stan** lub **Odczytaj wywołanie** dla tego samego przebiegu. Ponowne wysłanie jako nowej wiadomości utworzyłoby oddzielną próbę. |
| Zapis projektu kończy się konfliktem rewizji | `expected_revision` edytowanego projektu i numer aktualnej rewizji. | Odczytaj aktualny stan, porównaj zmiany i zapisz uzgodniony wynik. |
| Start został zatrzymany podczas migracji workspace | Komunikat migracji, katalog podany w poleceniu startowym i dostępna spójna kopia. | Diagnozuj na kopii danych. Po udanym odtworzeniu sprawdź listę projektów i otwórz projekt po identyfikatorze. |
| Rejestr zgłasza zmianę przypiętego źródła lub profilu | Rewizja źródeł, wersja profilu, SHA-256 pliku i pierwotny wpis w dzienniku. | Dopasuj kod i profil lub właściwe wydanie usługi przed ponowieniem. |

### Studio odpowiada, ale model i bramka są niedostępne

Jeżeli `/api/health` odpowiada, a rozruch zgłosił `RUNTIME_FILE_PIN_CHANGED`, Studio może pokazywać scenę, mimo że lokalny model i bramka pozostają niedostępne. W **Autonomy → Usługi** odczytaj stan obu usług. Zachowaj nazwę pliku wskazaną w pierwszym błędzie.

Na stanowisku z tym profilem wzorcem są sumy SHA-256 zapisane w prywatnym profilu powiązanym z właścicielem. Kontrola obejmuje 16 przypiętych plików i jeden skrypt pomocniczy. Porównaj lokalne pliki w `workspace/runtime/browser_bridge/source-capsule-r16_5_1` z odpowiadającymi im wpisami profilu. Niezgodność wskazuje, które bajty wymagają uzgodnienia. Gotowość modelu i bramki potwierdź oddzielnie przez odczyt stanu każdej usługi.

## Instalacje z wykonawcami zewnętrznymi

W odczytanej konfiguracji stanowiska referencyjnego Studio działało na porcie 18765, lokalny serwer modelu na 8772, gateway na 8780, most przeglądarki na 8794, Mission Control na 8766, ingress na 8791, a transport MCP na 8792. Numery portów opisują tę konkretną instalację. Własny profil może używać innego układu.

Gateway uruchamiany przez launcher stanowiska weryfikuje dokładny commit, drzewo i pliki instalacji panelu PR456. Mission Control, ingress i tunel były utrzymywane również przez jednostki WSL. Samo pobranie źródeł Studio dostarcza kod edytora, zasoby UI i testy. Uruchomienie wykonawców wymaga odpowiednich binariów, modelu, usług i własnego profilu połączeń. Archiwizacja repozytorium pierwotnego ma osobny zakres od utrzymywania lokalnych wydań używanych przez gateway.

Opcja `--no-runtime` zapobiega startowi usług z profilu przez nowo uruchamiane Studio. Usługa, która już działa pod innym właścicielem, ma własny cykl życia. Stan `LISTEN` oznacza działające gniazdo. Poprawność odpowiedzi sprawdź na danej ścieżce przez zapytanie aplikacyjne i ponowny odczyt wyniku.

## Testy

Z katalogu repozytorium możesz uruchomić poniższe wąskie zestawy w osobnych procesach. W świeżym środowisku ustaw ścieżkę do katalogów źródłowych, z których testy importują moduły. Wykonują się z interpreterem projektu. Pierwszy test używa serwera testowego i sprawdza ponowne uruchomienie tego samego projektu z PyCharma.

```powershell
$py = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = (Resolve-Path .\src).Path + ';' + (Resolve-Path .\tools).Path
& $py -B .\tests\test_run_studio_existing_instance.py -v
& $py -B .\tests\test_studio_lpcl.py -v
& $py -B .\tests\test_studio_artifact_registry.py -v
& $py -B .\tests\test_studio_r8_2_conversations.py -v
```

Pełny lokalny runner `run_checks.py` odkrywa pliki `tests/test_*.py` i testy indeksowania, następnie wykonuje sprawdzenie geometrii. Uruchamiaj go w przeznaczonym do testów środowisku. Zestawy dotyczą różnych wydań i granic wykonania. Odczytaj listę niepowodzeń, pominiętych testów, użyte wersje zależności oraz kod wyjścia. Udana kompilacja LPCL potwierdza przygotowanie programu. Uruchomienie misji i odbiór jej efektu mają osobne kryteria.

```powershell
& $py -B .\run_checks.py
$LASTEXITCODE
```

## Kopia danych stanowiska

Git zachowuje źródła, dokumentację i historię zmian kodu. W celu odtworzenia własnego stanowiska zachowaj także używany workspace, konfiguracje i przypięte wydania wymaganych usług. Przed wykonaniem kopii całego workspace zakończ pracę procesów zapisujących do tego katalogu i upewnij się, że nie trwa rozpoczęta operacja. Następnie skopiuj katalog danych w całości do prywatnego miejsca. Przy kopii czynnej pojedynczej bazy użyj mechanizmu backupu SQLite. Osobne kopie baz wykonane w trakcie pracy mogą przedstawiać różne chwile jednej operacji.

Odtwórz kopię do **nowego** katalogu. Uruchom Studio z `--workspace` wskazującym ten katalog, oddzielnym portem i wyłączonym automatycznym startem runtime. Sprawdź katalog bazy przez `/api/registry/workspace`, następnie listę projektów, wybraną rewizję i historię. W razie odtwarzania R24 użyj `r24_conversations.py --db <kopia> verify`, a potem odczytaj konkretne wiadomości i zdarzenia.

## Jak zgłosić problem

Podaj wersję z `/api/health`, polecenie startu, system operacyjny, typ wykonawcy, etykietę przycisku i pierwszy pełny komunikat błędu. W zgłoszeniu dotyczącym działania dodaj identyfikator próby i stan z ponownego odczytu. Z publicznego załącznika usuń prywatną treść rozmów, poświadczenia, ścieżki osobiste i pliki danych stanowiska. `/api/state` zawiera lokalny token operacyjny. Do zgłoszenia o dostępności wystarcza odpowiedź `/api/health`.

Podstawą opisu są [sprawdzanie runtime](../../src/lion_studio/runtime_bootstrap.py), [launcher gatewaya](../../tools/runtime_gateway.py), [serwer Studio](../../src/lion_studio/server.py), [obsługa workspace](../../src/lion_studio/workspace_db.py) oraz [runner testów](../../run_checks.py).
