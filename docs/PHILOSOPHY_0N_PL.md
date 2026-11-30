# 0!n — od geometrii reprezentacji do sprawdzalnej ewolucji architektury

Analiza całego załącznika `Wklejony Markdown(20261016-085819).md`, 16 października 2026. Dokument porządkuje filozofię projektu oraz jej konsekwencje dla rozwijanego Studio R4. Nowe wymagania stanowią założenia dodane w tej sesji; nie nadają wcześniejszym implementacjom niewykazanych możliwości.

Główna myśl tekstu jest precyzyjna: system ma zachowywać znaczenie i sprawdzone własności podczas zmiany swojej organizacji. Wielościan zapewnia wspólny interfejs opisu, semantyka określa problem, kombinatoryka tworzy warianty, a doświadczenie ogranicza wybór kolejnych generacji. Wartością takiej architektury jest możliwość odtworzenia, dlaczego konkretna zmiana powstała, na jakich przesłankach się opiera i co rzeczywiście wykazał jej odbiór.

To projekt mechanizmu wytwarzania architektury. Nazwanie go „architekturą myślenia” jest użyteczną interpretacją organizacji wiedzy i decyzji; samo określenie nie dowodzi ogólnej inteligencji, dostępu do przestrzeni latentnej modelu ani autonomicznego odkrywania praw.

## Dziesięć aksjomatów projektowych

1. **Tożsamość przeżywa zmianę widoku.** Artefakt posiada stabilny identyfikator, wersję i pochodzenie. Scena 3D, drzewo Git, graf znaczeń i plan procesu są jego projekcjami. Przesunięcie bryły, otwarcie wnętrza lub zmiana filtra nie tworzy nowego artefaktu i nie przepisuje jego źródła.

2. **Relacja ma treść, a nie tylko linię.** Połączenie opisuje końce, predykat, kierunek, zakres, modalność, polaryzację, kontrakt i dowody. „A może wymagać B” nie może podczas importu zamienić się w bezwarunkowe „A wymaga B” ani w gotowy kanał danych.

3. **Współrzędne pozostają rozdzielne.** Położenie XYZ, zawieranie, poziom abstrakcji, miejsce w Git, native layer, horyzont czasu i stan dowodowy są różnymi parametrami. Ewentualne powiązanie musi mieć jawną funkcję, jednostkę i metodę. Wizualna bliskość nie ustala podobieństwa ani authority.

4. **Znaczenie poprzedza eksplorację wariantów.** Cel, kontekst, ograniczenia i pytania definiują istotny podzbiór przestrzeni możliwości. Model może proponować interpretacje, lecz przekazuje je jako typowane kandydatury z niepewnością. Nierozpoznany sens pozostaje UNKNOWN; nie jest uzupełniany pozornie pewnym połączeniem.

5. **Kombinatoryka jest ograniczona kontraktami.** Warianty powstają z dopuszczalnych ról, portów, parametrów i kompozycji. Zgodność typów, jednostek, rewizji i granic odrzuca część kombinacji przed kosztownym eksperymentem. Sześć ścian podstawowych i osiem funkcjonalnych nie ogranicza liczby kafli ani możliwych implementacji.

6. **Selekcja jest jawna i odtwarzalna.** Wynik zależy od przypiętych wejść, kryteriów, priorytetów i reguł rozstrzygania. UNKNOWN ważniejszego wariantu może zatrzymać wybór. Deterministyczny selektor nie powinien być opisywany jako statystycznie optymalny bez odpowiedniego modelu i pomiaru.

7. **Generacja ma granice.** W obrębie generacji obowiązuje skończony graf zależności. Sprzężenie zwrotne tworzy następną, identyfikowalną generację, z budżetem i warunkiem zakończenia. Porażki oraz odrzucone warianty pozostają w historii zamiast znikać po wybraniu ostatniego kandydata.

8. **Hipoteza potrzebuje falsyfikatora.** Każda istotna teza określa obserwację, która mogłaby ją podważyć, oraz zakres zastosowania. Kilka zgodnych projekcji jednego dowodu nie tworzy niezależnych potwierdzeń. Wynik symulacji i rzeczywista obserwacja otrzymują odrębne klasy pochodzenia.

9. **Formalizacja tworzy wersjonowane zobowiązanie.** Sprawdzona własność może zostać kontraktem i testem regresyjnym dla określonej rodziny przypadków. To pozwala wymieniać implementacje. Nowy kontrprzykład wymaga analizy zakresu lub migracji; nie uzasadnia usuwania wcześniejszych wyników ani ogłoszenia uniwersalnego prawa.

10. **Materialny efekt przechodzi przez niezależnego brokera.** Core opisuje i waliduje operację, broker wiąże providera, a provider wykonuje dokładny plan w określonym zakresie. GUI jest klientem. Metadane 9D, geometryczna rola i pozytywny wynik kompilacji nie nadają prawa do dowolnej zmiany kodu.

## Pełna pętla i jej obecne oparcie w R4

| Przejście | Znaczenie | Oparcie w kodzie i granica dowodu |
|---|---|---|
| Semantyka → problem | Ustalenie celu, hipotez, luk i źródeł | `knowledge.py`, `architecture.py`, `repositories.py`: opisy i źródłowe odniesienia; pełny natywny Semantic Cloud nie jest automatycznie związany z modelem. |
| Problem → kombinacje | Tworzenie dopuszczalnych konfiguracji | `model.py`, `topology.py`, `knowledge.py`: edycja i ograniczone transformacje; brak dowodu kompletnego przeszukiwania wszystkich architektur. |
| Kombinacje → selekcja | Porównanie według jawnych warunków | `evolution.py`: deterministyczna symulacja bramek, mutacji i generacji; nie rzeczywista inferencja ani uniwersalny optymalizator. |
| Selekcja → falsyfikacja | Próba wykazania błędu kandydata | Walidatory, testy i ślady negatywne: potwierdzają konkretne przypadki, nie niezależną ocenę dowolnej hipotezy. |
| Falsyfikacja → formalizacja | Utrwalenie ograniczenia i kontraktu | `lpcl.py`: rzeczywista przypięta kompilacja LPCL do IR i kontraktów faz. Kompilacja pozostaje nieefektowa i runtime jest UNBOUND. |
| Formalizacja → materializacja | Zapis nowych bajtów według planu | `routing_broker.py` oraz `studio_broker.py`: delegacja i rzeczywisty zapis UTF-8 w zarządzanym sandboxie, z digestem i generacją. |
| Materializacja → readback | Porównanie rezultatu z oczekiwaniem | Provider odczytuje pliki i zapisuje receipt. To lokalna obserwacja; nie niezależny odbiór wdrożenia federacji. |
| Readback → nowa generacja | Włączenie wyniku i kontrprzykładu do następnej próby | Magazyny rewizji, opisy, archiwalne runs i feedback zapewniają elementy obiegu. Pełna automatyczna pętla SHD–SemanticScaffoldIR–fabryka–federacja pozostaje zadaniem integracyjnym. |

Istnienie wszystkich elementów nie dowodzi, że dowolna ścieżka pomiędzy nimi została wykonana. Odbiór całej pętli powinien powiązać jeden cel, source vector, kandydaturę, wynik falsyfikatora, kontrakt, dokładny plan, receipt i rzeczywisty readback. Następna generacja musi wskazywać poprzednika i przyczynę zmiany. Sam przyrost numeru wersji nie spełnia tego warunku.

## Gdy system chce zmienić własne kryteria sukcesu

Najważniejsze ryzyko samoewolucji dotyczy selektora, walidatora i falsyfikatora. Kandydat mógłby „poprawić” wynik przez osłabienie testu albo zmianę metryki, zamiast rozwiązania problemu. Taka zmiana dotyka reguł oceny kolejnych zmian i wymaga osobnego opisu.

Założenie dla kolejnego przyrostu: każdy eksperyment przypina wersje kryteriów przed wygenerowaniem kandydata. Modyfikacja kryteriów jest osobnym artefaktem z uzasadnieniem, kontrprzykładami, porównaniem starej i nowej oceny oraz granicą migracji. Dotychczasowy wynik pozostaje oceniony według pierwotnej wersji; nowa ocena nie nadpisuje historii. Budujący kandydat nie awansuje sam swojego raportu do niezależnego potwierdzenia. Rozdzielenie ról logicznych również nie dowodzi niezależności fizycznej lub dowodowej.

R4 przechowuje piny, rewizje i ślady potrzebne do takiej kontroli. Nie należy jeszcze deklarować kompletnego mechanizmu zarządzania ewolucją własnych kryteriów. Jest to jawne wymaganie wynikające z obecnej analizy filozofii.

## Niezależność i znaczenie geometrii

Niezależny broker oznacza, że ten sam kontrakt może zostać wywołany przez CLI, test, proces lub Studio. `core_api.py` generuje adresowalną powierzchnię modelu; `routing_broker.py` może działać w osobnym procesie. Jawny binding do providera, typowany port, przypięty rejestr i bramka kontrolują konkretne wywołanie. Provider plików zachowuje własną granicę sandboxu. Nie jest to drugi globalny PDP ani przejęcie schedulera ai_platform.

Geometria pełni funkcję stabilnej gramatyki interfejsu: pozwala rozpoznać rolę ściany, zajrzeć do kompozycji i porównać relacje. Jej operacyjne znaczenie wynika z kontraktu danych. Zmiana wyglądu bez zmiany kontraktu pozostaje zmianą widoku; zmiana reguły portu jest zmianą modelu, nawet gdy bryła wygląda identycznie.

Odnośniki `l.facebook.com/l.php?...` otaczające nazwy plików w załączniku są pozostałością formatowania tekstu. Nie stanowią adresów źródeł repozytorium ani provenance kodu. Nie były otwierane. Weryfikowalne odniesienie do implementacji wymaga repozytorium, commita, ścieżki i hasha rzeczywistych bajtów.
