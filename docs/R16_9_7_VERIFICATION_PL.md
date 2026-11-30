# R16.9.7 — dowody i kontynuacja weryfikacji

W analizowanym zatrzymaniu plan zawierał typowaną potrzebę `VERIFICATION` wskazującą `LAUNCHER_STATS_STUB_CASES_V2`. Ten wykonawca istniał w katalogu, lecz plan nie zawierał opcjonalnego `verification_profile`. Poprzednia ścieżka nie powiązała potrzeby z wykonawcą i zwróciła `NOT_RUN`. Recenzja zachowała kandydata, ale nie miała wymaganego dowodu. Samo ponowne dostarczenie źródeł lub ponowienie pracy workera nie usuwa tej przyczyny.

Polityka `EXPLICIT_VERIFICATION_BINDINGS_V1` wiąże dokładnie nazwane, typowane wymagania z katalogiem zarejestrowanych wykonawców. Obejmuje dostępne kontrakty zachowania oraz sprawdzenia statyczne: parser AST Pythona, parser JSON i `node --check` dla obsługiwanych źródeł JavaScript. Wybór nie wynika ze zgadywania znaczenia swobodnego opisu celu. Jawny `verification_profile` nadal może wskazywać zarejestrowany kontrakt; nie jest jedyną drogą uruchomienia wykonawcy.

Każdy wynik odnosi się do konkretnego kandydata i określonego zakresu. `PASS` parsera oznacza poprawność składni lub formatu. Wynik zarejestrowanego kontraktu zachowania potwierdza tylko jego nazwane przypadki. `LAUNCHER_STATS_STUB_CASES_V2` jest takim ograniczonym kontraktem, a nie ogólnym dowodem poprawności dowolnego programu. Nieznana lub niedostępna zdolność pozostaje widocznym, niespełnionym wymaganiem. Nowy dowolny test opisany przez model nie staje się automatycznie wykonywalnym poleceniem.

Program `SAVED_CANDIDATE_VERIFICATION_V1` umożliwia kontynuację zachowanego wyniku `NEEDS_VERIFICATION`. Backend sprawdza powiązanie kandydata, planu, źródeł i dostępnych wykonawców. Następnie przygotowuje nowy program LPCL dla tej wersji danych. Operator ogląda podgląd i jawnie go uruchamia. Oryginalna misja nie jest przepisywana.

Kontynuacja wykonuje weryfikację przypiętego kandydata i zbiera aktualne dowody. Następnie przeprowadza świeżą ocenę SaaS z tymi dowodami. Dopiero wynik tej oceny i istniejące kontrole właściciela mogą dopuścić zapis oraz odczyt zapisanych źródeł. Zmienione źródła lub niezgodny kandydat wymagają wyjaśnienia; stary dowód nie przechodzi automatycznie na nową treść. Kontynuacja nie odtwarza zarysu LOCAL, planu SaaS ani pracy workerów.

Panel przedstawia wymagane dowody, wyniki oraz działania dopuszczone przez backend. Przygotowanie kontynuacji i jej wykonanie są osobnymi czynnościami. Instalacja aktualizacji nie tworzy takich programów i nie inicjuje komunikacji z modelami.

Poszczególne wymagania planu mogą korzystać z różnych wykonawców. Każde ma własny wynik, zakres ścieżek i powiązanie z predykatem. Dostępność wynika z katalogu zdolności przypiętego do programu:

| `VERIFICATION.capability` | Zakres dowodu |
| --- | --- |
| `PYTHON_AST_PARSE` | Parsowanie pełnej treści Python; bez importowania ani uruchamiania aplikacji. |
| `JSON_PARSE` | Parsowanie pełnej treści JSON; bez potwierdzania semantyki konfiguracji. |
| `NODE_SYNTAX_CHECK` | Stałe wywołanie `node --check`; bez wykonania kodu JavaScript. Brak Node oznacza niedostępność. |
| `LAUNCHER_STATS_STUB_CASES_V2` | Dziewięć ograniczonych przypadków launchera: wynik, czas, argumenty i zachowanie wyjątków. |

Przykład potrzeby planu: `{"kind":"VERIFICATION","capability":"PYTHON_AST_PARSE","path":"src/main.py","reason":"Sprawdzenie składni zmiany","predicate":"Pełna treść kandydata daje się sparsować"}`. Ścieżka musi należeć do przypiętego zakresu zadania. Takie wymaganie nie dopuszcza nowego pliku, wykonawcy, polecenia ani rozszerzenia zakresu. Szerszy predykat wymaga osobnego dowodu; recenzent ocenia jego zgodność z rzeczywistym zakresem sprawdzenia.

Wewnętrzne API kontynuacji korzysta z istniejącego właściciela misji:

| Operacja | Żądanie |
| --- | --- |
| `POST /api/development/verification/prepare` | `id` nowego programu, `parent_id`, `expected_parent_revision`, `expected_parent_digest`, `expected_candidate_digest`; dokładnie te pięć pól. |
| `POST /api/development/start` | `id` przygotowanej kontynuacji i jej `expected_digest`; osobne, jawne uruchomienie. |
| `POST /api/development/observe` | `id`; odczyt dokładnego, istniejącego przebiegu. |
| `POST /api/development/worker/reconcile` | `id` i `expected_revision`; odczyt potwierdzeń zapisu, jeśli backend udostępnia `can_reconcile`. |

Ponowienie identycznego przygotowania z tym samym `id` zwraca zachowany program. Utrata odpowiedzi nie uprawnia do nowej wysyłki lub zapisu. Panel korzysta z `verification_control`, aby pokazać dostępne działania, braki i konkretne wyniki. Zmiana źródeł, kandydata, wymagań, katalogu lub przypiętej misji zatrzymuje użycie nieaktualnych dowodów. Po zapisie zmienia się stan pakietu i jego potwierdzeń; dowód nadal odnosi się do niezmiennego pakietu ocenionego przez SaaS.

Wykonawcy są zamkniętym katalogiem obsługiwanych zdolności tej wersji. System nie uruchamia dowolnego kodu testowego ani poleceń powłoki wygenerowanych przez model. Rozszerzenie na kolejne rodzaje zadań wymaga dodania zarejestrowanego wykonawcy, kontraktu wejścia i przypisanego dowodu; dynamiczny ogólny wykonawca takich testów nie jest dostępny w tej wersji.

Raport `reports/r16_9_7/validation.json` oddziela testy automatyczne, sprawdzenia lokalne i obserwacje natywne od obiegu z żywym SaaS. Lokalny wynik dla zachowanego kandydata nie dowodzi, że kontynuacja została wykonana na instalacji użytkownika. Ten obieg należy sprawdzić po instalacji przez przygotowanie i jawne uruchomienie nowego programu kontynuacji.
