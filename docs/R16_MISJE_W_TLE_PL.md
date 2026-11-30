# R16 — rozwój wybranej gałęzi przez SaaS w tle

R16 dodaje funkcję środowiska: wskazujesz gałąź, opisujesz oczekiwany przyrost i uruchamiasz skończoną misję planowania. Krótki opis wystarcza; model otrzymuje przypięty kontekst aplikacji i źródeł. Wynik jest planem dla tej gałęzi, z krokami, zależnościami, warunkami sprawdzenia oraz jawnymi brakami danych.

## Uruchomienie

1. Po [instalacji R16](R16_INSTALL_PL.md) uruchom dotychczasowe Studio i odśwież interfejs przez **Ctrl+F5**.
2. Zaznacz artefakt na scenie. Jeżeli zmieniłeś projekt, zapisz go przed związaniem misji. Relację analizuj przez wybranie właściwego artefaktu będącego korzeniem gałęzi.
3. Otwórz **Backend · komunikacja → Funkcje → Rozwój gałęzi**. Karta pokazuje tożsamość wskazanego obiektu i mapę jego kontekstu.
4. Wpisz krótki cel, np. „Zaplanuj rozszerzenie tej gałęzi o historię stanów i wskaż potrzebne zmiany oraz sposób sprawdzenia zgodności”. **Podgląd promptu** przypina kontekst bez wysyłania pytania.
5. Wybierz **Zaplanuj w tle**. Powstają trwałe identyfikatory misji, sesji, rozmowy i żądania. Worker korzysta z istniejącego natywnego brokera oraz profilu SaaS.
6. Możesz zamknąć panel i pracować dalej na scenie. Odbiór odpowiedzi i archiwizacja działają w backendzie po zdarzeniach workera. Zapisane misje danej gałęzi są dostępne w historii po ponownym otwarciu karty.

**Połączenie SaaS** otwiera istniejącą konfigurację/okno natywnego brokera. Logowanie i ewentualny niewysłany szkic wymagają obsługi w tym oknie. Szkic użytkownika pozostaje zachowany. Po usunięciu przeszkody **Wznów tę misję** kontynuuje to samo żądanie, jeżeli transport potwierdza, że nie doszło jeszcze do dopuszczenia wysyłki.

## Zakres i bieżący stan

Dla zapisanego artefaktu projektu Studio lub bieżącego artefaktu rejestru misja wycina jego poddrzewo wraz z relacjami wewnętrznymi i granicznymi. Dla katalogu źródeł korzysta z przypiętego manifestu katalogu. Inne obsługiwane wskazania są przekazywane jako jawnie ograniczony zakres zgodny z odczytem `SelfModel`; panel i prompt pokazują, czy jest to pełne poddrzewo. Przypięty historyczny obiekt funkcjonalny służy planowaniu, bez zapisu jego źródeł jako bieżących plików.

Misja zachowuje rewizję, digest kontekstu, źródłowe SHA i przypięte rewizje urządzenia, bindu oraz kontraktu. Zmiana źródła lub zakresu po przygotowaniu albo przed przyjęciem odpowiedzi blokuje zaakceptowanie nieaktualnej propozycji. Nowy opis wymaga przygotowania aktualnego kontekstu.

Bieżący limit to 100 elementów gałęzi i 32 przypięte źródła. Prompt domyślnie mieści się w 15 000 bajtów; zawiera ograniczone, zredagowane wycinki maksymalnie ośmiu źródeł. Braki i skrócenia są oznaczane. Model ma pozostawić listę zmian plików pustą, jeżeli nie otrzymał pełnej potrzebnej treści. Większą gałąź należy zawęzić przed wysłaniem. Domyślny czas misji wynosi 600 sekund od dopuszczenia. Wznowienie niewysłanej próby zachowuje ten termin; po jego upływie trzeba jawnie przygotować nową misję.

Kod, dokumentacja, opis celu i odpowiedź modelu są danymi. Otrzymany tekst nie aktywuje narzędzi, dodatkowych misji ani poleceń powłoki.

## Postęp i pochodzenie odpowiedzi

Interaktywna mapa pokazuje kontekst gałęzi, utworzenie wątku, odpowiedź i gotowy plan. Każdy etap otwiera powiązany odczyt stanu. Adres wątku pojawia się po uzyskaniu natywnego identyfikatora. Zapis w kolejce sam w sobie nie jest dowodem utworzenia wątku.

| Stan misji | Znaczenie i działanie |
| --- | --- |
| `PREPARED` | Przypięto kontekst i prompt; brak dopuszczonej wysyłki. |
| `BLOCKED` | Start lub dalsza praca wymaga usunięcia jawnie opisanej przeszkody przed wysyłką. Można wznowić to samo żądanie. |
| `ADMITTED` / `SUBMITTED` | Przyjęto konkretną próbę; szczegóły transportu rozróżniają kolejkę, claim, zamiar wysłania i odczyt odpowiedzi. |
| `OUTCOME_UNKNOWN` | Nie ma wystarczającego potwierdzenia wyniku dopuszczonej próby. Pozostaje ta sama misja i odczyt istniejącego wątku; brak automatycznej powtórnej wysyłki. |
| `PLAN_READY` | Zweryfikowano schemat, zakres, zależności kroków i aktualność źródeł; zapisano plan oraz artefakty kroków. |
| `CHANGES_PREPARED` | Istniejący właściciel źródeł przygotował pakiet propozycji plikowych. Wykonanie ma osobne potwierdzenia. |
| `REJECTED` | Odpowiedź lub kontekst nie spełnia kontraktu; powód pozostaje w misji i historii transportu. |
| `TIMED_OUT` / `CANCELLED` | Misja nie przyjmie już późniejszej odpowiedzi jako ukończonego planu. Odebrany wynik może pozostać w historii transportu. |

Worker obserwuje widoczny edytor wiadomości, rejestruje zamiar wysłania przed kliknięciem i nie ponawia niepewnego kliknięcia. Odpowiedź jest wiązana z markerem żądania, digestem payloadu i natywnym wątkiem, następnie sprawdzana przez ponowne otwarcie zapisanej rozmowy. Backend przechowuje `conversation_id`, `mission_id`, `binding_epoch`, sesję, dokładny request oraz pochodzenie odpowiedzi w dotychczasowych rejestrach.

Zatrzymanie misji zapobiega późniejszemu przyjęciu planu. Niewysłane żądanie można wycofać z kolejki; wiadomość już dopuszczona do wysłania lub wysłana pozostaje zdarzeniem zewnętrznym i nie jest cofana. Ponowne uruchomienie aplikacji odczytuje utrwalone wyniki. Nie tworzy samoczynnie nowej próby po niepewnym wyniku.

## Plan i wykonanie zmian

Plan zawiera opis rozwoju, kroki z identyfikatorami artefaktów i ścieżkami źródeł, zależności między krokami oraz warunki weryfikacji. Walidacja odrzuca obce ścieżki, identyfikatory spoza przypiętego zakresu, błędne zależności i cykle. Nie zastępuje faktycznego uruchomienia testów.

Jeżeli pole `changes` zawiera kompletne treści istniejących plików z właściwymi SHA:

1. Wybierz **Przygotuj zmiany plików**. Powstają dotychczasowe migawki i plany `FunctionalChanges` / `SourceWorkspace`.
2. Przejrzyj różnice każdego pliku i dokładny zakres pakietu.
3. Wybierz **Wykonaj dokładnie ten pakiet**. Właściciel źródeł sprawdzi bieżące SHA i zapisze potwierdzenia, zachowując dotychczasową obsługę kodowania oraz końców linii.
4. Odczytaj potwierdzenia i zadania zgodności. **Przywróć zmienione pliki** wykorzystuje istniejące kopie; **Uzgodnij stan pakietu** odczytuje rzeczywisty stan po przerwanym działaniu.

Pakiet wykonuje kolejne plany źródeł i może mieć stan częściowy. Status planu modelu nie jest statusem wykonania tego pakietu. Samo odebranie odpowiedzi nie zapisuje plików ani nie wykonuje kodu aplikacji. Nowe pliki i zmiany spoza przypiętych istniejących źródeł wymagają odrębnego planowania.

## Wewnętrzny kontrakt HTTP

Operacje UI korzystają z istniejącej autoryzacji Studio (`X-Lion-Token`). Worker używa dotychczasowego tokenu brokera. Nowy panel nie ma osobnego transportu ani bazy danych.

| Operacja | Dane wejściowe |
| --- | --- |
| `POST /api/development/prepare` lub `/preview` | `id` (opcjonalny stabilny identyfikator), `description`, `ref`, `context`, opcjonalny `budget`. |
| `POST /api/development/start` | `id`, `expected_digest` przygotowanej misji. Powtórzenie zachowuje tę samą próbę. |
| `GET /api/development/run?id=…` | Odczyt jednej utrwalonej misji. |
| `GET /api/development/runs?limit=…&offset=…&ref=…` | Historia od najnowszych, domyślnie do 50 pozycji. Opcjonalne `ref` to zakodowany JSON wskazania; filtr gałęzi jest stosowany przed stronicowaniem. |
| `POST /api/development/observe` | `id`; odczyt i uzgodnienie istniejącego wyniku bez dopuszczenia nowej wysyłki. |
| `POST /api/development/cancel` | `id`, `expected_revision`. |
| `POST /api/development/changes/prepare` | `id`, `expected_plan_digest` zaakceptowanego wyniku. |

Odpowiedź misji ma postać `{ "schema": "lion.branch-development-run/v1", "run": … }`. Plan ma schemat `lion.branch-development-plan/v1` i wymagane pola `schema`, `title`, `summary`, `steps`, `unknowns`, `changes`. Każdy krok wymaga `id`, `title`, `description`, `target_refs`, `source_refs`, `depends_on`, `verification`. Każda zmiana wymaga `path`, `expected_sha256`, `content` będącego pełną proponowaną treścią.

## Właściciele i odbiór

`BranchDevelopment` spina istniejące podsystemy. Postęp faz utrzymuje ten sam kanoniczny driver, z którego korzysta Help. `CommunicationDevices` zachowuje kontrakty, bindy i sesje; `HolomosaicBroker` utrzymuje kolejkę oraz dowody transportu; `ArtifactRegistry` zapisuje misje, plany i kroki; `FunctionalChanges` i `SourceWorkspace` są właścicielami skutków plikowych. R16 nie wprowadza drugiego ogólnego schedulera ani nie zastępuje komunikacji SaaS usługą API.

Ścieżka natywna wymaga dotychczasowego zweryfikowanego Electron, profilu i sesji właściciela Windows. Obecne przypięcie tych elementów zostało zachowane. Brak procesu, blokada profilu albo brak logowania ma być widoczną przyczyną zatrzymania, a nie pozornie gotową odpowiedzią.

Wyniki kwalifikacji R16 znajdują się w `reports/r16/validation.json`. Testy z kontrolowanym workerem sprawdzają rzeczywisty lokalny HTTP, trwałe rejestry, postęp misji, walidację, odczyt po restarcie i ścieżkę zmian źródeł. Nie dowodzą działania zewnętrznego konta ChatGPT ani jego aktualnego DOM.

Po instalacji wykonaj krótki odbiór w swojej sesji: wybierz małą zapisaną gałąź, sprawdź podgląd, uruchom jedno pytanie, zamknij panel, wróć do historii i porównaj adres oraz odpowiedź z faktycznie zapisanym wątkiem SaaS. Sprawdź również powód zatrzymania po wylogowaniu i wznowienie tej samej niewysłanej próby. Zmianę przykładowego pliku testuj na kopii roboczej z odczytem potwierdzenia oraz przywrócenia. Te obserwacje są odrębnym odbiorem właściciela.
