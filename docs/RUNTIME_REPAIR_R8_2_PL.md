# R8.2 — modele i trwałe rozmowy LION

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Poprawka zachowuje modeler i dotychczasowe funkcje Studio. Usuwa zależność przycisku modelu lokalnego od niedostępnego gatewaya, dodaje jawny start przypiętego runtime oraz obsługę kanonicznych rozmów z transkrypcją i zdarzeniami. Odpowiedź HTTP, wykonana inferencja i trwałe dostarczenie odpowiedzi pozostają oddzielnymi wynikami.

## Co rzeczywiście ustalono

W wcześniejszym panelu `Modele` domyślnie wybierany był gateway. Gdy gateway był niedostępny, przycisk pozostawał nieaktywny mimo działającego modelu lokalnego. Osobna próba na MOON potwierdziła inferencję natywnego modelu: końcowe `content` zawierało `Tak.`, a `finish_reason` miało wartość `stop`. To dowód tego wywołania lokalnego, a nie działającego kanału SaaS.

W początkowym stanie adresy 8766 i 8780 nie miały kompletnej konfiguracji uruchamiania. Późniejsza próba pod rzeczywistą tożsamością OPERATOR potwierdziła aktywne jednostki Mission Control/operatora w `LION-AUTH-LAB` oraz aktywną i włączoną jednostkę ingressu w `Ubuntu-24.04`. Zimny start trwał 40,74 s; z Windows uzyskano HTTP 200 na 8766 (`authority_effect=NONE`), HTTP 403 na 8767 i HTTP 401 na 8791. Dwie ostatnie odpowiedzi wskazują wymóg uwierzytelnienia i osiągalność transportu, a nie gotową sesję SaaS.

Oryginalny konsument przeglądarkowy SaaS był wyłączony, a jego istniejący kod nie udostępniał HTTP do wznowienia. R8.2 nie interpretuje takiej pauzy jako dostarczenia i nie nadpisuje źródeł oryginalnego brokera przeglądarkowego. Nowa kopia korzysta z istniejącego profilu operatora, z ochroną przed uruchomieniem równoległej instancji.

## Aktualizacja i start

Zatrzymaj uruchomienie Studio i osobnego brokera w PyCharm. Przy zatrzymanych procesach zachowaj kopię aktywnego workspace. Rozpakuj `LION_POLYHEDRAL_STUDIO_R8_2.zip` obok istniejącego projektu. W katalogu ze skryptem najpierw sprawdź plan, potem zastosuj wydanie:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R8_2.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R8_2.ps1" -Apply
```

Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`; dla innego celu użyj `-Target` w obu komendach. Konflikt lokalnego pliku wymaga porównania wersji. Nie kasuj workspace ani baz, aby usunąć błąd połączenia.

Uruchom ponownie `run_studio.py` w dotychczasowym projekcie i wykonaj Ctrl+F5. Domyślny port Studio pozostaje 18765. `http://127.0.0.1:18765/api/health` powinien zwrócić `ok: true` i wersję `8.2`; przy własnym `--port` sprawdź adres wypisany w konsoli. Jest to test HTTP Studio, jeszcze nie test gatewaya lub modelu.

Apply przygotowuje odrębną, przypiętą kopię mostu przeglądarkowego i konfiguruje `workspace/runtime-services.json` z `configs/runtime-services.moon-r8_2.json`. Sam Apply nie uruchamia usług. Inny istniejący profil pozostaje konfliktem do uzgodnienia; instalator nie wymusza jego nadpisania.

Profil wiąże zewnętrzne usługi z rzeczywistym właścicielem Windows i hostem MOON. Pierwszy start Studio wykonuje jedną próbę przez brokera: Mission Control w `LION-AUTH-LAB` → ingress w `Ubuntu-24.04` → gateway przez `tools/runtime_gateway.py` w trybie `--staging-model-chat-only` → przygotowany most przeglądarkowy. Istniejący model lokalny na 8772 jest sprawdzany jako zależność. Wrapper weryfikuje przypięte drzewo Git przed importem kodu; źródła wydania PR456 pozostają niezmienione. Nie wybiera automatycznie „najnowszego” wydania. Weryfikacja obejmuje śledzone pliki, bez atestacji wszystkich zależności venv i plików nieśledzonych.

Uruchamiana dystrybucja WSL jest podtrzymywana procesem należącym do właściciela profilu, który czeka na zamknięcie wejścia standardowego. Rozwiązuje to przedwczesne zakończenie krótkiego procesu budzącego hosta. Profil runtime dopuszcza do 90 sekund na start; zimny host może potrzebować więcej niż kilku sekund. `LEASE_ACQUIRED_READY` oznacza pozyskanie własnego podtrzymania dla już zdrowej usługi. Zamknięcie Studio zwalnia wyłącznie własne wejście procesu, bez polecenia zatrzymania jednostek lub dystrybucji. Ta zmiana nie modyfikuje konfiguracji sieci systemu operacyjnego.

Marker bootstrapu gatewaya to `GET http://127.0.0.1:8780/api/studio/transport`, ze schematem `lion.studio-canonical-transport/v1` i transportem `CHATGPT_SENTINELX_MCP`. Dla pojedynczych żądań Studio w trasie `SAAS` lub `DUAL` adapter dodaje jawne `studio_saas_transport="CHATGPT_SENTINELX_MCP"`. Nie rozgłasza globalnego stanu mediatora `READY`, który mógłby przestawić wcześniejszą kolejkę. Marker potwierdza obecność właściwego adaptera, a nie sesję ChatGPT lub odpowiedź modelu.

W `Usługi` wybierz `Sprawdź wszystkie usługi`. Wynik bootstrapu jest również w `/api/services/status`, w polu `runtime_bootstrap`: `STARTING`, `READY`, `INCOMPLETE`, `OWNER_MISMATCH`, `BLOCKED` albo `DISABLED`. Brak gotowości wymaga odczytu konkretnego błędu; kolejną jawną próbę wskazanej usługi udostępnia `Uruchom z zależnościami`. Wynik nadzoru potwierdza tylko wskazane kryteria usług; nie poświadcza wykonania misji.

`RUNTIME_OWNER_MISMATCH` oznacza uruchomienie pod inną tożsamością. Uruchom Studio jako użytkownik będący właścicielem profilu; SYSTEM nie zastępuje jego DPAPI i rejestracji WSL. Sam start procesu lub health gatewaya nie potwierdzają gotowości Mission Control, sesji SaaS ani wyniku modelu.

## Pierwszy odbiór w panelu

W `Modele` sprawdź `Kanał wywołania`. Dostępny model lokalny jest wybierany domyślnie, także gdy działa gateway. Wybierz `Odczytany model lokalny`, wpisz krótkie pytanie i użyj `Wyślij przez broker → model lokalny`. Panel zachowuje późniejszy jawny wybór operatora; nie przestawia go samoczynnie po odświeżeniu. `NO_FINAL_TEXT` oznacza brak końcowego tekstu — rozumowanie wewnętrzne nie jest podstawiane jako odpowiedź. Sprawdź wtedy `finish_reason` i budżet.

W `Rozmowy` wybierz `Utwórz rozmowę w LION`, następnie trasę `LOCAL`, `SAAS` albo `DUAL` i `Wyślij do kanonicznej rozmowy`. To rozmowa gatewaya z trwałym `conversation_id`; `Modele` pozostają osobnym narzędziem bezpośredniego wywołania. `Odśwież rozmowy i transkrypcję` pobiera zapis i zdarzenia. Opcja odczytu co trzy sekundy działa dla wybranej rozmowy, gdy panel jest widoczny.

| Stan | Znaczenie |
|---|---|
| `LOCAL_COMPLETE` | Zakończony lokalny tor tego żądania; sprawdź zapis odpowiedzi |
| `SAAS_QUEUED` | Zadanie zakolejkowane, odpowiedź SaaS jeszcze niepotwierdzona |
| `DUAL_WAITING` | Oczekiwanie na wynik lub połączenie obu kanałów |
| `PARTIAL_OR_FAILED` | Wynik częściowy lub błąd; odczytaj zdarzenia |
| `SUBMISSION_IN_PROGRESS` | Zgłoszenie jest w toku; nie twórz nowego żądania dla tej samej próby |
| `SUBMISSION_UNCONFIRMED` | Wynik wysłania niepewny; zachowaj dokładne `client_request_id` i uzgodnij zapis kanoniczny |

Jedno zdarzenie `DELIVERED` nie zamyka automatycznie `DUAL`: musi być wiadomo, której gałęzi dotyczy i czy istnieje wynik `JOIN`. Identyfikatory zgłoszeń i korelacje są zachowywane w SQLite; kanoniczna transkrypcja pochodzi z gatewaya. Panel prowadzi lokalny kursor według gatewaya, rozmowy i epoki związania. Po zmianie epoki zaczyna od zera; strona zdarzeń z inną epoką nie przesuwa kursora. Panel nie wysyła automatycznego ACK upstream pozbawionego warunku epoki. Samo przyjęcie zgłoszenia nie staje się odpowiedzią w transkrypcji. Opcjonalne ręczne przekazanie do SaaS pozostaje dostępne w zwijanej sekcji i ma osobne pochodzenie.

## Jedna jawna próba transportu SaaS

Nowa kopia mostu pozostaje wstrzymana dla automatycznego opróżniania kolejki. W `Rozmowy` użyj `Sprawdź most SaaS i żądania tej rozmowy`. Dopiero stan `SCOPED_DISPATCH_READY` dopuszcza przycisk `Wykonaj jedną próbę transportu SaaS dla tego żądania` przy konkretnym kandydacie. Związanie obejmuje rozmowę, żądanie, korelację, kanał, epokę i przypięcia treści. Nie istnieje ogólne wznowienie całej kolejki.

Pauza, brak zgodnego kandydata, niepewny wcześniejszy dispatch albo niezgodne przypięcia wymagają odczytu diagnostyki; nie są powodem do wysłania tego samego zadania nową drogą. Uruchomienie kopii, status jej HTTP lub przyjęcie jednej próby transportu nie dowodzą odpowiedzi SaaS. Wynik trzeba zobaczyć w kanonicznych zdarzeniach i transkrypcji właściwej rozmowy.

## Granica potwierdzenia

Na MOON odczytowo zweryfikowano całe przypięte drzewo PR456: 1927 śledzonych plików, 56 737 633 bajty. Sprawdzenie składni PowerShell 5.1 i osobna próba odmowy uruchomienia pod tożsamością SYSTEM przeszły poprawnie. Próby te nie uruchomiły sesji SaaS i nie stanowią dowodu jej odpowiedzi.

Końcowa próba natywna pod rzeczywistą tożsamością OPERATOR przeszła w 52,038 s, w izolowanym tymczasowym workspace: konfiguracja `CONFIGURED`, Mission Control i ingress `STARTED_READY`, istniejący model `ALREADY_READY`, nowy gateway przez wrapper `STARTED_READY`. Ingress zwrócił rzeczywisty uwierzytelniony JSON health, a gateway dokładny marker `CHATGPT_SENTINELX_MCP` z przypiętym HEAD `3aaaf2e…`. Po próbie zakończono własny gateway i oba własne podtrzymania WSL. Nie zmieniono plików właściwego projektu, nie uruchamiano przeglądarki i nie wysłano żądania SaaS. Regresja obejmuje 721 zakończonych poprawnie testów oraz osobne 29 testów podtrzymania runtime.

Potwierdzona natywna odpowiedź `Tak.` i działający bootstrap usług nie dowodzą działania całego transportu SaaS. Rzeczywistej odpowiedzi SaaS nadal nie zaobserwowano. Health gatewaya nie dowodzi inferencji, a zakolejkowanie nie dowodzi trwałego dostarczenia. Odbiór SaaS wymaga rzeczywistej sesji operatora, odpowiedzi modelu i jej zgodnego zapisu w kanonicznej rozmowie. Brak takiego wyniku należy zachować jako oczekiwanie, pauzę albo błąd, bez deklarowania sukcesu.
