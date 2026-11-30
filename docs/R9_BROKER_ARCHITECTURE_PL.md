# R9 — wspólny broker komunikacji 0!n

Broker jest niezależnym elementem aplikacji i właścicielem routingu. Pokład Sterowania przedstawia zamiar operatora, plan, próby i odczytane wyniki. Model lokalny, SaaS, dron logiczny i worker nie stają się odrębnymi światami komunikacji: korzystają ze wspólnego opisu żądania, a ich różne możliwości realizują jawne adaptery. Interfejs graficzny nie wybiera dowolnego adresu, nie przekazuje odpowiedzi modelu do powłoki i nie nadaje authority.

R9 rozwija ten rdzeń bez usuwania modelera, projektów 3D, nawigacji, rejestru artefaktów, procesów, dawnych paneli LPCL i kanonicznych rozmów. Przyrost komunikacji ma własny, jawnie ograniczony zakres. Rejestracja endpointu workera nie poświadcza kontenera Docker, a kandydat programu LPCL nie stanowi uruchomionej misji.

## Przepływ i granice implementacji

```mermaid
flowchart TD
    O["Operator / artefakt"] --> P["Zamiar i dokładny plan"]
    P --> B["Niezależny broker"]
    B --> L["LOCAL: API modelu"]
    B --> S["SaaS: rozmowa i przeglądarka"]
    B --> W["Funkcja / worker deterministyczny"]
    L --> R["Osobne wyniki i pochodzenie"]
    S --> R
    W --> R
    R --> V["Odczyt i uzgodnienie"]
    J["studio.sqlite3: plan i próby"] --- B
```

Są to zaimplementowane drogi adapterów R9. Test rzeczywistego lokalnego workera potwierdza jego obieg HTTP; próbę Electron wykonano na Windows. Droga rzeczywistej odpowiedzi SaaS oraz uruchomienie workera w Docker pozostają osobnymi odbiorami. Diagram nie przedstawia ich jako potwierdzonego deploymentu.

Adres nadawcy w planie jest deklarowanym odniesieniem (`DECLARED_ADDRESS_NOT_VERIFIED_OWNERSHIP`). Sam wpis `artifact_id` lub nazwa portu nie poświadcza jego własności i nie powoduje rozpoznania usługi sieciowej. Rzeczywistą funkcję wybiera zarejestrowany provider i jego kontrakt. Geometria modelera oraz istniejący registry CoreAPI pozostają osobnymi projekcjami, które można dalej formalizować bez nadawania im authority.

## Przedmiot komunikacji

Artefakt ma stabilną tożsamość, wersję opisu i odniesienie do źródła. Połączenie wybiera konkretny port, kontrakt i kierunek. Zawieranie obiektu, relacja semantyczna, zależność procesu oraz fizyczny transport to różne informacje. Rodzic i dziecko mogą działać w jednym procesie, a artefakty na tym samym poziomie mogą znajdować się na różnych hostach.

Ośmiościan ścięty zapewnia 14 ścian do projektowania ról i interfejsów. Jedna ściana może mieć wiele kafli i portów; liczba ścian nie ogranicza liczby wiadomości ani workerów. Położenie i kąt wizualizacji nie stają się automatycznie adresem sieciowym lub zgodą na wykonanie. Odczytane relacje można wizualizować geometrycznie, zachowując ich miary, jednostki, metodę i pochodzenie.

Semantyczne osie 9D `T,S,R,E,I,F,A,P,D` pozostają opisem kontekstu. Nie są zamiennikiem rzeczywistego kontraktu transportu ani `CommunicationEnvelope` federacji. R9 nie ogłasza zgodności całej federacji wyłącznie na podstawie obecności dziewięciu pól. Wymaga adaptera z wiązaniem tożsamości, payloadu i wyniku.

## Trzy odrębne warstwy

| Warstwa | Odpowiedzialność | Materialny wynik |
|---|---|---|
| Opis artefaktu i relacji | Tożsamości, role, porty, topologia, pochodzenie i kontekst | Wersjonowany opis oraz przypięcia wejść |
| Plan komunikacji | Odbiorca, profil promptu, kontekst, trasa, granice czasu i gałęzie | Trwały plan oraz osobne identyfikatory prób |
| Adapter wykonawczy | Wywołanie API lokalnego modelu, kanoniczna rozmowa SaaS lub ograniczony kontrakt workera | Odczyt transportu, wynik i jego przypięcia |

Przyjęcie planu nie poświadcza wysłania. Przyjęcie wysyłki nie poświadcza odpowiedzi. Odpowiedź modelu nie poświadcza efektu w repozytorium. Te rozróżnienia obowiązują także wtedy, gdy cały przepływ rozpoczęto jednym przyciskiem.

## Rola poznawcza i wykonawca

Dron logiczny jest konfiguracją roli poznawczej: instrukcjami, wersją, celem i kontekstem artefaktu. Ten sam profil może zostać uruchomiony przez model lokalny lub SaaS. Identyfikator profilu wraz z rewizją jest niezmienny; inne instrukcje wymagają nowej rewizji i nowego digestu. Rola drona nie tworzy procesu, maszyny ani kontenera.

Wbudowane profile to `drone.architect`, `drone.verifier` i `lpcl.proposer`. Architekt przygotowuje ograniczoną zmianę wraz z testami i powrotem. Weryfikator szuka kontrprzykładu oraz brakującego dowodu. Projektant LPCL przygotowuje propozycję na podstawie rzeczywistego dialektu i kontekstu. Instrukcje profilu zachowują kwalifikację propozycji; zgodność dwóch modeli nie nadaje jej statusu dowodu wykonania.

Worker jest konkretnym adapterem deterministycznym z kontraktem i zarejestrowanymi capabilities. W R9 kontrakt obliczeń `lion.studio-worker-compute/v1` nie przyjmuje poleceń shell i ma `authority_effect=NONE` oraz `execution_effect=NONE`. Można nim włączyć usługę kontenerową wystawiającą właściwy endpoint. Nie jest to sterownik dowolnego Docker API ani automatyczne provisionowanie klastra. Wydanie zawiera opcjonalny rzeczywisty proces `tools/communication_worker.py` oraz Dockerfile. Capabilities `json.digest`, `json.inspect` i `graph.analyze` przetwarzają wyłącznie jawnie przekazany JSON. Worker ma własny dziennik transportu SQLite; baza ta nie przejmuje katalogu artefaktów Studio. Uruchomienie tego procesu i ewentualne budowanie kontenera są oddzielnymi czynnościami operatora.

## Jedno źródło trwałości

Plany, profile, identyfikatory żądań i lokalne odczyty korzystają z `workspace/studio.sqlite3`. Źródła aplikacji oraz dokumentacja pozostają w repozytorium. Kanoniczny transcript SaaS pochodzi z właściwego gatewaya; lokalny dziennik przechowuje wiązanie i stan obserwacji. Nie zastępuje zdalnego źródła prawdy nową fikcyjną odpowiedzią.

Conversation, mission, provider session, external thread, lane, message, invocation, attempt i generation mają oddzielne tożsamości. Zmiana epoki związania odcina stary wynik od nowej próby. Nazwa projektu lub podobieństwo treści nie wystarcza do odzyskania tego powiązania.

## Lokalnie, zewnętrznie i równolegle

Bezpośredni adapter lokalny wywołuje odczytany endpoint modelu. Adapter SaaS używa istniejącej kanonicznej rozmowy LION i transportu przeglądarkowego; nie podstawia produktu API w miejsce sesji ChatGPT. Przyjęty request SaaS może oczekiwać na jawną próbę transportu i następnie na odpowiedź. Stan kolejki pozostaje widoczny przez cały ten okres.

Równoległy plan tworzy odrębne gałęzie. Każda zachowuje providera, kontekst, wynik i błąd. Nie przepisuje wyniku pierwszej gałęzi odpowiedzią drugiej. Wspólny digest kontekstu, digest projekcji i digest wysłanych bajtów opisują różne poziomy. Zakończenie jednej gałęzi nie oznacza zakończenia całości.

Wynik częściowy musi pozostać częściowy. Uzgodnienie twierdzeń pochodzących z modeli jest kolejną operacją poznawczą, której kontekst zawiera obydwa źródła. Zgodność tekstu nie oznacza niezależności dowodów. Równoległe oczekiwanie na odpowiedzi nie dowodzi równoległego wykonania materialnych workloadów.

## LPCL w tym samym systemie

Prośba o LPCL korzysta z tej samej komunikacji i wersjonowanego profilu, z trasą SaaS wymaganą w R9. Dostarcza cel, przypięty kontekst parsera, capabilities oraz oczekiwane granice. Wynik jest tekstem propozycji. Musi przejść rzeczywisty parser i kompilator z istniejącego panelu LPCL, z zapisem source digest, IR i kontraktów faz.

`PHASE_INTENT`, kontrakt fazy, capability binding, Action IR, authority, admission, efekt i completion nie są jednym zdarzeniem. Wygenerowany LPCL nie rejestruje ani nie aktywuje misji. Uruchomienie należy do właściwego mechanizmu Mission Control po wskazaniu dokładnych bajtów i bindingu. R9 nie wprowadza drugiego źródła zgody przez pole promptu lub opis 9D.

## Sesja w warstwie aplikacyjnej

Sesja SaaS wymaga właściwego profilu przeglądarki oraz interakcji operatora z logowaniem. Most pozwala otworzyć ustalony projekt ChatGPT albo stałą stronę logowania we własnym istniejącym profilu. Nie odczytuje hasła i nie automatyzuje MFA. Samo otwarcie okna nie wysyła wiadomości.

`GET /v1/session/status` mostu zwraca obserwację interfejsu o kwalifikacji `UI_HEURISTIC`. Pola `session_attestation` i `canonical_binding` pozostają `NOT_ASSERTED`. Widoczny avatar, strona logowania i ważne kanoniczne związanie to różne informacje. Backend odwołuje się do mostu z `X-LION-Token`; frontend nie otrzymuje tokenu.

Nowa przypięta kopia mostu zachowuje automatyczny consumer w pauzie. Jedna jawna próba jest związana z konkretnym requestem, rozmową, lane, binding epoch i digestami. Nie wznawia całej wcześniejszej kolejki. Odpowiedź musi wrócić do tej samej kanonicznej rozmowy.

## Rejestr workerów

Konfiguracja hosta `workspace/communication-workers.json` używa schematu `lion.studio-worker-compute/v1`. Każdy wpis zawiera `worker_ref`, numeryczne prywatne lub loopback `origin`, `contract_ref` i capabilities. Opcjonalny `token_file` odnosi się do lokalnego pliku backendu. UI nie przyjmuje dowolnego adresu docelowego i nie wyświetla sekretu.

Adapter używa `POST /v1/artifact/compute` do jednej próby i `GET /v1/artifact/compute/{request_id}` do odczytu. Redirecty są odrzucane. Odpowiedź musi potwierdzić worker, request, payload digest, oba efekty `NONE` i, dla `COMPLETED`, digest wyniku. Zmiana konfiguracji po przygotowaniu planu unieważnia binding.

`CONFIGURED_NOT_LIVE_ATTESTED` jest rejestracją konfiguracji. Brak wpisu oznacza brak podłączonego adaptera. Nie tworzymy fikcyjnych workerów tylko po to, żeby panel wyglądał na aktywny.

## Recovery i obsługa błędów

Utrata odpowiedzi po POST może oznaczać wykonanie bez potwierdzenia. Idempotency key nie wystarcza do ogłoszenia exactly-once. Broker najpierw odczytuje istniejący stan. Niepewna próba pozostaje niepewna, dopóki właściwy transcript, ledger lub endpoint obserwacji nie pozwolą jej uzgodnić.

Brak konfiguracji, brak sesji, niewspierany kontrakt, wygaśnięcie bindingu, niezgodny digest, timeout i brak końcowego tekstu to różne błędy. Nie uruchamiają automatycznie innego providera z rozszerzonym zakresem. Panel pokazuje identyfikator planu, gałęzi i próby, aby operator mógł odtworzyć dokładny przepływ.

## Katalogi i punkty wejścia implementacji

| Plik lub katalog | Właściciel odpowiedzialności |
|---|---|
| `run_studio.py`, `src/lion_studio/server.py` | Start HTTP i dostęp do workspace; tło bootstrapu |
| `src/lion_studio/control_plane.py` | Jawne mapowanie HTTP na operacje brokera |
| `src/lion_studio/routing_broker.py` | Niezależny rejestr providerów, dispatch i routing receipts |
| `src/lion_studio/communication_hub.py` | Trwały plan, oddzielne gałęzie, admission i uzgadnianie wyników |
| `src/lion_studio/communication_profiles.py` | Niezmienne wersje instrukcji dronów i LPCL |
| `src/lion_studio/communication_workers.py` | Rejestr hosta i ograniczony klient kontraktu obliczeń |
| `src/lion_studio/runtime_bridge.py` | Wywołanie istniejącego modelu i kanonicznego gatewaya |
| `src/lion_studio/runtime_bootstrap.py`, `service_supervisor.py` | Profile właściciela, start usług i własne podtrzymania WSL |
| `src/lion_studio/web/control-deck.js` | Formularze, przegląd planu, obserwacja i oddzielne wyniki |
| `tools/browser_bridge/` | Przypięta kopia istniejącego mostu i otwarcie własnej sesji |
| `tools/communication_worker.py`, `docker/communication-worker/` | Opcjonalny proces deterministyczny i przepis kontenera |
| `run_core.py` | Wewnętrzne CLI JSON korzystające z tego samego brokera |

Schemat planu to `lion.studio-communication-plan/v1`, a odczytu żądania `lion.studio-communication-run/v1`. HTTP udostępnia `GET /api/communication/catalog`, `profiles`, `runs`, `run` oraz `POST /api/communication/profiles`, `plan`, `execute`, `transport`. Sufiksy GET/POST należą do wspólnego prefiksu `/api/communication/`; `run` wymaga `request_id`, a `execute` i `transport` dokładnego `plan_digest`. Odczyt sesji Studio to `GET /api/runtime/browser/session/status`; otwarcie ustalonego widoku to `POST /api/runtime/browser/session/open`.

Te same operacje mają provider refs `communication.catalog`, `communication.profiles`, `communication.profile.save`, `communication.plan`, `communication.execute`, `communication.transport`, `communication.status` i `communication.list`. Wewnętrzne CLI przyjmuje obiekt JSON na stdin, nie składnię shell. Przykład odczytu katalogu z katalogu projektu:

```powershell
'{"operation":"communication.catalog","arguments":{}}' | python .\run_core.py invoke
```

Planowanie i odczyty początkowe mogą utworzyć brakujące tabele oraz wbudowane profile w bazie Studio. Nie wysyłają promptu do modelu i nie wykonują workloadu. Pełny przykład podłączenia opcjonalnego workera: [instrukcja workera R9](../docker/communication-worker/README.md).

## Powiązanie z dokumentami wejściowymi

Dokumenty pakietu `lion-rag30-v1.5-r1` są wersjonowaną wiedzą projektową, a nie atestacją bieżącego runtime. R9 stosuje rozróżnienia z `08_COMMUNICATION_AND_CONVERSATIONS.md`, `09_SAAS_LOCAL_COOPERATION.md`, `10_LPCL_AND_MISSION_CONTROL.md`, `12_AUTHORITY_ACTION_RUNTIME.md` i `16_FAILURE_RECOVERY_AND_OBSERVABILITY.md`. Przypięcia rzeczywistej implementacji i wyniki weryfikacji opisuje raport wydania; wcześniejszy raport R8.2 zachowuje zakres swojej historycznej próby.

## Źródłowa dokumentacja i przykłady

Komplet 30 załączonych dokumentów znajduje się w `docs/knowledge/lion-rag30-v1.5-r1/`, z oryginalnymi nazwami i manifestem. Wydanie wiedzy 1.5 nie jest numerem runtime Studio 9.0. [Analiza kontraktów](R9_SOURCE_CONTRACTS_PL.md) oraz `reports/R9_SOURCE_READ_LEDGER.json` zachowują refy i zakresy rzeczywistych odczytów. Nie uruchomiono historycznych promptów wykonawczych z tego pakietu.

`examples/communication_request_r9.json` jest wejściem planowania dwóch niezależnych ról LOCAL i SaaS. `examples/communication_workers_r9.json` odpowiada domyślnemu lokalnemu workerowi z wydania; skopiowanie konfiguracji samo go nie uruchamia. Przykłady należy przekazać do `communication.plan`, a wykonanie wymaga odrębnego `communication.execute` z otrzymanym digestem.

## Dokładny zakres digestów

`context_digest` wiąże jawnie przekazany kontekst Studio. `prompt_digest` wiąże kanoniczną reprezentację tekstu przygotowanego dla danej roli. `sent_bytes_sha256` ma jawny zakres `COMPILED_MESSAGE_UTF8_ONLY_NOT_HTTP_BODY_OR_BROWSER_CONTEXT`: opisuje dokładny UTF-8 pola `compiled_message`, po końcowej normalizacji przed zapieczętowaniem planu. Surowy cel operatora pozostaje osobno w planie.

To pole nie poświadcza całego HTTP JSON, lokalnego system promptu ani kompletnej projekcji SaaS. Właściciel canonical conversation zachowuje własne context/shared/projection digests obejmujące przygotowaną przez niego treść i historię. R9 odczytuje je przed próbą transportu i zachowuje ich odrębność. Przypięcie konfiguracji runtime jest ponownie sprawdzane przy rzeczywistym pobraniu snapshotu po stronie backendu, więc zmiana originu nie przekierowuje zaplanowanego żądania do nowej usługi.
