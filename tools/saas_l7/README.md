# LION — przebudowa styku SaaS na warstwie aplikacji, R1

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Status: **IMPLEMENTACJA REFERENCYJNA, NIEZINTEGROWANA ZE STUDIO**. Ten pakiet nie jest kolejnym instalatorem Studio. Zawiera projekt granicy transportowej, działający rdzeń stanów SQLite, pasywny adapter zdarzeń Electron i testy. Nie zawiera zakwalifikowanego dekodera aktualnego prywatnego protokołu ChatGPT ani dowodu rzeczywistej odpowiedzi SaaS. Nie zmienia instalacji Windows. Nie należy zastępować nim plików R9.x przez kopiowanie.

## Co ma istnieć na koncie SaaS

Wątek lokalny LION nie jest wątkiem konta ChatGPT. Nowy natywny wątek musi zostać utworzony przez rzeczywistą operację aplikacji ChatGPT w zalogowanej sesji. Dla tworzenia przez pierwszą wiadomość nie wolno obiecywać osobnego pustego wątku przed przyjęciem tej wiadomości przez usługę. Praca w ukrytym WebContents nie znosi tego wymagania. Po zapisaniu wiadomości musi istnieć identyfikator natywnej rozmowy, identyfikator wiadomości użytkownika i możliwość ponownego odczytu zapisanego materiału. Widoczność pozycji na bocznej liście jest odrębną obserwacją interfejsu. Brak na tej liście sam nie rozstrzyga trwałości; brak zewnętrznego identyfikatora i odczytu zapisu oznacza brak dowodu utworzenia.

Ruch aplikacji należy obserwować w sesji, która wykonała wysłanie. Nie należy odtwarzać prywatnych żądań HTTP z przechwyconych cookies. Przeglądarka pozostaje właścicielem logowania i wysłania. Adapter protokołu rozpoznaje wyłącznie ruch konkretnej próby i normalizuje jego odpowiedzi. Zmiana schematu prywatnego protokołu zatrzymuje jego kwalifikację; lokalne HTTP 200 i zielone wskaźniki nie zastępują aktualnego dekodera.

## Co ustalono

Przeczytany `browser.cjs` nie posiada dekodera odpowiedzi HTTP/SSE ChatGPT. Operuje na DOM: wykrywa edytor, wypełnia go, klika i oczekuje adresu pasującego do rozmowy. Wynik wraca oddzielnie przez modelowe wykonanie SentinelX get/complete. Kod ma zatem dwie zależności: niezweryfikowaną drogę wysłania w UI oraz oddzielną drogę ukończenia tury. Poprawienie producenta ingress nie weryfikuje pierwszej z nich.

Tworzenie rozmowy dopuszcza `_clearProjectComposer`, czyli wyczyszczenie istniejącego szkicu. Po awaryjnym wybraniu nowego czatu `_anyChatComposerReady` dopuszcza dowolny gotowy edytor na domenie ChatGPT. Następnie samo rozpoznanie URL tworzy obiekt `created`; istniejąca domena zapisuje z niego bridge. To za słaby dowód dla związania konkretnego pytania z konkretną zapisaną wiadomością SaaS. W gałęzi istniejącej rozmowy adapter zwraca powodzenie po kliknięciu, bez potwierdzenia serwera. Polling przycisku i niewidoczność karty nie stanowią kontrolera transakcji.

Odczyt MOON w tym zadaniu wykazał proces Electron PID 27788, właściciel `MOON\OPERATOR`, sesja Windows 1, z kopii `4edce1d875b1832a0417352f`. `prepared.json` wskazuje `1eb15d6c84ff2584752e9f0e`. Na badanych portach 18765, 18766, 8766, 8791, 8793 i 8794 nie było nasłuchu; 8780 należał do PID 28820. Zainstalowane `pyproject.toml` wskazywało 0.9.2. Jest to obserwacja rozjazdu, nie dowód, że blokada jednej instancji była jego przyczyną. Nie kończono procesów, nie czytano cookies, nie uruchamiano sesji i nie wysyłano pytania.

## Właściciele i granice

| Właściciel | Odpowiedzialność | Dowód końca jego operacji |
| --- | --- | --- |
| Studio / intencja | Pytanie, artefakty, rola, wybrana trasa i pełne canonical pins | Niezmienny plan konkretnego wywołania |
| Kompilator projekcji | Bootstrap nowego wątku albo kontynuacja, prompt roli i manifest załączników | Wersja kompilatora, shared/context/projection digest i hash rzeczywiście wysłanych bajtów |
| Conversation owner ai_platform | Lokalna rozmowa, epoch, lane, wiadomości i external bridge | Kanoniczny odczyt zapisanego bridge’a i dispatch evidence |
| Owner-session runtime | Właściwe konto, profil, partition, instancja i wersja adaptera | Odpowiedź działającego control plane z tymi samymi przypięciami |
| Browser/UI driver | Przygotowanie dokładnego celu i pojedyncze wysłanie | Wyłącznie obserwacja próby; bez własnej deklaracji trwałości |
| Decoder/readback L7 | Powiązanie outbound request, server response i niezależnego odczytu zapisanej wiadomości | Native conversation ID, user message ID, request ref i zgodny digest |
| SentinelX / result relay | Odczyt i ukończenie dokładnej tury, claim/respond, receipt | Zgodny wynik i receipt; bez przypisywania mu prawa do działań LPCL |
| Delivery owner | Zapis ASSISTANT oraz DELIVERED | Odczyt właściwej gałęzi i odpowiedzi w kanonicznej rozmowie |

Proces przeglądarki może obsługiwać niewidoczne widoki. Widok musi jednak mieć jednoznacznego właściciela, partition i instancję. Autoryzacja nie pochodzi z aktywnej karty, nazwy modelu wypisanej w odpowiedzi ani z samego procesu Electron. Ta sama sesja jest w rdzeniu serializowana do końca uzgodnienia; równoległość wymaga odrębnych prawidłowo związanych sesji albo późniejszego rozszerzenia kontraktu wielowidokowego. Samo utworzenie czterech gałęzi nie izoluje jednego współdzielonego edytora.

## Zmieniony obieg

Rdzeń zapisuje dopuszczenie próby przed operacją UI. Weryfikuje owner-session, kwalifikację dekodera, gotowość control plane, utrwalanie historii, cel projektu i brak zastanego szkicu. Uzbraja obserwator przed przygotowaniem UI. Przed pojedynczym submit zapisuje zamiar. Po wysłaniu czeka na dowód serwerowego zapisu, nie na dowolny adres bieżącej karty.

Dowód jest zgodny wyłącznie wtedy, gdy konto, partition, instance, wersja adaptera, hash wysłanej treści, trwała historia i projekt odpowiadają przyjętemu wywołaniu. Zawiera zewnętrzny identyfikator rozmowy, native user message ID oraz request ref. `persisted_message_readback` nie może powstać z kliknięcia, pojawienia się URL, `[DONE]` ani dowolnego ID wydobytego ze strumienia. Musi wynikać z kwalifikowanego odczytu konkretnej zapisanej wiadomości. W CREATE wątek nie jest wiązany przed tym krokiem; w REUSE native ID musi zgadzać się ze wskazanym istniejącym bridge’em.

Dopiero wtedy właściciel domeny wykonuje idempotentne bind/readback. Używa `binding_context_digest` dla bridge’a, zachowując osobno zamrożony kontekst USER. Gdy canonical pins się zmieniły, zapis zewnętrzny pozostaje w rejestrze, ale nie przechodzi automatycznie do następcy. Zdarzenie opisuje `STALE_CANONICAL`, nie nowy binding dobrany według podobieństwa tekstu.

Po zapisaniu bridge’a trwa niezależne oczekiwanie na wynik MCP. Native transport nie uznaje tekstu DOM za równoważny ukończonej turze. Result relay weryfikuje exact turn, hash i zgodny bridge, a istniejący właściciel wykonuje broker receipt oraz canonical delivery. Operacje odbioru nie wysyłają ponownie pytania. W UI muszą być widoczne osobno: zapis w LION, próba browsera, wiadomość zapisana na SaaS, bridge zapisany, wynik odebrany i odpowiedź dostarczona.

## Logowanie, uruchomienie i odzyskiwanie

Start należy rozdzielić od wysyłki. Supervisor najpierw uzgadnia przygotowany profil z rzeczywistą działającą instancją, jej kontem i control plane. Stary proces bez portu nie jest READY. Nowy proces, który oddał blokadę jednej instancji staremu, również nie jest READY. Przejęcie wymaga protokołu graceful handoff albo jawnego zakończenia dokładnie rozpoznanej poprzedniej instancji, z zachowaniem profilu i historii. Nie należy usuwać blokad katalogowych ani uruchamiać drugiej kopii na tych samych danych.

Logowanie odbywa się w sesji właściciela. Runtime SYSTEM nie jest sesją `OPERATOR` i nie powinien udawać jej przez skopiowanie cookies. W kodzie nowej granicy nie ma wartości poświadczeń ani dostępu do ich magazynów. Browser session i konto SaaS muszą mieć rozpoznaną, niepublikowaną na zewnątrz tożsamość scope; sama obecność edytora jej nie dowodzi.

Po restarcie przyjęta próba nie trafia ponownie do submit. Rejestr SQLite pozwala odczytać outbound evidence, wykonać readback oraz dokończyć idempotentny bind. Utrata odpowiedzi bind nie tworzy drugiego wątku. Niepewne wysłanie pozostaje nierozstrzygnięte do odczytu. Rdzeń nie udostępnia automatycznego resetu takiej próby ani zwalniania zajętej sesji na podstawie timeoutu. Kontrolowane anulowanie pewnej niewysłanej próby i procedura operatora dla nierozstrzygniętych stanów są jeszcze zadaniami integracji, nie zaimplementowanymi funkcjami tego R1.

## Drony, LOCAL, LPCL i artefakty

Dron logiczny to projekcja zadania z wersjonowaną rolą, nie nowy transport. LOCAL korzysta ze swojego API adaptera i własnego model release; SaaS z owner-session i tego styku L7. Worker deterministyczny używa kontraktu zadania i receiptu wykonania. Każda gałąź zachowuje własną tożsamość, status i wynik. Wspólny komunikat może wskazywać powiązane artefakty, ale lokalna ścieżka nie oznacza dostępnego załącznika SaaS.

Manifest artefaktów musi rozróżniać referencję, przesłane bajty, załącznik przyjęty przez SaaS i materiał rzeczywiście dołączony do wywołania. Każdy transfer wymaga rozmiaru, hashu, media type, właściciela i receipt. Ten rdzeń realizuje obieg wiadomości; transfer plików jest osobnym portem do implementacji i odbioru. Nie ma tu deklaracji, że artefakty zostały już przekazane do ChatGPT.

Wynik LPCL przez SaaS pozostaje propozycją z własnym promptem i pochodzeniem. Nie wykonuje się go w parserze SSE, observerze ani funkcji bind. Właściciel LPCL zachowuje oddzielne dopuszczenie i wykonanie. Dotychczasowy kontrakt `proposal != authority != effect != completion` pozostaje obowiązujący.

## Co działa w tym pakiecie, a co pozostaje do wykonania

`src/exchange.cjs` wykonuje trwałe dopuszczenie, serializację sesji, odzyskiwanie bez ponowienia, walidację normalizowanego readback, odrębny binding, wynik MCP i finalny receipt. `src/wire.cjs` dekoduje framing SSE po granicach bajtów, bez wnioskowania o prywatnej semantyce zdarzeń. `src/electron-tap.cjs` pasywnie obserwuje wybrany WebContents przez interfejs debugger, filtruje wybrane żądanie i odrzuca niejednoznaczne dopasowania. Nie odtwarza żądań HTTP. Nie eksportuje nagłówków ani cookies.

Warunek dopuszczenia profilu `QUALIFIED_LIVE_READBACK` jest interfejsem zaufanego composition root, nie dowodem kryptograficznym. Nie może go ustawiać formularz operatora ani model. W tym pakiecie **nie ma takiego profilu dla produkcyjnego ChatGPT**. Testy używają jawnie oznaczonych sobowtórów. Również porty `browser.prepare/submitOnce/readback`, `canonical.bindOrReadback/currentPins` oraz walidowany odbiór wyniku MCP nie są jeszcze podłączone do Studio. Port kanoniczny musi w czasie integracji zapewnić transactional compare-and-set pins i readback idempotency; samo sprawdzenie `currentPins` przed zapisem nie usuwa wyścigu.

Następnym konkretnym krokiem jest uzgodnienie jednej działającej instancji właściciela, podłączenie obserwatora w jej composition root i zarejestrowanie ograniczonej próby dla jawnie wybranego pytania. Surowe cookies, tokeny i pełny ruch nie mogą trafiać do raportu. Z tej obserwacji należy wyprowadzić wersjonowany decoder/readback oraz jego testy kontraktowe. Dopiero później podłącza się porty domeny i kończy rzeczywisty odbiór: zapis wiadomości na koncie, odczyt tego samego wątku, bridge, wynik MCP, broker receipt oraz ASSISTANT/DELIVERED w LION. Bez tego pakiet pozostaje R1 przebudowy, a nie naprawionym transportem produkcyjnym.

## Uruchomienie testów

Wymagany Node.js z `node:sqlite`; wykonanie sprawdzono na v24.19.0. Kod nie wymaga zależności npm. Z katalogu pakietu:

```text
node --test tests/exchange.test.cjs
```

Testy obejmują faktyczną bazę SQLite, dwóch właścicieli tej samej bazy, restart po niepewnym submit, sprzeczne sesje i digests, zmianę canonical epoch, odczyt po błędzie bind, rozdzielenie MCP i DOM, framing SSE oraz atrapy interfejsu Electron. Nie uruchamiają rzeczywistego konta ChatGPT, nie kwalifikują schematu prywatnego protokołu i nie dowodzą native thread persistence.
