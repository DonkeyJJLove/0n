# Komórka holomozaikowa — fundament kandydujący R1

Status: PROPOSED_DESIGN + OFFLINE_REFERENCE_PROTOTYPE. Data: 2026-10-15.
Właściciele istniejących kontraktów LION zachowują swoje role. Dokument opisuje propozycję oraz jej ograniczony, wykonywalny model; nie stwierdza integracji z produkcją.

## 1. Założenie fundamentalne

Artefakt jest wersjonowaną jednostką tożsamości, zawartości, granicy i relacji. Jego wielościan jest przestrzenną projekcją tego opisu. Wnętrze może zawierać kolejne artefakty i połączenia, a na zewnątrz całość ujawnia wybrane porty przez własny kontrakt. Ten sam format opisuje dokument, dane, kod, model, proces, broker, fabrykę i aplikację. Typ i profil określają, które możliwości są aktywne.

Najważniejsza reguła: **całość powstaje przez jawne relacje między częściami; położenie brył pokazuje te relacje**. Połączenie pozostaje jednoznaczne bez renderowania. Porty nie zmieniają adresu przy obrocie figury. Przekształcenie widoku nie zmienia kontraktu ani uprawnień.

Minimalny model pojęciowy A = (tożsamość, rewizja, kontrakty, fasety, porty, wnętrze, granica, relacje, pochodzenie, stan instancji). To kategorie opisu, a nie jedenaście obowiązkowych procesów wewnątrz każdego dokumentu. Pusta faseta funkcjonalna jest poprawna.

## 2. Co wnosi geometria

Pierwszy profil to **ośmiościan ścięty**: 14 ścian, w tym 6 kwadratowych i 8 sześciokątnych. Wielokąt ośmioboczny i wielościan są różnymi obiektami; tu potrzebna jest bryła 3D. Wybór 14 ścian jest konwencją do sprawdzenia na artefaktach LION, nie twierdzeniem, że wszystkie procesy mają 14 naturalnych wymiarów.

Referencyjne wierzchołki to wszystkie różne permutacje (0, ±1, ±2). Kwadraty leżą na płaszczyznach x/y/z = ±2. Sześciokąty mają płaszczyzny ±x ±y ±z = 3. Skrypt `tools/geometry_profile.py` konstruuje wielościan i sprawdza: 24 wierzchołki, 36 krawędzi, 14 ścian, każdą krawędź współdzieloną przez dokładnie dwie ściany, jednakową długość krawędzi oraz V−E+F=2. Dane wynikowe są w `specs/geometry_profile.json`.

Trzy warstwy mają różne odpowiedzialności:

| Warstwa | Zawartość | Przykład zmiany |
|---|---|---|
| Semantyka | role, typy, kontrakty, jednostki, polityki | zmiana schematu wejścia tworzy nową rewizję |
| Topologia | zawieranie, granice, sąsiedztwo, wiązania | zmiana mapowania portu zmienia kompozycję |
| Geometria | pozycja, kąty, długości, pole, skala widoku | obrót kamery nie zmienia routingu |

Rozmiar i położenie mogą nieść metainformację pod warunkiem jawnej, wersjonowanej reguły projekcji. Przykład: pole wskaźnika na ścianie pokazuje limit aktywnych połączeń. Wartość i jednostka pozostają w deskryptorze; nie odczytujemy ich z pikseli. Samo powiększenie rysunku nie powiększa budżetu.

Nie wszystkie pola ścian regularnej bryły można zmieniać niezależnie przy zachowaniu jej kształtu. Docelowy profil deformacji wymagałby walidacji płaszczyzn, wypukłości i niezanikania ścian. R1 używa stałej bryły i oddzielnych parametrów. 3D nie jest bezstratnym kodowaniem całej wielowymiarowej semantyki.

## 3. Profil faset 6 + 8

Stabilny `face_id` wyraża rolę. Pozycja jest przypisana przez profil projekcji. Kolejność serializacji nie zmienia adresu. W R1 digest serializacji zachowuje kolejność list; równoważność permutacji zbiorów wymaga osobnej normalizacji.

| Rodzaj | face_id | Odpowiedzialność |
|---|---|---|
| kwadrat | identity | identyfikator logiczny, typ, rewizja; oddzielna tożsamość instancji |
| kwadrat | contract | wersje kontraktów, schematy, zgodność |
| kwadrat | boundary | eksport wnętrza, wymagania dostępu, ograniczenia |
| kwadrat | provenance | źródła, lineage, dowody, reguły retencji |
| kwadrat | lifecycle | faza istnienia i dopuszczalne przejścia |
| kwadrat | observability | zdarzenia, pomiary, ślady i odczyt skutków |
| sześciokąt | input | dane, obserwacje, żądania przyjmowane |
| sześciokąt | output | wyniki, odpowiedzi i publikowane zdarzenia |
| sześciokąt | context | kontekst zadania, zakres i projekcja odbiorcy |
| sześciokąt | knowledge | odczyt pamięci, twierdzeń i materiału dowodowego |
| sześciokąt | cognition | hipotezy, propozycje i oceny niepewności |
| sześciokąt | composition | dzieci, składanie, podział i eksport portów |
| sześciokąt | routing | odkrywanie endpointów i pośrednictwo |
| sześciokąt | evolution | propozycje zmian, migracje, analiza wpływu |

Faseta grupuje porty. Port ma ID, kierunek, schemat, kontrakt, rolę i pojemność. Jedna faseta może mieć wiele portów, a port wiele relacji w ramach jawnego limitu. Broker nie jest ograniczony do 14 odbiorców. Relacja logiczna może łączyć oddalone bryły; styk całych ścian nie jest wymaganiem sieci.

Deskryptor R1 waliduje obecność tych 14 identyfikatorów oraz aktywność i porty. Nie implementuje pełnych payloadów każdej wymienionej odpowiedzialności. To minimalny profil do oceny podziału; przyszła zmiana ról wymaga nowej wersji i mapy migracji.

## 4. Tożsamość i mikroświaty

Należy oddzielić:

1. `artifact_id`: ciągłość logiczna obiektu.
2. `revision` i `semantic_digest`: konkretny, niezmienny opis i jego integralność.
3. `payload.ref` i `payload.bytes_sha256`: lokalizacja oraz tożsamość materialnych bajtów.
4. tożsamość uruchomienia: instancja, misja, generacja; właścicielem produkcyjnym pozostaje BeanInstance.
5. `display`: parametry widoku poza digestem semantycznym.

Zmiana znaczenia pod istniejącym `(artifact_id, revision)` jest kolizją. Nowa implementacja lub kontrakt otrzymuje nową rewizję. Zmiana lokalizatora pliku nie dowodzi zmiany logicznej tożsamości; wymaga jednak sprawdzenia konsumentów ścieżki.

Wnętrze składa się z referencji do dzieci i ich wzajemnych połączeń. Granica eksportuje konkretne porty dzieci. Publiczny port ma zgodny kierunek, schemat, rolę i kontrakt; pojemność nie może omijać ograniczenia wewnętrznego portu. Zewnętrzny konsument używa opublikowanej granicy.

Otoczenie artefaktu stanowi jego projekcja dostępnych relacji, kontraktów i kontekstu. Nie jest wymagane kopiowanie całego grafu do każdego obiektu. Współdzielony zasób jest odnośnikiem, nie duplikatem posiadania.

Zawieranie strukturalne jest acykliczne. Relacje danych i wiedzy mogą mieć cykle. Zewnętrzna powłoka kompozycji nie musi być geometryczną sumą brył dzieci: jej kształt reprezentuje nową granicę logiczną.

## 5. Połączenie jako „trzymanie się za ręce”

Połączenie posiada własne ID, typ relacji, kontrakt i dwa końce. Adres końca to `(artifact_id, revision, face_id, port_id)`. Rejestr wiąże rewizję z jej digestem; nie przełącza odnośników automatycznie na „najnowsze”. W docelowym systemie zewnętrzny source vector wiąże też odpowiednią epokę i źródło kontraktu.

Minimalna procedura:

1. Odkryj dokładne końce i ich kontrakty.
2. Sprawdź kierunek, schemat, rolę, pojemność i warunki granicy.
3. Zarejestruj zgodę obu końców na identyczne wiązanie.
4. Aktywuj relację w danej rewizji rejestru; zapisz jej pochodzenie.
5. Przy zmianie kontraktu lub rewizji ponownie sprawdź zgodność albo jawnie zamknij relację.

Prototyp sprawdza deklaracje akceptacji w pamięci. Nie są one uwierzytelnionymi podpisami ani nadaniem uprawnień. Atomowe rezerwacje, rozproszone limity, leases i odtwarzanie po awarii pozostają zadaniami istniejącego runtime.

Relacja jest pełnoprawnym, wersjonowanym rekordem. Docelowo można opakować taki rekord w ten sam deskryptor artefaktu. Dla zakończenia rekursji format podstawowy zachowuje referencje jako dane: każdy odnośnik nie musi tworzyć kolejnego żywego procesu.

## 6. Protokół

Kanoniczny `CommunicationEnvelope` zachowuje obecny zestaw pól. Typowany payload kandydujący zawiera operację, rewizję bazową, wskazania artefaktów/połączeń, wymagany kontekst i dane zmiany. Koperta wskazuje payload przez schemat, referencję i digest. To propozycja adaptera; R1 nie wysyła wiadomości przez produkcyjny broker.

Rozdzielamy trzy kontrakty:

| Kontrakt | Pytanie |
|---|---|
| koperta | kto, do kogo, w jakiej misji i łańcuchu przyczynowym, z jakimi bajtami? |
| semantyka payloadu | jaka operacja i jaka zmiana są proponowane względem jakiej bazy? |
| dostarczenie i dopuszczenie efektu | czy wiadomość dotarła, czy wolno wykonać efekt i co rzeczywiście zaszło? |

Reducer offline sprawdza duplikaty, kolizję ID z inną treścią, rewizję bazową i brak kontekstu. Odpowiedź NEEDS_CONTEXT pozostawia żądanie do ponownej oceny po uzupełnieniu kontekstu; nie wolno pomylić jej z wykonaniem operacji. Konflikt wymaga jawnej nowej propozycji lub ponownego uzgodnienia bazy. Deduplikacja w pamięci nie daje gwarancji exactly-once po restarcie.

Docelowe operacje obejmują opis, propozycję/akceptację/zamknięcie relacji, publikację obserwacji, żądanie kontekstu, propozycję rewizji, złożenie i podział. R1 implementuje ograniczony zbiór wymieniony w README i testach. Opis docelowej operacji nie oznacza jej dostępności w prototypie.

Broker zachowuje origin, correlation, causation, payload identity i klasę epistemiczną. Przekazanie propozycji przez kilka brokerów nie zamienia jej w fakt ani niezależny dowód. Router może wybrać zgodny port, lecz nie może sam rozszerzyć authority.

## 7. Determinizm i probabilistyka

Tryb obliczeń i klasa wypowiedzi stanowią osobne osie. Algorytm deterministyczny może przetwarzać niepewne dane. Model stochastyczny może zwrócić wynik, którego prosty fragment da się deterministycznie zweryfikować. Jedna liczba „pewności” nie opisuje tych różnic.

Docelowe kontrakty rozróżniają obserwację, hipotezę, prognozę, propozycję działania, wynik walidatora i odczyt skutku. Niepewność ma metodę oszacowania, zakres i kalibrację, o ile taka istnieje. Sam deklarowany confidence modelu nie jest prawdopodobieństwem poprawności.

Cykl konstrukcji: zmiana założeń → analiza wpływu → kandydat architektury → sprawdzenie ograniczeń i dowodów → plan materializacji → dopuszczenie przez istniejącego ownera → wykonanie → odczyt i archiwizacja wyniku. Po każdym etapie pozostaje wersjonowany rezultat z zależnościami. To docelowy proces; prototyp testuje walidację i wpływ, nie generuje ani nie wdraża automatycznie kodu.

Walidacja probabilistycznego zachowania wymaga zakresu danych, kryteriów, wielu prób tam gdzie to istotne, budżetu błędu oraz odtwarzalnego source vector. Zapis seedu i wersji modelu nie gwarantuje bitowej odtwarzalności zewnętrznej usługi.

## 8. Archiwizacja i ewolucja

Archiwum przechowuje niezmienne wersje i zdarzenia. Docelowy rekord łączy: kto/co, exact source vector, wejścia, generację, kontrakty, klasę epistemiczną, przyczynę, wynik i odczyt skutków. Snapshot pozwala rozpocząć odtwarzanie; kolejne zdarzenia są uporządkowane w ramach wyraźnie określonego strumienia. Nie zakładamy jednego globalnego zegara wszystkich brokerów.

R1 pokazuje łańcuch hashy. Wykrywa zmianę ogniwa względem zachowanej głowy/rekordów. Nie dowodzi autorstwa, nie zabezpiecza sam przed przeliczeniem całego łańcucha przez posiadacza pliku, nie daje trwałości zapisu i nie jest podpisem. Produkcja wymaga kotwiczenia głowy oraz właściwego magazynu i procedury odtwarzania.

„Suma abstrakcji” ma praktyczną postać: wersjonowany graf przesłanek, celów, ograniczeń i relacji. Zmiana tego grafu daje zbiór zależnych kontraktów, implementacji i twierdzeń wymagających ponownego sprawdzenia. Wynik analizy jest ImpactSet wraz z powodami, a nie poleceniem przebudowania wszystkiego.

Fabryka sama jest artefaktem. Jej generator, polityka i walidatory również mają rewizje. Powstanie kandydata nie zmienia reguł oceny trwającego przebiegu. Wymiana samych reguł oceny jest oddzielną zmianą, sprawdzaną względem wcześniej obowiązujących zasad. Iteracja ma budżet, granicę zakresu i warunek zakończenia.

## 9. Granice wniosku

Mechanizm sprawdza, czy opis jest spójny i czy zachowane są jawne relacje. Nie dowodzi semantycznej poprawności całej aplikacji. Bezstratne odtworzenie serializacji nie jest dowodem równoważności zachowania po dowolnym podziale kodu. Testy konkretnej implementacji pozostają konieczne.

Nie ustalono jeszcze, czy profil 6+8 jest najlepszą taksonomią dla wszystkich artefaktów LION. Próbą rozstrzygającą powinno być opisanie reprezentatywnych rzeczywistych rodzin: kontrakt, moduł kodu, broker, model, dowód, fabryka i kompozycja aplikacji. Jeśli role się nakładają albo ważna funkcja nie ma czytelnego portu, zmieniamy profil, zachowując model tożsamości i relacji.

Istniejący obszar architecture_projection i całość LION/evidence wymagają wąskiego dalszego odczytu przed integracją. R1 nie przenosi plików, nie zmienia ich ownerów i nie stanowi gotowego rozproszonego runtime.
