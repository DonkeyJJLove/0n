# R16.9.5 — trwałość i cykl życia kontraktów komunikacji

## Zaobserwowana przyczyna

Instalacja zgłoszona przez operatora miała manifest R16.9.4, a trwała baza `communication/devices.sqlite3` zawierała kontrakt `contract-fleet-implementation-r16-8` z wcześniejszym schematem. R16.9.4 dodał `verification_profile` i `needs.destination` pod tym samym identyfikatorem. Inicjalizacja zwracała istniejący rekord bez migracji, natomiast przygotowanie misji porównywało go z nowym schematem. Skutkiem był `FLEET_ROUTE_CONTRACT_CHANGED` przed utworzeniem nowego żądania. To błąd aktualizacji aplikacji, nie błąd operatora ani dowód awarii transportu SaaS.

Dotychczasowe testy tworzyły port V2 od razu na pustej bazie. Instalator prawidłowo zachowywał workspace, lecz brakowało testu uruchomienia nowego kodu na wcześniej istniejącym kontrakcie. Sam test instalacji plików nie wykrywa niezgodności trwałej konfiguracji.

## Zmiana konstrukcji

Nowa polityka `IMMUTABLE_FLEET_ROUTE_BUNDLE_V1` używa istniejącego właściciela `CommunicationDevices`. Każdy z trzech rekordów ma identyfikator wyliczony z rodzaju, profilu, polityki i pełnych znormalizowanych danych. Zmiana schematu tworzy nowy kontrakt; dokładna referencja kontraktu uczestniczy w identyfikatorze bindu, a referencja bindu w identyfikatorze funkcji. Urządzenie SaaS również jest związane dokładną referencją. Dane nie są nadpisywane pod wcześniejszą tożsamością.

Wszystkie trzy rekordy i ich outbox powstają w jednej transakcji SQLite. Awaria dowolnego zapisu wycofuje cały nowy graf. Ponowna inicjalizacja weryfikuje istniejącą identyczną definicję. Współbieżne procesy uzgadniają ten sam kompletny graf; nie tworzą kolejnych rewizji dla tej samej definicji. Konflikt treści, rewizji lub statusu pod własnym identyfikatorem daje konkretną blokadę. Nie jest naprawiany przez ciche nadpisanie.

Nowa misja zapisuje dokładne referencje i `route_contract` z digestem pakietu oraz obu schematów. Dane te uczestniczą w digescie przygotowanego runu i kryteriów programu. Odczyt oraz walidacja bieżącego stanu używają wyłącznie referencji tej misji. Nie wyszukują najnowszej funkcji po wspólnej nazwie profilu. Przed wykonaniem nadal wymagane są zgodne aktualne heady, status ACTIVE, niezmienione krawędzie, urządzenie i ograniczenia szablonu.

Rekordy użytkownika, stare rekordy aplikacji, sesje, binding_epoch i wcześniejsze żądania nie są migrowane ani kasowane. Odczyt historii nie wymaga utworzenia najnowszej trasy. Kolejne przygotowanie nowej misji materializuje nowy graf konfiguracji; aktywacja i wysyłka pozostają oddzielnymi działaniami operatora i istniejącego transportu.

## Schemat i instrukcja należą do konkretnego programu

Zamknięty katalog zawiera pełne, przypięte schematy V1 oraz V2 z R16.9.3 i R16.9.4. Nie przyjmuje dowolnego podobnego JSON Schema. Nowy generowany schemat wymaga jawnego dodania wersji do katalogu; sama zgodność nazwy `schema` nie wystarcza. Pełne definicje są plikami danych, ich kanoniczne hashe są sprawdzane przy odczycie.

Przygotowanie nowego programu zamraża pełną instrukcję planowania i jej SHA-256. Późniejsze odświeżenie podglądu nie generuje innej instrukcji z aktualnego kodu. Starszy podgląd może być odczytany tylko po sprawdzeniu jego dokładnego skompilowanego źródła. Brak lub uszkodzenie snapshotu nie uruchamia generatora nowych instrukcji pod starą zgodą.

Starsze niewysłane programy PREPARED/OUTLINE_READY wymagają nowego przygotowania i nowego jawnego uruchomienia. Nie przepisuje się ich programów. Już zapisane `sequence.calls` i wymiany zachowują dokładne bajty, schematy, identyfikatory i hashe. Kompresja koperty SaaS rozpoznaje wszystkie jawnie wspierane stare schematy, zachowując ich własne hashe i wymagania opisu. Nie wymaga nowych nazw pól w wiadomości napisanej według starego schematu. Zmienione lub nieznane schematy pozostają pełne i nadal podlegają limitowi transportu.

## Dowody i granice

Nowe testy zaczynają od wypełnionego workspace, a nie od seeda aktualnej wersji. Obejmują stary port R16.9.3, port R16.9.4, historyczną misję, sesję i własny bind operatora, wielokrotne otwarcie, współbieżną inicjalizację, rollback drugiego zapisu, zmianę headu, archiwizację, brak rekordu, niespójne referencje i podmianę receipt. Osobna próba używa dokładnych rekordów trasy odczytanych ze zgłoszonej instalacji i przechodzi przez kontrolowane odpowiedzi, dziewięć testów launchera, recenzję, zapis oraz readback w pliku tymczasowym.

Nie wysłano nowej wiadomości do rzeczywistego SaaS i nie wywołano rzeczywistej inferencji lokalnej. Ogólne odzyskiwanie przerwanej fazy workera po restarcie nadal nie jest ukończone. Katalog sprawdzeń nie stanowi dowodu realizacji dowolnego celu. Zapisany profil jest deklaracją możliwości, nie zgodą ani dowodem wykonania. Ta zmiana dotyczy cyklu życia tras floty; nie migruje globalnie innych konfiguratorów i kontraktów federacji.
