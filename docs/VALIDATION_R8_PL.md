# Odbiór 0!n Studio R8 — 18 października 2026

R8 przygotowano z poprzednio dostarczonego wydania R7, zachowując jego kod, zasoby i funkcjonalności. Sprawdzono także autentyczne bajty przesłanego katalogu 0!n jako oddzielny poprzednik instalatora. Ten raport opisuje konkretne wykonane próby, a nie deklarację ukończenia autonomicznej przebudowy całego LION.

## Testy i zachowanie funkcji

Pełna regresja została uruchomiona w dwóch rozłącznych partiach: 347 oraz 307 testów, razem **654**, bez błędów i pominięć. Po końcowym przeglądzie poprawiono edytor argumentów i relacji dla portów LPCL oraz blokadę archiwizacji bieżącego niezapisanego modelu; uzupełniono także oba własne deskryptory Studio o moduły i dokumentację R8. Zmiany te przeszły osobne próby: 15 testów runtime, 41 testów samoopisu/projektu startowego i testy interfejsu. Nowy test eksploratora oraz nowy przypadek portu zwiększyły końcowy zbiór do **656 testów aplikacji**; sześć testów narzędzia indeksującego daje **662 odrębne przypadki**. Powtórnych uruchomień nie doliczono do tej liczby. Rdzeń Python pozostał identyczny po szerokiej regresji.

W początkowej próbie poprawiono nieaktualny monkeypatch R7 nieuwzględniający stałego roota źródeł oraz środowisko runnera testu uruchamiającego podproces. Końcowe właściwe próby przeszły. Nie były to powody do osłabienia walidacji produkcyjnej.

Statyczne porównanie zachowało wszystkie 696 deklaracji klas i funkcji obecnych w R7. Wszystkie 11 modułów JavaScript przeszło kontrolę składni. To osobne rodzaje sprawdzeń; ciągłość nazw nie dowodzi identycznego działania.

## Rzeczywisty przepływ i źródła

Serwer HTTP na losowym porcie, z odizolowanym workspace, obsłużył eksplorację, odczyt, analizę wnętrza funkcji, kandydatów między plikami, geometrię, archiwizację i przywracanie. Sprawdzono odmowy dla błędnego tokenu, Origin, ścieżki, obcego roota, nieaktualnego SHA i wadliwego projektu.

Test wykonany na rzeczywistych źródłach R8 odczytał `source_model.py::project_source_reading` i utworzył **380 artefaktów oraz 807 relacji**, z ciałem, kontraktem, dokumentacją i miejscami wywołań. Walidacja v2 nie zgłosiła błędów. Indeks `docs/model` został odczytany przez jego rzeczywistego konsumenta. Przed i po odczycie porównano hashe źródeł i konfiguracji; nie zostały zmienione. Pokrycie tej projekcji pozostaje ograniczone i jawnie częściowe.

Transakcje źródeł sprawdzono na plikach, katalogach, definicjach Python i sekcjach Markdown. Próby obejmują nieaktualne przypięcia, symbole z dekoratorami, puste ciała Python, zależności dokument–kod, utrzymanie preimages, odczyt po zmianie, ponowienie i przywrócenie. Konflikty z edytorem zapisującym przez podmianę pliku zachowują obce bajty. Nie jest to gwarancja wobec dowolnego procesu piszącego do wcześniej otwartego deskryptora; takie ograniczenie jest opisane w instrukcji.

## Interfejs i geometria

Rygorystyczne substytuty DOM uruchamiają kod produkcyjny. Sprawdzono 16 przepływów menu, dokumentacji i rzeczywistego panelu LPCL oraz 14 przepływów eksploratora. Obejmują trafienie etykiety przez renderer, menu artefaktu i relacji, wyłączenie usuwania fragmentów syntetycznych, argumenty i kontrakt wejściowej relacji LPCL, unieważnienie starego planu, konflikty edytora i komunikat o nowym odczycie. Rejestr sprawdzono także z właściwością `input.list` tylko do odczytu, wyszukiwaniem, filtrami i stronicowaniem; warsztat z archiwizacją i bez literalnego tekstu `null`. Wywołania API w tych testach są podstawiane. Nie są pomiarem wydajności rzeczywistej dużej bazy ani testem renderowania przeglądarki.

Testy geometrii obejmują warstwy zależności, SCC, cykle, jednostki, nieokreślone kąty punktów współpołożonych, jawne siły relacji, przypięte pozycje i ochronę kontekstu. Profil nie zmienia hierarchii, kontraktów ani źródeł. Osobno potwierdzono ośmiościan ścięty: 14 ścian, 24 wierzchołki, 36 krawędzi, po dwie ściany na krawędź i charakterystykę Eulera 2.

## Broker, usługi i dokumentacja

Sprawdzono lokalny LPCL przy niedostępnych usługach zewnętrznych, rzeczywisty związany port z wymaganym argumentem i relacją oraz wykonanie przez provider. Niezależny proces brokera uruchomiony w próbie korzystał z tej samej bazy SQLite i przeszedł kontrolę health. Supervisor obejmuje jedną próbę startu, zależności, blokadę dublowania i jawne stany błędów. Nie uruchamiał zdalnych hostów ani usług użytkownika.

Powiązania dokumentacji przeszły audyt i historię. Skończony profil JSON→Python oraz aktualizacja obserwacji AST→dokument zostały przeprowadzone przez wspólny plan źródeł, z przypięciem obu plików i odmową po zmianie zależnego wejścia. Nie dowodzi to możliwości bezpośredniej kompilacji dowolnej teorii lub tekstu.

## Instalator i zakres odbioru

Instalator przeszedł próby na pięciu odizolowanych poprzednikach: autentycznych przesłanych bajtach użytkownika oraz wydaniach R4, R5, R6 i R7. Plan nie zmieniał projektu. Po apply sprawdzono wszystkie zarządzane hashe; zachowano workspace, Git, PyCharm, wcześniejsze kopie i pliki spoza manifestu. Powtórny apply dawał zero zapisów. Rollback odtworzył dokładne poprzednie bajty, jego powtórzenie było puste, a lokalna edycja blokowała nadpisanie przed pierwszą zmianą.

Próby wykonano w środowisku Linux/Python z testami HTTP i Node. **Nie wykonano instalacji PowerShell ani operacji źródłowych na Windows/NTFS i nie przeprowadzono odbioru w rzeczywistej przeglądarce.** Odczytowa obserwacja MOON potwierdziła nasłuch Studio i lokalnego serwera modeli; nie potwierdziła nasłuchu na oczekiwanych portach Mission Control i gatewaya. To obserwacja jednego momentu i oczekiwanych portów, bez wniosku o innych hostach lub konfiguracjach. Próba odczytu Git przez konto agenta napotkała kontrolę właściciela; nie zmieniano `safe.directory` ani ustawień użytkownika.

SaaS ma trwały tryb przekazania operatorowi; automatyczne uwierzytelnione połączenie z ChatGPT nie jest częścią odbioru. Mission Control i gateway potrzebują właściwych istniejących entrypointów i konfiguracji. Przed pracą na rzeczywistych źródłach należy wykonać opisany w instrukcji lokalny odbiór małego pliku testowego. Pakiet nie został samoczynnie zastosowany w projekcie Windows.

Maszynowy zapis odbioru znajduje się w `reports/R8_VALIDATION.json`.
