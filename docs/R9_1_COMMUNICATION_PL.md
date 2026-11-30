# R9.1 — odbiorca, adapter i dowód odpowiedzi

Problemem ujawnionym podczas obsługi R9 było utożsamienie gatewaya z SaaS. Gateway jest punktem wejścia do funkcji. Odbiorca jest rolą i miejscem przetwarzania wybranym przez operatora. Historyczny `/api/chat` nie posiada semantyki wyboru SAAS: wykonuje model określony konfiguracją tego adaptera. Wspólny adres HTTP nie wystarcza do rozróżnienia ścieżek poznawczych.

R9.1 wykorzystuje istniejący niezależny broker komunikacji. Zakładka Modele może przygotować i wykonać pojedynczą gałąź SAAS tym samym mechanizmem co Komunikacja. Plan zachowuje dokładny prompt, odbiorcę, transport i powiązania; wynik niesie tożsamość właściwej próby. UI nie zastępuje modelu lokalnego innym dostawcą na podstawie samej dostępności usługi.

## Odpowiedzialności

| Warstwa | Odpowiedzialność |
|---|---|
| Modele | Jawny wybór odbiorcy, podgląd planu, wykonanie i odczyt istniejącej próby |
| Niezależny broker komunikacji | Związanie planu, żądania i gałęzi; wybór zamkniętego adaptera; trwałe wyniki |
| Gateway `/api/chat` | Dotychczasowy skonfigurowany backend modelu; brak wyboru SaaS przez nazwę gateway |
| Kanoniczny właściciel rozmów | Tożsamość rozmowy, wiadomości, zdarzenia i rozliczenie gałęzi SAAS |
| Most przeglądarkowy | Jedna dopuszczona próba dokładnego żądania, własna sesja operatora, brak globalnego wznowienia kolejki |
| Rejestr wyników | Pochodzenie, identyfikatory i stany; rozdzielenie przyjęcia, transportu i końcowej odpowiedzi |

Metadane routingu opisują wybraną oraz wykonaną ścieżkę. Nie są atestacją nazwy modelu SaaS. Narracyjna deklaracja modelu nie podnosi poziomu dowodowego metadanych. Brak odpowiedzi ma jawny stan; diagnostyka ani wewnętrzne rozumowanie nie stają się zastępczą odpowiedzią końcową.

### Kontrakty odczytu i kontekstu

Wywołanie LOCAL lub gatewaya zwraca `runtime_model_receipt` o schemacie `lion.studio-runtime-model-receipt/v1`. Zawiera endpoint rzeczywistego POST, SHA-256 dokładnego JSON żądania, model żądany i osobno nazwę zgłoszoną przez upstream. Brak nazwy w metadanych pozostaje `NOT_OBSERVED`; model z konfiguracji ani samoopis odpowiedzi nie zastępują tego pola. `saas_delivery_observed=false` na tych kanałach oznacza brak dowodu dostarczenia przez kanoniczną ścieżkę SaaS.

Historia LOCAL oraz gatewaya jest rozdzielona według adaptera, adresu, skrótu konfiguracji i — dla LOCAL — jawnego ID modelu. Przed wysłaniem UI odczytuje status z `configuration.binding_digest` i przekazuje go do brokera jako `_expected_runtime_binding_digest`. Broker odmawia wywołania, jeśli konfiguracja zmieniła się przed dopuszczeniem albo między rozpoznaniem modelu a POST. Chroni to kontekst wcześniejszego odbiorcy przed przeniesieniem do nowego endpointu.

SaaS korzysta z istniejących tabel `communication_requests` i `communication_legs` w tej samej bazie Studio. Przeglądarka zapamiętuje identyfikator żądania, nie tworzy drugiego archiwum rozmowy. Odczyt zwraca `request_summary` z oryginalną wiadomością i językiem z niezmiennego planu. Zapisany wynik i edytowany szkic są widoczne jako różne obiekty. Po odświeżeniu wybór SaaS i odczyt jego istniejącego żądania nie ponawiają wykonania.

| Implementacja | Miejsce kontraktu |
|---|---|
| `web/control-deck.js` | Wybór odbiorcy, podgląd planu, konteksty i obserwacja żądania |
| `control_plane.py` i `routing_broker.py` | Wspólne endpointy Studio i niezależny właściciel wywołań |
| `communication_hub.py` | Trwały plan, dopuszczenie, jedna gałąź SAAS i uzgodnienie zdarzeń |
| `runtime_bridge.py` | Ograniczone adaptery HTTP, przypięcie konfiguracji i receipt |
| `tools/configure_browser_bridge.py` | Właścicielski plan i utworzenie brakującego połączenia z mostem |

## Trwałość i ponowienia

Przygotowanie planu zapisuje zamiar bez inferencji. Wykonanie dotyczy dokładnego planu. Późniejszy odczyt nie wysyła wiadomości. Zmiana formularza wymaga nowego planu. Po przyjętej lub niepewnej próbie potrzebne jest uzgodnienie istniejących identyfikatorów; ślepe ponowienie kanonicznego POST mogłoby wywołać drugą inferencję.

Kontynuacja transportu jest dozwolona wyłącznie wtedy, gdy broker potwierdza brak dopuszczonej próby i udostępnia takie działanie dla konkretnego żądania. Obejmuje ono ten sam prompt i jego istniejące powiązania, a nie nową rozmowę wybieraną z aktywnej karty przeglądarki. Automatyczny consumer całej kolejki pozostaje wyłączony.

## Zmiana projektu

Wydanie ma wersję pakietu `0.9.1`. Zachowuje kod i przypięcia launchera gatewaya, buildera przeglądarki oraz `configs/runtime-services.moon-r9.json`. Instalator `APPLY_R9_1.ps1` wykonuje ten sam właścicielski plan konfiguracji co R9. Zachowuje dokładne poprzednie bajty kodu i odmawia nieznanych lokalnych zmian. Plan pakietu rozpoznaje SHA-256 opublikowanego R9: `3d915500c7f791f1fde7480e425a4441c6588f87cc695f78629ea74599122430` oraz odziedziczone wcześniejsze hashe.

Nie jest potrzebna nowa wersja profilu runtime wyłącznie z powodu nazwy R9.1. Zmiana treści przypiętego pliku wymagałaby osobnej weryfikacji i uzgodnienia pinów; ten przyrost nie zmienia takich plików. Kod aplikacji i profile hosta pozostają różnymi zakresami przywracania.

Drugim rozpoznanym problemem R9 był brak `workspace/browser_bridge.json`. Backend wymaga tego pliku do ograniczonego połączenia z mostem, choć przygotowana przeglądarka i jej profil runtime mogły już istnieć. Nowe, odrębne `tools/configure_browser_bridge.py` wykonuje plan przed zapisami kodu oraz tworzy brakujący plik po poprawnym przygotowaniu przypiętej kopii. Nie zmienia buildera, launchera ani źródłowych pinów R9. Własny plik nie jest nadpisywany. Stan przygotowania połączenia nie podnosi poziomu dowodu sesji lub odpowiedzi SaaS.

## Odbiór

Testy symulowane adapterów dowodzą kontraktów planowania, kierowania, stanów i UI w swoim zakresie. Odbiór SaaS wymaga rzeczywistej odpowiedzi przypisanej do dokładnych identyfikatorów, zachowanego pochodzenia i sprawdzenia powiązań. Do tego czasu właściwy opis brzmi **odpowiedź SaaS niepotwierdzona**. Instrukcja operatora: [R9.1](R9_1_OPERATOR_PL.md).
