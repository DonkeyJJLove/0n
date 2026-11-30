# R64 — warstwa opisu i kompas abstraktu

## Potwierdzony problem i hipoteza

R63 `renderer.js::drawLabels` umieszcza etykietę pod bryłą. Odrzuca część
etykiet kolidujących z wcześniejszym opisem, ale nie sprawdza zakrywania
brył ani kontrolek. Zrzut operatora pokazuje wydłużony zbiór symboli,
którego opisy nakładają się na strukturę. To obserwacja objawu; nie jest
próbą pomiaru szybkości czytania ani dowodem ograniczenia modelu AI.

Hipoteza projektowa: opis jako osobna warstwa odniesień, z automatycznym
rozmieszczeniem, ograniczoną pojemnością i pełnym katalogiem, zmniejszy
kolizje wizualne bez zmiany tożsamości lub semantyki obiektu.

Falsyfikatorem jest zakrycie chronionej bryły/kontrolki, opis spoza ekranu,
błędny wybór po kliknięciu, zmiana rewizji lub modelowych współrzędnych
przy przełączeniu perspektywy albo nieakceptowalny koszt układania.

## Granice obiektów

1. Artefakt pozostaje obiektem modelu o rzeczywistym ID i rewizji.
2. Jego nazwa i opis są danymi źródłowymi, a nie nową interpretacją modelu.
3. Legenda jest nietrwałym obiektem widoku `lion.scene-annotations/v1`.
   Zachowuje ID, rewizję, zakres projektu i wskazanie do źródłowego obiektu.
4. Linia `VIEW_ANNOTATION_REFERENCE` jest technicznym odnośnikiem opisu.
   Nie trafia do `project.relations`, historii misji ani dowodów wykonania.

Odniesienia opisów są cienkie, kropkowane, zakończone punktem, bez strzałki.
Rzeczywiste relacje zachowują swój identyfikator, kierunek i istniejący
protokół wybierania. Linie drzewa wynikają z jawnego `parent_id`.

Ważność legend wynika z wyboru operatora, wskazania kursorem i końców
wybranej relacji. Pozostałe opisy mają deterministyczny porządek. Układ
nie nadaje oceny epistemicznej, podobieństwa lub pewności na podstawie
odległości na ekranie.

## Cztery perspektywy tego samego zakresu

- **Przestrzeń**: geometria i zapisane położenia artefaktów; istniejące
  narzędzia edycji modelu zachowują swoich właścicieli i historię cofania.
- **Struktura**: diagram lasu z zadeklarowanych powiązań `parent_id`
  dostępnych w bieżącym wycinku. Brakujący rodzic nie jest wymyślany.
- **Relacje**: koncentryczna mapa połączeń od jawnie wybranego centrum.
  Liczba krawędzi oznacza topologiczne sąsiedztwo, nie odległość semantyczną.
  Obiekty niepołączone pozostają oznaczonymi rozłącznymi składnikami.
- **Plansza**: regularny przegląd widocznych obiektów, uporządkowany po ID.
  Położenie na planszy nie jest właściwością modelowanego artefaktu.

Trzy diagramy używają osobnej mapy pozycji w pamięci renderera. Gesty i pola
transformacji sceny są w nich zablokowane. Powrót do Przestrzeni odsłania
oryginalną geometrię. Formularze modelu pozostają jawnymi narzędziami
edycji rzeczywistych danych. Perspektywy nie dociągają niewczytanych wnętrz
i nie zastępują historycznego kontekstu bieżącym projektem.

## Kompas i legenda

Kompas po lewej łączy cztery istniejące kierunki pracy: zakres nadrzędny,
źródło, relacje oraz wnętrze. Środek dopasowuje bieżący zakres. To mapa
działań, nie układ fizycznych osi semantyki. Osobne przyciski przełączają
perspektywy i odsłaniają pełny Nawigator 3D.

Legendy zajmują wolne miejsca na obrzeżach sceny. Układ chroni rzeczywiste
kontrolki, tytuł i rzuty brył; licznik podaje liczbę widocznych opisów.
Stronicowanie utrzymuje zaznaczony obiekt. Katalog umożliwia przeszukanie
wszystkich obiektów bieżącego wycinka, również niewidocznych na stronie
legend. Brak miejsca powoduje jawne pominięcie opisu; nie nakłada go na
inną kontrolkę. Nazwa/treść są tekstem, bez wykonywania HTML z artefaktu.

## Protokół weryfikacji

Porównanie R63/R64 używa tej samej kontrolowanej kompozycji, ID, rewizji,
pozycji i zbioru relacji. Osobno rejestruje rzeczywisty viewport i kamerę.
Wyniki mierzą:

- kolizje opis–opis i opis–chroniony obszar;
- etykiety poza ekranem, widoczne/pozostałe nazwy i dostępność katalogu;
- ciągłość ID/rewizji oraz bajtową niezmienność projektu po zmianie widoku;
- deterministyczność i koszt układania przy 38 oraz 800 obiektach;
- rzeczywistą obsługę wskaźnika, klawiatury, rozmiaru, Manual i Ctrl+U.

Kod geometrii jest deterministyczny; układ nie jest symulacją fizyczną.
Nazwy wybierają bliższy brzeg w granicach jego pojemności. Programowanie
dynamiczne dobiera uporządkowany podzbiór wolnych miejsc na danym brzegu,
minimalizując sumę przesunięć i zachowując pionową kolejność kotwic.
Usuwa to inwersje zachłannego przydziału; nie dowodzi optimum dla całej sceny.
Przecięcia linii odniesienia są mierzone, ale nie ma deklaracji globalnego
optimum. Szybkość czytania i użyteczność poznawcza wymagają testu operatora.
Nie przeprowadzamy na tej podstawie inferencji o jakości wnioskowania AI.

Właściciele: `scene-clarity.js`, `scene-clarity-geometry.js`,
`scene-clarity.css`, istniejący `renderer.js` i `scene-controls.js`.
Nowe powierzchnie UI są jawnie zagnieżdżone w katalogu komponentów.
