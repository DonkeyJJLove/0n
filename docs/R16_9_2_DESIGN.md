# R16.9.2 — kontrakt obsługi wyniku modelu

Kontrakt implementacji; wyniki sprawdzeń i zakres potwierdzenia opisuje raport wydania. Zakres: odpowiedź lokalna oraz jej przejście przez istniejący broker, zarys zadania i UI. Pozostałe etapy sprawdzane jako konsumenci tego samego kontraktu. To dokument projektu, nie dowód działania na żywym SaaS.

## Potwierdzony błąd

W zainstalowanym R16.9.1 lokalny HTTP zwrócił odpowiedź po 7,673 s. `finish_reason=length` wywołało wyjątek przed skonstruowaniem wyniku i receipt. Routing utrwalił `result=null`; warstwa zarysu uznała utratę wyniku za nieznany rezultat wywołania. Odczyt misji nie mógł odzyskać nigdy niezapisanej treści. Nie był to timeout komunikacji SaaS. Szczegóły: `live_audit.json`.

## Własność i kolejność

1. RuntimeBridge wiąże konfigurację, mierzy pojemność promptu i dopuszcza dokładną próbę. Tożsamość próby i digest wejścia istnieją przed POST. Nowy zarys nadaje tożsamość przed wejściem do runtime, dzięki czemu po restarcie możliwy jest dokładny odczyt. Pozostali lokalni konsumenci otrzymują odrębne tożsamości poszczególnych wywołań; nie oznacza to deduplikacji kolejnych niezależnych zleceń.
2. Odpowiedź HTTP jest utrwalana przed walidacją użyteczności propozycji. Receipt zachowuje obserwowany model, request hash, finish reason, limity żądane i efektywne oraz usage dostarczone przez provider. Nie zastępuje dowodu poprawności propozycji.
3. RoutingBroker zachowuje swój istniejący dziennik routingu. Dziennik lokalnej próby zamyka tylko lukę między odpowiedzią HTTP a zapisem wyniku routingu; nie przejmuje schedulera ani historii misji.
4. Właściciel zarysu weryfikuje JSON, semantyczne pola, źródła, generację, digest promptu, runtime binding i czas. Dopiero zaakceptowany wynik staje się lokalną propozycją dla planowania SaaS.
5. UI przedstawia jeden stan z kontraktu backendu, powód i dostępną operację. Animacja nie jest dowodem trwającej inferencji.

## Klasy wyników

| Obserwacja | Znaczenie | Dopuszczony następny krok |
| --- | --- | --- |
| Nieudany preflight | Wywołania modelu nie dopuszczono | Usunięcie wskazanej przyczyny i nowe dopuszczenie |
| Pełna odpowiedź i poprawna propozycja | Zarys gotowy | Oddzielny start planu SaaS |
| Odpowiedź zakończona limitem / bez końcowego tekstu / błędny JSON | Znany wynik nieprzydatny do dalszego etapu | Co najwyżej druga, wcześniej dopuszczona próba z zapisaną przyczyną korekty |
| Timeout / utrata odpowiedzi / restart z próbą rozpoczętą | Brak dowodu zakończenia wywołania | Odczyt dokładnej próby; bez nowej inferencji |
| Trwale zapisany wynik znaleziony po restarcie | Wynik tej samej próby | Walidacja pod oryginalnym bindingiem i terminem |
| Stary wynik z utraconym tekstem, lecz potwierdzonym `length` | Historyczny błąd skończony, bez odzyskanej propozycji | Przygotowanie następcy z zachowaną historią i osobne uruchomienie |
| Wyczerpanie prób lub czasu | Zakończony etap bez poprawnego zarysu | Jasny stan blokady z przyczyną, bez kolejnej pętli |

## Ograniczenia korekty

Nowy program deklaruje osobne fazy LOCAL_OUTLINE i LOCAL_OUTLINE_REPAIR. Pierwsza może wykonać jedną inferencję do 2048 tokenów odpowiedzi; druga przenosi poprawny zarys bez inferencji albo wykonuje jedną korektę do 4096 tokenów. Suma żądanych limitów wynosi najwyżej 6144; obie próby mają wspólny deadline. Każda próba ma odrębne ID i LPCL/1.2. Cel użytkownika, piny źródeł, zakres i provider pozostają związane. Zwarty schemat odpowiedzi ogranicza rozmiar zarysu; zarys nie jest pełnym planem implementacji. Korekta nie powtarza wysyłki SaaS, nie uruchamia workerów i nie zmienia plików. Historyczne programy nie otrzymują dodatkowej inferencji przez samo zainstalowanie poprawki.

## Warunki odbioru

- Rzeczywisty ControlPlane → RoutingBroker → RuntimeBridge z kontrolowanym serwerem HTTP; nie tylko atrapiony wynik `invoke`.
- Pierwsza odpowiedź `length`, druga poprawna: dokładnie dwie odrębne inferencje, zarys gotowy, brak wysyłki SaaS i zapisu źródła.
- Dwie nieprzydatne odpowiedzi: skończona blokada, brak trzeciej próby.
- Nieznany transport: brak automatycznej drugiej próby.
- Restart po zapisie odpowiedzi, przed zapisem zarysu: odczyt bez ponownej inferencji.
- Duplikat próby, podmieniony digest, spóźniona odpowiedź i anulowanie: brak przyjęcia obcego wyniku i brak drugiego efektu.
- Consumer workera odrzuca niepełną odpowiedź z właściwym powodem; receipt nie jest błędnie przedstawiany jako brak receipt.
- Przejście istniejącej kontrolowanej misji przez plan, worker, ocenę, zapis i odczyt zachowuje granice ownerów.
- UI nie pokazuje pracy po zatrzymaniu, zachowuje szczegóły JSON, zaznaczenie i przewijanie.

## Granice dowodu

Test kontrolowanego providera nie potwierdza jakości konkretnego modelu ani nowej wymiany SaaS. Test instalatora na izolowanej kopii nie jest instalacją do projektu użytkownika. Rzeczywisty projekt pozostaje tylko do odczytu. Nie kasujemy misji ani nie kończymy cudzych żądań, aby uzyskać zielony wynik.

## Przejście ze starego zadania

Potwierdzony, historyczny błąd `length` z programu poprzedniej wersji może przygotować następcę korzystającego z nowego kontraktu wykonania. Przesłanką jest rzeczywista zmiana zdolności: trwały odczyt i jawna faza korekty. Poprzedni program, wynik i piny pozostają zachowane. Sama zmiana identyfikatora misji nie jest nową przesłanką. Następca wymaga osobnego uruchomienia.

## Przejścia pomiędzy pakietami i oceną

Kursor sekwencji i aktywna wysyłka muszą wskazywać to samo wejście. Po zapisaniu potwierdzenia starego pakietu restart odtwarza tylko następny, dokładnie określony krok; poprzedni ACK nie jest odpowiedzią nowego kroku. Zaplanowane, niewysłane żądanie ma osobny przypadek odzyskiwania, z dowodem braku rozpoczętej wysyłki. Nieznana lub rozpoczęta wysyłka nie jest powtarzana.

Znana odmowa budżetu przed wysłaniem recenzji pozostaje odmową możliwości przekazania wejścia. Zachowany kandydat i plan zapisu nie oznaczają, że kod został zapisany. Utrata potwierdzenia po rzeczywistym zapisie nadal wymaga odczytu SourceWorkspace; żadna odpowiedź modelu nie zastępuje tego odczytu.

## Pozostająca granica odzyskiwania

Restart procesu po trwałym zapisaniu propozycji workera, lecz przed ukończeniem fazy LOCAL_WORKER, nadal zatrzymuje tę misję. Bieżący interfejs nie przenosi samodzielnie takiej propozycji do kontroli i recenzji. Zachowuje wynik i wymaga nowej, osobno dopuszczonej misji, bez powtórzenia inferencji lub nieocenionego zapisu. Ten odtworzony przypadek jest opisany w raporcie wydania; kontrakt trwałego odczytu zarysu nie stanowi deklaracji odzyskiwania każdej fazy aplikacji.
