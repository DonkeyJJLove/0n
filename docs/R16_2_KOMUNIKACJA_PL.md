# R16.2 — połączenie w tle i osobne logowanie

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R16.2 poprawia połączenie istniejącego brokera Node/Electron z `ai_platform`, przygotowanie kontekstu wybranej gałęzi oraz obsługę niepotwierdzonego przygotowania misji. **Połączenie SaaS** uruchamia usługi z ukrytym oknem brokera. **Zaloguj do SaaS** jest osobną, jawną operacją otwarcia logowania. Samo połączenie nie wysyła promptu.

Ta poprawka dotyczy działania aplikacji w tle. Nie dostarcza zakwalifikowanego bezpośredniego klienta HTTP do prywatnego protokołu ChatGPT. Studio komunikuje się lokalnie przez HTTP z Node, ale istniejący transport `CHATGPT_SENTINELX_MCP` nadal używa rzeczywistego renderera Electron do wysłania promptu oraz ingress/MCP do powrotu wyniku. Ukrycie okna nie zmienia tego mechanizmu w bezpośredni transport HTTP do SaaS.

## Instalacja i uruchomienie

Aktualizacja obsługuje **128 dokładnych wariantów manifestu R16 lub R16.1**. Można przejść bezpośrednio z R16; wcześniejsza instalacja R16.1 nie jest wymagana. Własne zmiany zatrzymują nadpisanie. Instrukcję rozpakowania w Downloads, `APPLY_R16_2.py -Apply` i przywrócenia kodu zawiera [R16_2_INSTALL_PL.md](R16_2_INSTALL_PL.md).

Po instalacji uruchom Studio jako dotychczasowy właściciel projektu na MOON:

```powershell
Set-Location -LiteralPath 'C:\Users\OPERATOR\PycharmProjects\0!n'
& '.\.venv\Scripts\python.exe' -B '.\run_studio.py'
```

Pozostaw terminal otwarty. Otwórz `http://127.0.0.1:18765/`, odśwież przez **Ctrl+F5**, zaznacz zapisany artefakt i przejdź do **Backend · komunikacja → Funkcje → Rozwój gałęzi**.

1. Wybierz **Połączenie SaaS**, aby przygotować rozpoznaną konfigurację i uruchomić Node w tle. Stan `STARTING` jest potwierdzeniem rozpoczęcia tej operacji.
2. Wybierz **Stan połączenia**, aby odczytać postęp lub konkretną przyczynę zatrzymania. Odczyt nie uruchamia usług ani pytania.
3. Jeśli potrzebujesz logowania, wybierz **Zaloguj do SaaS**. Możesz to zrobić także podczas `STARTING`: operacja poczeka na uruchomienie Node, maksymalnie 300 sekund. Powtórne kliknięcie w trakcie tego oczekiwania nie tworzy drugiej operacji.
4. Zaloguj się w otwartym oknie istniejącego brokera. Po zalogowaniu ponownie wybierz **Stan połączenia**. Przycisk **X** ukrywa okno i zachowuje działający transport. Polecenie **Zakończ** w menu brokera albo zatrzymanie usługi przez jej właściciela kończy proces. Studio i usługi muszą pozostać uruchomione.
5. Po lokalnym `READY` wpisz krótki cel, sprawdź **Podgląd promptu** i wybierz **Zaplanuj w tle**. Panel funkcji można potem zamknąć i pracować na scenie. Wynik i historię odczytasz w tej samej gałęzi.

`OPEN_REQUESTED` oznacza wyłącznie żądanie otwarcia logowania. `READY` oznacza zaobserwowane lokalne usługi, właściwy profil pracy w tle i edytor wiadomości. Żaden z tych stanów nie potwierdza zalogowanego konta, utworzenia wątku ani otrzymania odpowiedzi modelu.

## Kontekst zaznaczonej gałęzi

Artefakt wyświetlany na scenie może być projekcją większego katalogu źródeł. R16.2 rozwiązuje takie zaznaczenie przez przypięty katalog: ustala wskazane poddrzewo, jego relacje wewnętrzne i relacje graniczne. Widoczny wycinek sceny nie zastępuje zakresu analizy. Dla małej gałęzi mieszczącej się w limitach prompt zawiera pełną topologię tego poddrzewa oraz ograniczone fragmenty dostępnych źródeł z identyfikatorami zawartości.

Duża gałąź automatycznie przechodzi do jawnego trybu **przeglądu strategicznego** `BRANCH_OVERVIEW_V1`, gdy pełny zakres przekracza limit struktury lub wejścia. Pełny przypięty zakres pozostaje u lokalnego właściciela katalogu. Prompt zachowuje odwołanie do niego, rewizję, liczności i skróty kontrolne, ale wysyła ograniczoną reprezentację gałęzi — najwyżej cztery węzły — oraz wybrane fragmenty źródeł. **Podgląd promptu** i dane pokrycia wskazują tę różnicę: `full_scope_complete=true` dotyczy członkostwa poddrzewa, a `complete_subtree=false` opisuje niepełną reprezentację dla AI. Niepełna obserwacja źródeł w `owner_coverage` nadal pozostaje niepełna. Lokalne odwołanie ma `model_access=false`, nie daje modelowi dostępu do pozostałych plików i nie jest ich załącznikiem.

W tym trybie wynik jest planem ogólnym, a nie pełną analizą kodu. Misja ma `source_writable=false`, wymaga pustego `changes` i nie pozwala przygotować ani wykonać zmian plików z tego przeglądu. Dokładne zmiany wymagają osobnej pracy na mniejszym, właściwie przypiętym zakresie. Jeżeli nawet ograniczony przegląd nie mieści się w budżecie, przygotowanie nadal zatrzymuje się z podaną przyczyną.

Nieaktualna rewizja katalogu albo zmieniona zawartość źródła zatrzymuje przygotowanie lub start z podaną przyczyną. Historia zachowuje wcześniej przypięty zakres. Brak przypięcia nie powoduje cichego przełączenia na przypadkowy wycinek sceny.

Jeśli przygotowanie nie powiedzie się albo zaginie jego potwierdzenie, panel zachowuje pierwotny opis, kontekst i ID. **Sprawdź przygotowanie** ponawia tę samą operację przygotowania. Dopiero po potwierdzeniu zapisanego rekordu dostępny jest odczyt misji; nie powstaje pozorna misja zasłaniająca pierwotny błąd komunikatem `REGISTRY_OBJECT_NOT_FOUND`. Przygotowanie i jego sprawdzenie nie wysyłają zapytania do SaaS. Po odzyskaniu przygotowania start pozostaje osobną akcją.

## Usługi i konfiguracja

| Komponent | Lokalny port | Rola |
| --- | --- | --- |
| Mission Control | `8766` | Właściciel żądań i potwierdzeń odpowiedzi. |
| Node ingress | `8791` | Obsługa dokładnej tury MCP. |
| Gateway `ai_platform` | `8780` | Kanoniczne rozmowy, wiadomości i zdarzenia dostarczenia. |
| Przygotowany broker Node/Electron | `8794` | Wstrzymany konsument; dopuszczenie jednego przypiętego żądania. |

Profil `moon-pr456-r16_2` jest zapisany w [configs/runtime-services.moon-r16_2.json](../configs/runtime-services.moon-r16_2.json). Gateway dla SaaS zależy od Mission Control; lokalny model na `8772` pozostaje opcjonalny dla transportu `LOCAL`. Nowa przygotowana kopia uruchamia prawdziwy renderer z ukrytym oknem i wyłączonym ograniczaniem pracy renderera w tle. Konsument nie opróżnia automatycznie kolejki.

Przygotowanie może przenieść dokładnie rozpoznane konfiguracje R9/R9.2/R9.3/R16.1 do nowego profilu, w zakresie przypisanego hosta i właściciela. Zachowuje poprzednie kopie brokera oraz dokładne kopie konfiguracji `runtime-services.pre-r16_2.<sha256>.json` i `browser_bridge.pre-r16_2.<sha256>.json`. Historyczne szablony pozostają niezmienione. Własna lub obca konfiguracja powoduje `BLOCKED`; częściowo wykonane przygotowanie ma stan `PARTIAL_BLOCKED` z podanym etapem. Te operacje konfiguracji mają własne potwierdzenia i nie tworzą jednej transakcji z instalatorem kodu.

Zalogowanie używa istniejącego profilu przeglądarki. Lokalne wywołanie `POST /api/canonical/login` wymaga tokenu Studio i pustego obiektu JSON; otwiera wyłącznie stały cel logowania. Nie przyjmuje dowolnego adresu ani promptu. `GET /api/canonical/status` pozostaje odczytem i pokazuje również stan jawnie zleconego logowania.

## Wynik i odzyskiwanie

Sesja aplikacji, misja rozwoju, kanoniczna rozmowa, żądanie i wiadomość mają odrębne identyfikatory. Panel pokazuje je osobno. Potwierdzenie wykonania wymaga kanonicznego zdarzenia `ASSISTANT / DELIVERED` dla właściwego żądania oraz walidacji odebranego planu. Adres wątku pochodzi z potwierdzonej relacji transportu.

Po usunięciu przyczyny `BLOCKED` użyj **Wznów tę misję** wyłącznie wtedy, gdy właściciel transportu potwierdza brak próby wysłania. Zachowuje to to samo żądanie. Stany `OUTCOME_UNKNOWN` i `SEND_UNKNOWN` wymagają odczytu istniejących potwierdzeń. **Odczytaj stan** ani **Stan połączenia** nie ponawiają wysyłki. Nie uruchamiaj zastępczego pytania w celu odgadnięcia wyniku poprzedniego.

Plan modelu jest propozycją. Tryb przeglądu dużej gałęzi nie dopuszcza zmian plików. Dla pozostałych misji ewentualne zmiany wymagają osobnego przygotowania, przeglądu i wykonania przez istniejącego właściciela zmian źródeł. Odebrana odpowiedź nie wykonuje kodu automatycznie.

## Zakres potwierdzenia

Odczyt hosta MOON wskazywał zainstalowane R16; nie potwierdzono instalacji R16.1. W poprzedniej obserwacji spośród wymaganych portów nasłuchiwał tylko `8780`, a wskazany Linux agent powrotu MCP był offline. Nie jest to opis przyszłego stanu po zastosowaniu poprawki.

Przegląd wskazanych źródeł `ai_platform` i dostępnych kopii nie wykazał zakwalifikowanego, uwierzytelnionego klienta HTTP do tworzenia wątków, wysyłania i odczytu ChatGPT bez renderera. Nie dowodzi to braku takiego kodu w nieodczytanej lokalnej kopii użytkownika. Lokalny HTTP sterujący Node i nazwa „background” nie są potwierdzeniem takiego transportu.

Testy kontrolowane sprawdzają przygotowanie kontekstu, odzyskiwanie potwierdzeń, rozdzielenie połączenia od logowania, kontrakty Node/Python i lokalnego HTTP oraz zachowanie tożsamości i brak automatycznego ponawiania wysyłki. Nie zastępują rzeczywistego odbioru SaaS. Taki odbiór wymaga utworzenia lub użycia właściwego wątku, powrotu odpowiedzi przez MCP do tej samej kanonicznej rozmowy i pojawienia się planu w 0!n z potwierdzonym pochodzeniem.
