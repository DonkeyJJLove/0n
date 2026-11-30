# R16.7.9 — korekta, weryfikacja i pojemność LOCAL

Rzeczywista misja R16.7.8 odebrała plan oraz obie recenzje SaaS i wykonała dwa wywołania
LOCAL. Zakończyła się FLEET_REPAIR_BUDGET_EXHAUSTED. Nie doszło do zapisu źródeł.
Sam brak sukcesu nie wynikał z przerwanego transportu.

Pierwszy kandydat używał time.monotonic() zgodnie z poleceniem SaaS. R16.7.8 sprawdzał
jednak wyłącznie time.perf_counter(), a wariant „e.code in (None, 0)” nie należał do jego
obsługiwanej gramatyki. Wynik „call target” zatrzymał evaluator przed wykonaniem przypadków.
Jednocześnie kod miał rzeczywisty błąd: obsługa wyjątków obejmowała pass wewnątrz finally,
a nie main. Druga propozycja poprawiła położenie obsługi wyjątków, ale nie inicjalizowała
outcome przed normalnym powrotem main. Recenzent prawidłowo zablokował zapis.

Dotychczasowa korekta otrzymywała oryginalny baseline i krótką projekcję uwag. Nie widziała
odrzuconego kodu jako bieżącego dokumentu do zmiany. Testy z góry wybierające poprawną
drugą odpowiedź sprawdzały przejścia maszyny stanów, lecz nie dowodziły kompletności
wejścia rzeczywistego workera. Ten zakres dowodu należy zachować przy interpretacji
wcześniejszych wyników, zamiast usuwać historię.

FINITE_REVIEW_REPAIR_V2 w nowych programach wprowadza odrzucony postimage jako podstawę
kolejnej propozycji w pamięci. Dokładne uwagi oraz kontrprzykłady trafiają do tego samego
zadania. Przypięcia źródłowe właściciela nadal opisują niezmienione oryginalne pliki.
Pierwszy prompt LOCAL zachowuje limit 8000 znaków; V2 prompt korekty ma jawny limit
12000 znaków. Jego zakres obejmuje pełne istotne findings, kontrprzykłady błędów oraz
regression_contract wszystkich dziewięciu przypadków wraz z oczekiwanym outcome i wyjątkiem.
Dzięki temu worker widzi również warunki, które już przeszły kontrolę i muszą pozostać
spełnione. Pełny feedback pierwotnej oceny i dowody są archiwizowane. Brak miejsca na
istotne uwagi nie jest zastępowany ich cichym obcięciem. Większy jawny budżet wejścia
nie jest nową próbą, zgodą na efekt ani dowodem poprawnej inferencji.

Po scaleniu korekty aplikacja tworzy pełny kandydat, ponawia niezależne sprawdzenia,
przekazuje dowody recenzentowi i zapisuje tylko zatwierdzoną wersję. Nowy kontekst nie
nadaje uprawnienia do zapisu i nie zmienia istniejących granic wykonania.

Weryfikator V2 ujawnia obsługiwane możliwości i raportuje konkretny wynik każdego
sprawdzenia. Brak możliwości sprawdzenia pozostaje odrębnym stanem od wykrycia błędu.
Sprawdzane dane obejmują oczekiwany i rzeczywisty status, stdout, pomiar czasu, propagację
wyjątku/kodu zakończenia oraz argumenty. Deklaracja modelu nie staje się wynikiem testu.
Weryfikator V1 pozostaje odrębną implementacją dla związanych z nim historycznych dowodów.
Dziewięć przypadków V2 obejmuje również SystemExit(1) i SystemExit z kodem tekstowym;
kontrakt wymaga FAILED dla każdego niezerowego lub tekstowego kodu zakończenia.

Budżet nie wzrasta: najwyżej dwie propozycje w pierwotnym czasie i bez odtwarzania faz
po restarcie. Zmienione źródło, anulowanie, brak postępu, brak dowodów i nieznany efekt
nadal blokują zapis. Widok końca misji pokazuje pozostały błąd oraz osobno warunek stopu,
a nie jedynie kod wyczerpanego limitu. Prompty pozostają w LPCL 1.2.

Transport, kod przeglądarkowego brokera, konfiguracja sesji oraz piny profilu R16.7.8
pozostają zachowane. Adapter runtime rozszerza wyłącznie obsługę lokalnego modelu.
Nowe programy V2 żądają do 4096 tokenów odpowiedzi i response_format json_object.
Kontrakt z góry przypina reasoning_effort medium dla pierwszej propozycji oraz
revision_reasoning_effort low dla korekty. Nie jest to retry ani zwiększenie budżetu.
Właścicielski profil serwera pozostaje medium; osobne żądanie korekty jawnie wskazuje low. Podgląd LPCL wiąże profil instrukcji SOURCE_WORKER_V2.
OWNER_BOUND_PATCH_V2 upraszcza wynik modelu do changes z source_index, old_text i
new_text. Indeks jest liczbą całkowitą z dokładnej tabeli capture_sources tego
wywołania. Aplikacja dodaje przypięte path, expected_sha256, order_digest oraz schema;
projekcja metadanych nie przyznaje prawa do zapisu. Walidacja kotwic, zakresu, składni,
zachowania i bramka właścicielska pozostają obowiązkowe. Archiwum wiąże digests wyniku
surowego i projekcji. Wynik starszego formatu z schema nie jest normalizowany: błędny
hash, ścieżka lub zlecenie nadal podlegają odrzuceniu przez dotychczasowy verifier. To gramatyka producenta JSON; odpowiedź nadal podlega
normalnej walidacji, ocenie i kontroli uprawnień. V1 zachowuje limit 2048 i dotychczasowy
kontrakt bez nowych pól sterowania.

Dla llama.cpp aktywny n_ctx pochodzi z /v1/models, a wejście jest mierzone przez
/apply-template i /tokenize tego samego endpointu. Pomiar uwzględnia reasoning_effort,
response_format oraz add_generation_prompt. Nie korzysta z deklaracji n_ctx_train
ani przelicznika znaków. Efektywny limit to min(żądany limit, n_ctx − input_tokens − 64).
Brak minimalnej przestrzeni na odpowiedź zatrzymuje inferencję. Pełna tablica tokenów
przechodzi walidację liczb i rozmiaru bez ogólnego skracania danych UI. Brak odpowiedzi
końcowej zapisuje ograniczone metadane finish_reason, usage i local_capacity; pola
rozumowania nie zastępują kodu ani nie trafiają do archiwum tego błędu.

Odczyt rzeczywistego modelu ujawnił kontekst 4096 i reasoning budget 0. Oddzielny helper
konfiguruje dokładnie przypięte źródło istniejącego supervisora ai_platform. Nowe
wejście -ModelOnly wybiera 8192 tokeny, budget -1 i effort medium, zachowując -n 384.
Nie uruchamia panelu, WSL ani floty. Przed efektem wymaga pustych slotów, zgodnego SID,
argumentów, PID i czasu startu oraz pełnych hashy źródła, EXE, DLL i GGUF. Ponownie
weryfikuje stan przed użyciem uchwytu procesu i uzgadnia profil po starcie.

APPLY_R16_7_9.py -Apply -ConfigureLocalWorker przygotowuje plan właścicielski przed
instalacją, zapisuje źródła Studio, a następnie wykonuje ten plan. Są to dwie transakcje;
nie należy deklarować jednej atomowej operacji obejmującej wszystkie pliki i procesy.
Samo -Apply aktualizuje Studio bez zmiany modelu. Plan natywny sprawdził pełne piny,
a odmowa dla SYSTEM zachowała model właściciela. Nie jest to dowód właścicielskiego
restartu ani jakości odpowiedzi.

Wcześniejsze snapshoty Windows 141/141 i 78/78 pozostają historycznymi dowodami,
nie kwalifikacją bajtów końcowego kodu. Końcowy snapshot przeszedł 97/97 testów
w 13 osobnych procesach, bez pominięć. Źródła aplikacji, testy i helpery odpowiadają
SHA w native_affected_phase_final.json. Pełny lokalny zestaw przeszedł 374 testy.
Historyczny zablokowany fixture HTML jest pomijany przed kopiowaniem i nie wchodzi
do pakietu zmian. Limit 15 s w fixture floty nie został podniesiony. Osobna diagnostyka
pierwotnego REVIEW_PENDING przeszła trzy świeże próby z ciągłym postępem; nie ustaliła
przyczyny wcześniejszego wolniejszego przebiegu całego zestawu.

Historia rzeczywistych prób pozostaje zachowana w analysis. Wczesny profil reasoning
bez gramatyki JSON nie dał poprawnego JSON; wcześniejsze low ze starym kontraktem
zwracało wadliwą korektę lub fikcyjny hash. Medium z compact poprawił oba odrzucone
postimage przy siedmiu przypadkach, lecz rozszerzenie V2 do dziewięciu ujawniło dalsze
regresje. Kolejna próba medium przeszła 9/9 dla nowej pierwszej propozycji, ale korekta
skopiowała wartości atrap do nowych wyjątków i naruszyła ich tożsamość.

Projekcja feedbacku zastąpiła testowe wartości symbolicznym typem, tożsamością i klasą
kodu zakończenia. Pełne dowody pozostały zarchiwizowane. Instrukcja wymaga propagacji
tego samego obiektu przez bare raise. Następna korekta medium wyczerpała 4096 tokenów
bez tekstu końcowego, mimo wejścia 3174 przy n_ctx=8192; finish_reason=length po
240,446 s. Nie był to brak miejsca na wejście i nie został uznany za sukces.

Końcowy kontrakt z góry przypina medium dla pierwszej propozycji i low dla jedynej
korekty. W rzeczywistej próbie na tej samej GGUF w izolowanej instancji CPU obie
odrzucone wersje zgłoszonego launchera przeszły po 9/9 przypadków. Czasy wyniosły
45,750 s i 52,347 s, zużycie odpowiedzi 487 i 627 tokenów, wejścia 3120 i 3174.
Worker miał zwykły budżet 300 s, bez override i bez dodatkowego retry; serwer zachował
-n 384. Instancja CPU została zatrzymana. Źródła projektu i model 8772 pozostały
niezmienione. To dowód naprawy konkretnego workflow launchera, nie wszystkich modeli,
zadań ani całego wdrożenia E2E. Raport real_local_cpu_qualification.json zawiera
metadane, przypadki i SHA kandydatów; nie zawiera kodu odpowiedzi ani reasoning.

Widok zakończonej misji pokazuje wynik i przyczynę zatrzymania zamiast starego
WAITING_RESPONSE z transportu. Projekcja UI ma osobne sprawdzenia DOM i nie nadaje
wynikowi statusu sukcesu.

Kontrolowany audyt łańcucha HTTP child_order → ControlPlane → RoutingBroker →
RuntimeBridge przeszedł trzy przypadki: V1, V2_INITIAL medium i V2_REVISION low.
Potwierdził parametry, równość wejścia i sterowania między preflight i inferencją,
przypięty receipt, zachowanie surowego compact output oraz walidację postimage.
Używał odpowiedzi kontrolowanych na loopback; nie wykonywał inferencji modelu ani
zapisu źródeł. controlled_wire_arg_audit.json jest odrębnym dowodem.

Właścicielski restart produkcyjny i nowa misja SaaS pozostają NOT_VERIFIED. Końcowa
kwalifikacja archiwum nastąpi po zbudowaniu ZIP i będzie zapisana w odrębnym raporcie
z jego dokładnym SHA. Do sprawdzonego ZIP nie będą dopisywane raporty ani nowe pliki.
