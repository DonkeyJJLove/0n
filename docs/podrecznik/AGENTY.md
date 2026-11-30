# Praca z agentami w Studio

**Manual → Rozwój → Generacja** prowadzi jedną misję od celu operatora do wyniku. **Autonomy → Broker 0!n** służy do rozmów przez skonfigurowane funkcje. Wybierz Generację, gdy chcesz śledzić plan, zadania, wykonawców i dowody dla konkretnego artefaktu. Wybierz Broker, gdy chcesz zadać pytanie określonemu odbiorcy albo sprawdzić pojedynczą funkcję.

## Przygotuj misję kontrolną

1. Wybierz na scenie lub w drzewie właściwy artefakt, otwórz **Manual → Rozwój → Generacja** i sprawdź nazwę, identyfikator oraz rewizję obiektu. Przy historycznej migawce najpierw wróć do bieżącego obiektu.
2. Wpisz **Oczekiwany rezultat**, na przykład „Sprawdź, które etapy przetwarzania mają wejście, wykonawcę i potwierdzenie wyniku. W raporcie wskaż źródło każdego ustalenia i wypisz braki”. Jeśli celem jest kontrola integralności, wybierz **Rodzaj rezultatu → Raport analityczny**. Sprawdź ten wybór także wtedy, gdy Studio proponuje tryb automatycznie. Raport utrwala wyniki w aplikacji i pozostawia pliki źródłowe bez zmian. Rola odnotowana po uruchomieniu może mieć bardziej szczegółową nazwę, np. analityka roli i relacji artefaktu lub krytyka wyniku i celu.
3. Sprawdź **Logika procesu → Tiger**. Logika określa sposób prowadzenia programu. W **Zakres i budżet → Pierwszy koordynator** wybierz **Koordynator SaaS** lub **Koordynator LOCAL**, zależnie od dostępnego połączenia. **Recenzent** jest osobnym ustawieniem. Ustal budżet działań, wywołań i czasu. Przy zadaniu modyfikującym kod sprawdź również opcję zapisu źródeł.
4. Kliknij **Przygotuj program**. Studio zapisuje program i przypina wybór artefaktu. W **Stosie zadań** możesz obejrzeć stan przygotowania przed wysłaniem pracy do modelu. Kiedy cel, tryb i kontekst się zgadzają, kliknij **Uruchom w tle**.
5. W czasie pracy wracaj do **Bieżący stan**. Wybierz etap na osi czasu lub **Odtwórz**, aby obejrzeć zachowaną rewizję stosu i sceny. Odtwarzanie nie wstrzymuje wykonania. Przyciski sterowania nadal odnoszą się do bieżącego przebiegu. Zakładka **Manual → Rozwój → Historia** pozwala wybrać wcześniejszą misję i jej etap.

![Generacja przed uruchomieniem demonstracyjnej misji analitycznej](obrazy/generacja-formularz.png)

Powyższy widok pochodzi z osobnego projektu demonstracyjnego. Cel i tryb wprowadzono do rzeczywistego formularza. Model nie otrzymał tego zadania.

## Jak sprawdzić, kto faktycznie pracował

| Co widzisz | Gdzie szukać potwierdzenia |
| --- | --- |
| **Misja i etap** | Sprawdź identyfikator misji, krok i rewizję. **Stos zadań** pokazuje obowiązki, ich zależności i dowody. Przy podglądzie historycznym etykieta „Wtedy” odnosi się do wybranej rewizji. |
| **Rola lub dron logiczny** | Nazwa określa odpowiedzialność, np. koordynator, konstruktor lub recenzent. W **Wywołania modeli** rozwiń wiersz roli. Dla aktualnej pracy przyciski **Pokaż rolę na grafie** lub **Pokaż wykonawcę na grafie** wskazują jej miejsce na scenie. Odczytaj dostawcę `SAAS` lub `LOCAL`, identyfikator wywołania i wynik tej próby. Wybór pierwszego koordynatora nie przesądza o wykonawcy kolejnych etapów. |
| **Zlecenie i odpowiedź** | Zdarzenie przyjęcia lub zakolejkowania oznacza, że zarejestrowano pracę. Dopiero odbiór odpowiedzi dostarcza treści do oceny. Dziennik rozróżnia odpowiedź, walidację propozycji i wykonanie działania. |
| **Worker i skutek pracy** | Sprawdź zadanie workera, stan, ścieżkę lub identyfikator artefaktu, a następnie wynik po stronie właściciela operacji. Raport sprawdź w zapisanym artefakcie. Przy zmianie plików sprawdź świadectwo i odczyt pliku. Wniosek i dopuszczenie zobaczysz w **Autonomy → META-SBOM**. |
| **Obsada materialna** | W **Autonomy → Flota → Misja w runtime** wybierz właściwą misję. Liczniki **Drony logiczne** i **Workery** pochodzą z osobnych list w migawce. Filtr **Rodzaj obiektu** i szczegóły rekordu pozwalają rozpoznać, co zostało zgłoszone przez runtime. Liczby aktywnych procesów lub kontenerów wymagają oddzielnej obserwacji u wykonawcy. |

![Stos zadań przygotowanego programu w projekcie demonstracyjnym](obrazy/generacja-stos.png)

Na przykład kilku konstruktorów może mieć oddzielne identyfikatory dronów, zależności i zadania, a model dla wszystkich może obsługiwać jeden lokalny serwer. Taki układ występuje w programie floty z konstruktorami LOCAL. **Nowy dron logiczny** i **Nowy worker** w zakładce **Flota** dodają do sceny projekt wykonawcy. Uruchomione instancje sprawdzaj w obserwacji właściwej misji. [Definicja floty](../../src/lion_studio/development_fleet.py) · [Widok runtime](../../src/lion_studio/web/control-deck.js)

### Kiedy Tiger używa modelu LOCAL

W misji zmiany kodu z koordynatorem SaaS i polityką `COORDINATOR_WORK_V1` koordynator wskazuje wykonawcę w polu `provider` konkretnego zlecenia `source.worker`. Może wybrać `SAAS` lub `LOCAL`. Ustawienie `default_worker_provider=LOCAL` służy do automatycznego przydzielania zatwierdzonych prac w trybie `DECLARED_SOURCE_WORK_V1`. Recenzja planu i recenzja wyniku mają odrębne wywołania. Przy ustawieniu recenzenta `AUTO` sprawdź dostawcę każdego z nich.

W **Wywołania modeli** odszukaj wiersz z dostawcą `LOCAL`, rolą i identyfikatorem wywołania. Przy dokładnej weryfikacji odczytaj odpowiadający mu rekord `runtime_local_model_invocations` w bazie Studio. Porównaj identyfikator, skrót kontekstu i skrót powiązania z lokalnym serwerem. Wykonaną inferencję potwierdza świadectwo `runtime_model_receipt.model_inference_observed`, a odebraną odpowiedź także jej stan i skrót bajtów. Osobne zapytanie do Ollamy lub odczyt listy modeli z `/v1/models` nie dopisuje wykonania do misji. [Kierowanie zleceń](../../src/lion_studio/problem_solving.py) · [Dziennik lokalnych wywołań](../../src/lion_studio/local_model_invocations.py)

## Jak połączyć drona, model i workera w Brokerze

1. W **Manual → Urządzenia** sprawdź urządzenie wskazane przez bind. Urządzenie ma sterownik, np. natywny broker SaaS, istniejący model LOCAL lub **Zarejestrowany worker**. Dla workera wybór obejmuje `worker_ref` i obsługiwaną `capability`. Status `CONFIGURED_NOT_LIVE_ATTESTED` oznacza odczytaną konfigurację. Zewnętrzny adapter obliczeniowy wymaga działającej usługi zgodnej z `lion.studio-worker-compute/v1` oraz prywatnego wpisu w `workspace/communication-workers.json`.
2. W **Manual → Bindy** otwórz właściwy bind. W **Uczestnicy / drony logiczne** wybierz **Dodaj drona**. Określ unikalne `drone:…`, nazwę i **Rolę w misji**. Gdy uczestnik ma przekazywać wynik dalej, wskaż **Funkcja workera (opcjonalnie)**. Bind łączy również urządzenie, kontrakt, prompt i kontekst. Dla nowego rekordu kliknij **Utwórz**, dla istniejącego **Zapisz nową rewizję**. Sprawdź, czy funkcja wskazuje nową rewizję bindu.
3. W **Autonomy → Broker 0!n** wybierz **Funkcja w Autonomy** i wątek oparty na tej konfiguracji. W **Adresat w przestrzeni misji** wskaż uczestnika. **Podgląd** pokazuje powiązany plan. **Wyślij** zleca wiadomość, a **Odczytaj stan** sprawdza to samo wywołanie. Jeśli dla uczestnika zapisano funkcję workera i jest już wynik, **Przekaż do workera drona** pozwala przygotować kolejny krok. Sprawdź mapowanie wejścia i osobno uruchom ten krok.
4. Przy zewnętrznym workerze `ACCEPTED` i `RUNNING` pokazują postęp. Przy `COMPLETED` adapter wymaga zgodności identyfikatora żądania i skrótów zadania, kontekstu oraz wyjścia. Potwierdzenie dotyczy konkretnego obliczenia. [Edytor bindów i Broker](../../src/lion_studio/web/communication-devices.js) · [Kontrakt zewnętrznego workera](../../src/lion_studio/communication_workers.py)

W kanonicznym kanale SaaS broker wiąże żądanie z rozmową, wiadomością, generacją powiązania i kanałem. Kolejka może przyjąć żądanie przed uzyskaniem odpowiedzi. Stan należy odczytać przez właściciela tej samej wysyłki. Zwykły heartbeat workera oraz odnalezienie otwartej karty przeglądarki nie zamykają tego przebiegu. W kanale LOCAL listę modeli zgłasza serwer przez `/v1/models`. Sam wpis w urządzeniu lub wybrana nazwa modelu nie pobiera wag i nie tworzy nowego procesu. [Broker SaaS](../../src/lion_studio/canonical_saas.py) · [Adapter usług i modeli](../../src/lion_studio/runtime_bridge.py)

Uczestnicy zdefiniowani w bindzie dotyczą rozmowy korzystającej z tej funkcji. Obsada w Generacji zależy od programu konkretnej misji. Dla obu ścieżek osobno sprawdź odbiorcę i zaobserwowany wynik.

## Gdy koordynator SaaS pokazuje odmowę, plan ma zero zadań, a LOCAL jest niedostępny

**Zacznij od pierwszego odmówionego wywołania.** Wróć do **Bieżący stan**, rozwiń w **Wywołania modeli** wiersz koordynatora i odczytaj `id`, `provider`, `status` oraz zapisaną przyczynę lub diagnostykę. Przy odmowie zarejestrowanej przed wysłaniem przycisk **Pokaż bieżący stan połączenia SaaS** otwiera aktualną diagnostykę. Porównaj nowy odczyt z przyczyną zapisaną dla tamtej próby. Użyj filtra dziennika **Odmowy i błędy**, a następnie **Wywołania modeli**. Przy `PROVIDER_CONNECTION_BLOCKED` z przyczyną `CANONICAL_COMPONENTS_UNAVAILABLE` sprawdź komponenty mostu. Gdy potwierdzenie wykonawcy zawiera również `inference_count: 0` i odmowę przed wysłaniem, model nie wygenerował odpowiedzi. Zero pozycji w planie może oznaczać, że koordynator nie dostarczył propozycji przyjętej do planu. Sama etykieta „Odmowa wykonawcy” nie wskazuje błędnych poświadczeń, a stan LOCAL nie wyjaśnia sam przez się wyniku osobnego wywołania SaaS.

| Obserwacja | Co zrobić w Studio |
| --- | --- |
| Brak sesji SaaS albo żądanie logowania | Rozwiń **Połączenie SaaS / LOCAL** i wybierz **Sprawdź połączenie**. Gdy most jest zatrzymany, **Uruchom most SaaS** zleca jego start. Jeśli wymagane jest logowanie, kliknij **Zaloguj do SaaS** i zaloguj się samodzielnie w przypisanym oknie LION na MOON. Po powrocie sprawdź połączenie. Wynik konkretnego żądania trzeba jeszcze odczytać. |
| LOCAL niedostępny | W tym samym panelu kliknij **Uruchom LOCAL**, potem **Sprawdź połączenie**. Lokalny serwer modelu nie korzysta z logowania do konta ChatGPT. Jego profil może wymagać własnego pliku z tokenem usługi. Przy błędzie `RUNTIME_FILE_PIN_CHANGED` sprawdź usługę modelu i bramkę osobno. [Diagnostyka rozruchu](UTRZYMANIE.md) |
| Status wysyłki pozostaje niepewny albo czas obserwacji upłynął | W misji kliknij **Odczytaj wywołanie**. Dla dokładnie powiązanego oczekiwania w panelu połączenia służy do tego **Odczytaj wynik tej wysyłki**. Zachowaj identyfikatory tej samej misji, rozmowy i żądania. Gdy system potwierdził brak wysyłki i pokaże **Wznów to niewysłane żądanie**, możesz wznowić tę konkretną próbę. |
| Odmowa jest końcowa lub program odroczono | Otwórz **Kontrola procesu · wznowienie i korekta → Sprawdź możliwość kontynuacji**. Przeczytaj listę przeszkód, np. zmianę źródła, wyczerpany budżet lub potrzebę dokładnego odczytu. Stan `CONTINUATION_AVAILABLE` potwierdza możliwość przygotowania następcy przy obecnym stanie źródeł; gotowość transportu sprawdź osobno. Jeśli system udostępnia **Wznów misję**, dotyczy to bieżącego programu. **Przygotuj kontynuację** zachowuje poprzedni przebieg i tworzy osobny program z korektą. Sprawdź go i dopiero potem wybierz **Uruchom w tle**. |
| `WAITING_META_SBOM` | Zweryfikuj wskazane plany w zakładce **META-SBOM**. Po właściwych decyzjach wróć do misji i wybierz **Wznów zapis tej misji**. [Procedura publikacji](META-SBOM.md) |

Aby przerwać aktywną misję, wybierz **Zatrzymaj**. Jeśli po anulowaniu pozostaje oczekiwanie tej misji w SaaS, kontrolka może zmienić nazwę na **Uzgodnij oczekiwanie**. Przed rozpoczęciem następnego zadania zachowaj wynik odczytu. **Eksportuj dziennik JSON** umożliwia analizę we własnym środowisku. Dziennik może zawierać prywatne identyfikatory i dane zadania.

[Generacja i widok wykonania](../../src/lion_studio/web/problem-solving.js) · [Sterowanie wznowieniem](../../src/lion_studio/problem_control.py) · [Stan połączeń i logowanie](../../src/lion_studio/web/canonical-connection.js) · [Porównanie linii wykonawczych](PARYTET-AGENTOW.md)
