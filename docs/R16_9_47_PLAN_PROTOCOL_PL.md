# R16.9.47 · recenzja i korekta planu

Ostatnia zachowana awaria miała trzy odrębne przyczyny: recenzent LOCAL otrzymywał ogólny port decyzji zamiast małej oceny, korektor musiał odtwarzać długie identyfikatory planu, a zdublowanego zadania nie można było jawnie scalić. Jedna z recenzji miała tylko 521 tokenów dostępnego wyjścia. Kolejna poprawka odwołała się do nieistniejącego wiersza; następna odpowiedź została ucięta. Nie powstał kandydat kodu.

## Rozdzielone role

`PLAN_REVIEW` działa tak samo w LOCAL i SaaS: zwraca `verdict` i krótkie `assessment` albo konkretny odczyt. Recenzent nie odtwarza ogólnego planu wykonania, schematu narzędzi ani geometrii każdej operacji. Ocena pozostaje opinią INFER.

`PLAN_REPAIR` zwraca poprawkę planu albo odczyt. Wiersze mają krótkie adresy `r0`, `r1` itd. przypisane przez właściciela do dokładnej wersji planu, celu, kryteriów i recenzji. Nowe wiersze otrzymują adresy `n0`–`n7`; ich trwałe identyfikatory tworzy właściciel. Model określa treść, rodzaj pracy, zależności i zakres, a nie identyfikatory infrastruktury.

Poprawka zawiera `reason`, `changes`, opcjonalne `additions` i `supersedes`. `changes` zmienia wskazane pola istniejących wierszy; pola pominięte pozostają. Wybór nowego rodzaju wiersza usuwa wyłącznie niepasujące odziedziczone pola; jawnie podane nielegalne pola są błędem. Nowe zależności korzystają z krótkich adresów tej samej wersji.

## Scalanie bez gubienia obowiązków

`supersedes` wiąże wycofany, błędnie zdublowany wiersz z jawnymi zastępczymi obowiązkami. Nie wystarcza pozostawienie „placeholdera”. Wymagana jest aktualna negatywna recenzja planu oraz brak wykonanego efektu zapisu. Rodzaj błędnej hipotezy może zostać skorygowany; zamienniki zachowują tożsamość rezultatu; przy scalaniu dowodów zachowane są wymagane kryteria operatora.

Cała propozycja jest sprawdzana atomowo: identyfikatory, rodzaje, zakresy rezultatów, zależności, cykle i kryteria. Dopiero poprawny graf zostaje przyjęty. Zależności do scalonych wierszy przechodzą na wskazane zamienniki. Historia zachowuje pełne poprzednie wiersze, poprawki, mapowanie zastąpień i zmiany krawędzi. Identyfikator wycofanego wiersza nie może zostać użyty ponownie.

Nowy hash planu wymaga nowej osobnej recenzji. Zmiana wiersza lub zależności unieważnia powiązane stare dowody. Poprawka planu nie daje uprawnienia do zapisu źródeł i nie jest dowodem ukończenia zadania.

## Pojemność i transport

Prompty nadal są LPCL/1.2. Pełne polecenie, kryteria operatora i literalny kontekst pozostają zachowane. Wspólne typy portu nie są powtarzane dla każdej gałęzi poprawki; identyczna tożsamość rezultatu jest przekazywana raz jako jawna wartość domyślna kolumny. Długie opisy mają jawne indeksy do odczytu, a wybrana strona źródła pozostaje literalna.

Odtworzenie dokładnego planu i negatywnej recenzji z ostatniej awarii mieści się w 6956 znakach rzeczywistego skompilowanego transportu przy limicie 7000. To pomiar przed wysłaniem; wyniki prób rzeczywistych modeli są raportowane osobno. Większe wejście nadal może wymagać odczytów lub obsługi w LOCAL. Limity kontekstu, wyjścia, kroków, wywołań i czasu nie zostały podniesione.

Ogólny koordynator zachowuje mały dotychczasowy podzbiór portu `goal.revise`. Rozszerzona korekta korzysta z osobnej roli i wiązania, zamiast obciążać każdą zwykłą decyzję dodatkowym schematem. Pełny port właściciela pozostaje dostępny przez katalog.

## Cykl życia wejścia między rolami

Poprzednio ostatni odczyt źródła był automatycznie dodawany do każdego kolejnego wywołania LOCAL, nawet po konstrukcji nowego kandydata. Projektant sprawdzeń otrzymywał więc stare źródło jako pozornie świeżo wybrane wejście. Odczyt pozostaje teraz literalny w odpowiedzi na jego wybór i przy korekcie błędu reprezentacji. Kolejna operacja zmienia fazę pracy: historyczna strona pozostaje w archiwum i pod dokładnym adresem do odczytu, lecz nie jest automatycznie wstrzykiwana do następnej roli. Nowy jawny odczyt ponownie dostarcza pełną stronę. Nie zakłada się pamięci modelu.

Widok projektanta sprawdzeń zachowuje pełny cel, kontekst operatora, kryteria i dokładne wiązania generowanego portu. Usuwa metadane workera, gdy ten nie jest operacją danej roli; długie automatyczne podglądy źródeł przedstawia jako jawne indeksy. Krótkie kompletne źródła oraz rzeczywiście wybrana strona są zachowane. Powtórzone długie wyliczenia portów odsyłają do tego samego pełnego zakresu w `verification_focus`; gramatyka i walidacja pozostają niezmienione.

Odtworzenie rzeczywistego wejścia projektanta sprawdzeń na tym samym tokenizerze i kontekście 8192 zmniejszyło wejście z 7815 do 5623 tokenów, pozostawiając 2505 tokenów wyjścia przy żądanych 3072 i rezerwie 64. To pomiar przed inferencją, a nie dowód jakości odpowiedzi. Wyniki pełnych prób są osobno w raporcie.
