# R16.9.10 — kontrakt odczytu odpowiedzi planującej

Przedmiotem poprawki jest rzeczywista odpowiedź planująca odrzucona jako `PORT_EXTRA: fleet_plan.worker_tasks/0.order`. Nie był to brak odpowiedzi SaaS. Kontrakt zadania wymaga `source_requirements` obok `order`. Zarys LOCAL zawierał niezależny błąd semantyczny `CAPABILITY.destination` oraz propozycję pliku logu. Te hipotezy zachowano jako niewykonywalny materiał dla planującego modelu; nie były przyjętym planem.

Nowo przygotowany program wiąże wersję dekodera i jego pełny kontrakt przed jawnym startem. Surowa odpowiedź i surowy plan pozostają dowodem. Osobny plan efektywny przechodzi dotychczasową walidację schematu, tożsamości, zależności zadań, źródeł, możliwości wykonawcy i wejścia workera. Różnice otrzymują pokwitowanie z digestami obu planów oraz opisem każdej dozwolonej transformacji.

Dozwolone są wyłącznie następujące rozstrzygnięcia:

- `order.source_requirements` może zostać odczytane jako zadeklarowane `task.source_requirements`. Jeżeli istnieją oba pola, ich kanoniczne wartości muszą być identyczne; różnica jest konfliktem. Pozostałe nieznane pola pozostają błędami kontraktu.
- Zakres może obejmować jedyną pustą linię edytora po końcowym CR lub LF. Wymaga to pełnej treści pliku zgodnej z przypiętym SHA, dowodu kompletności oraz końca zakresu równego liczbie fizycznych linii plus jeden. Początek musi obejmować rzeczywistą linię pliku. Odczyt usuwa jedynie granicę o zerowej liczbie bajtów; wybrane bajty przed i po muszą mieć identyczne SHA. Dalsze przekroczenie EOF, brak końcowego znaku nowej linii, niepełne źródło lub niezgodny hash nie podlegają tej regule.

Nie następuje ogólne przycinanie zakresów, usuwanie wymagań, łączenie sprzecznych list ani dopisywanie możliwości wykonawcy. Powód wymagania i pozostałe wartości pozostają niezmienione. Błędny zakres pełnego pliku otrzymuje dokładną diagnozę współrzędnych; nie jest przedstawiany jako potrzeba ponownego dodania tego samego źródła.

Przyjęcie planu ma osobny zapis w obserwacji fazy `SAAS_PLAN`: digest efektywnego planu, SHA surowej odpowiedzi i digest pokwitowania dekodera. Przed dalszą pracą aplikacja ponownie oblicza pokwitowanie, porównuje je z tym zapisem oraz sprawdza zgodność specyfikacji każdego zadania z przyjętym planem. Usunięcie dowodów, podmiana zadania lub zastąpienie całego zestawu wzajemnie zgodnych danych innym planem pozostają blokadą. Samo przeliczenie hashy w bieżącym widoku misji nie zastępuje wcześniejszej obserwacji właściciela fazy.

Reguły dekodowania są częścią nowego programu LPCL/1.2. Stare dopuszczone programy zachowują własne kontrakty. Odczyt wyniku, render panelu i instalacja aktualizacji nie uruchamiają inferencji. Zmiana kontraktu nie dostarcza dodatkowej wysyłki SaaS, dodatkowych prób workera, większych limitów ani prawa zapisu.

Interfejs oznacza zarys LOCAL jako hipotezę i rozdziela go od bieżącego planu SaaS. `studio_launch.log` w zarysie pozostaje propozycją LOCAL, dopóki przyjęty plan i jego sprawdzone możliwości nie dopuszczają takiego rezultatu. W badanej odpowiedzi SaaS wybrał STDOUT oraz istniejący rejestrowany kontrakt sprawdzeń.

Kwalifikacja w raporcie dotyczy wyliczonych testów i kontrolowanego przebiegu. Nie dowodzi dowolności zadań ani poprawności pracy wielu instancji na wspólnej bazie SQLite. Wcześniejszy błąd eksperymentu z czterema procesami pozostaje otwartym ograniczeniem; sekwencyjne testy nie zamykają tego zagadnienia.

Świeża instrukcja planowania zawiera pełny układ pól przy krótszych opisach i przykładzie. Obejmuje to strategię `DECOMPOSE_REQUIRED_CONTEXT` i maksymalny 100-znakowy identyfikator misji. Limit SaaS 7000 znaków pozostaje bez zmian; stare snapshoty instrukcji zachowują własne bajty.
