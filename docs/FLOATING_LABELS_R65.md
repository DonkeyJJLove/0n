# R65 — nazwy w wolnej przestrzeni sceny

## Diagnoza i zmiana koncepcji

R64 oddzieliło opisy od brył, ale `legendGeometry` i `packLegends` używały
wyłącznie bocznych szyn. Nawigator zmieniał dostępną szynę; ograniczenie
do trzech nazw w małym obszarze i duże karty pogłębiały anonimowość sceny.
To ograniczenie implementacji, nie dowód braku miejsca w całym rzucie.
`renderer.js::drawHud` umieszczało adres wskazywanej ściany w prawym
górnym narożniku, niezależnie od rzeczywistego położenia Nawigatora.
`scene-controls.js` dublowało kierunek nadrzędny kompasu przez „Wyżej”.

R65 zastępuje szyny układem kandydatów w całym wolnym obszarze. Krótkie
nazwy są domyślne; wybrany lub wskazany na bryle obiekt otrzymuje także
opis. Kompas i Nawigator są domyślnie widoczne, sterowane niezależnie.
Nie ma obowiązku wyłączania nazw ani listy, aby użyć manipulatora.

## Obiekt, etykieta i odniesienie

Źródłem pozostają rzeczywisty artefakt, ID, projekt i rewizje. Nazwa/treść
nie są nowym wnioskiem AI. `lion.scene-annotations/v2` jest efemeryczną
projekcją widoku; jej techniczne `VIEW_ANNOTATION_REFERENCE` nie trafia do
relacji modelu, celu misji, dowodów ani historii wykonania. Aktywacja karty
sprawdza ID/rewizję artefaktu oraz ID/rewizję projektu. Katalog odświeża
także rewizję projektu, gdy zawartość jego obiektów pozostaje identyczna.

## Skończony algorytm

1. Renderer przekazuje rzut, obrys prostokątny bryły, wybrane końce relacji
   i rzeczywiste granice uchwytów transformacji oraz podpisów relacji.
2. Kontroler mierzy tekst i rzeczywiste prostokąty kompasu, Nawigatora,
   tytułu i kontrolek. Wąskie nazwy zastępują jednakowej wielkości karty.
3. Indeks przestrzenny chroni bryły, kontrolki i już przydzielone nazwy.
4. Kandydaci otaczają kotwicę w wielu kierunkach i odległościach. Poprzedni
   offset jest preferowany. Ruch kamery nie obraca pisma; etykieta pozostaje
   pozioma w płaszczyźnie ekranu i podąża za rzucanym obiektem.
   Zmiana perspektywy zeruje offsety poprzedniej reprezentacji. Kompaktowe
   nazwy używają 23 px wysokości i mogą zajmować przerwy między rzędami.
5. Gdy lokalne pozycje nie wystarczają, skończona próbka wolnych miejsc
   obejmuje całą ramę. Wspólna pamięć kandydatów o tych samych wymiarach
   eliminuje powtarzanie pełnego skanowania dla każdej nazwy.
6. Zaznaczenie ma pierwszeństwo. Najechana karta zachowuje bezpieczny cel
   kliknięcia; samo jej wskazanie nie wymusza powiększenia pod kursorem.
   Gdy pełny opis nie mieści się, algorytm próbuje zachować samą nazwę.
7. Lider biegnie od obrysu bryły do obrysu opisu. Rozpatruje prostą i dwa
   warianty łamane; koszt karze przejście przez obszary chronione i inne
   odniesienia. Wynik zawiera pozostałe przecięcia i nie deklaruje optimum.

Brak znalezionego kandydata nie dowodzi matematycznej niemożliwości.
`NO_NON_OCCLUDING_CANDIDATE` zachowuje ID i jest jawnie raportowane.
Katalog obejmuje cały załadowany zakres; nie ma arbitralnego limitu trzech
lub 24 nazw ani stron obowiązujących niezależnie od wolnej przestrzeni.
Przy skończonej powierzchni i minimalnym rozmiarze pisma nie można obiecać
jednoczesnego pokazania dowolnej liczby nazw. Żaden opis nie staje się
fikcyjną tożsamością zastępującą niewczytany artefakt.

## Informacje i manipulatory

Stały pas pod canvas przechowuje bieżące zaznaczenie i rewizję oraz osobno
opis wskazania. Nie jest przyklejony do prawego narożnika renderera.
Przycisk celu przybliża to samo zaznaczenie. „Wyżej” usunięto z Nawigatora;
kierunek nadrzędny pozostaje u istniejącego właściciela kompasu.

Oba manipulatory mogą być otwarte razem. Przesunięcie Nawigatora zmienia
chroniony prostokąt etykiet bez zmiany modelu lub celu misji. Rozwinięcie
narzędzi i uchwyty transformacji również chronią własny obszar. Cztery
perspektywy R64 zachowują reguły tożsamości i oddzielne pozycje diagramów.
Samodzielne renderery procesu zachowują dotychczasowy protokół HUD.

## Kryteria i ograniczenia weryfikacji

Testujemy pokrycie nazwami równolegle z zerowymi kolizjami. Pusty układ
nie zalicza pokrycia. Kontrole obejmują gęsty zbiór, przestrzeń między
kontrolkami, ruch kotwic/kamery, przesuwany Nawigator, realne uchwyty,
stabilność kliknięcia, stare odwołania, Manual, małe okna i powrót z pełnego
ekranu. Negatywny przypadek zasłania całą powierzchnię kontrolką i wymaga
jawnego zachowania wszystkich pominiętych ID.

Koszt układania mierzymy osobno od rysowania i użyteczności człowieka.
Badanie 800 rzutowanych brył jest próbą kosztu i przeciążenia, nie obietnicą
800 jednocześnie czytelnych nazw lub płynności 60 klatek/s. Rzeczywiste
przecięcia liderów i pominięcia pozostają w raporcie. Nie wykonujemy nowej
inferencji ani wysyłki SaaS i nie wywodzimy poprawy AI z wyglądu sceny.

Właściciele: `scene-floating-labels.js`, `scene-clarity.js`,
`scene-clarity.css`, istniejące `renderer.js` i `scene-controls.js`.
Funkcje szyn R64 pozostają kompatybilnym kodem geometrii historycznego
protokołu; główny widok R65 ich nie wywołuje.
