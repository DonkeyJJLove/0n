# 0!n — artefakt jako wynik odczytu i jednostka sprawdzalnej ewolucji

Stan opracowania: 16 października 2026. Dokument rozwija filozofię operatora, analizę `PHILOSOPHY_0N_PL.md` i rzeczywisty kod Studio. Oddziela działający przyrost R6 od projektu dalszej migracji. Odwołania do federacji pochodzą z załączonego, wersjonowanego pakietu wiedzy; nie oznaczają ponownego audytu jej bieżącego runtime.

## Co właściwie tworzy algorytm artefaktyzacji

Artefaktyzacja jest operacją ustanawiającą rozliczalny interfejs między obiektem a systemem. Obiektem wejściowym może być plik, funkcja, katalog, wynik badania, relacja, proces, model lub cała aplikacja. Algorytm odczytuje dostępną projekcję takiego obiektu, nadaje jej tożsamość w określonej ramie i opisuje właściwości, których rzeczywiście potrafi dowieść. Następnie udostępnia je przez wspólną gramatykę artefaktu. Nie wymaga, aby wszystkie obiekty miały identyczne wnętrze.

Zdanie „nie istnieje stały zapis, istnieje stały odczyt” można technicznie rozumieć jako pierwszeństwo reguł interpretacji przed konkretnym nośnikiem. Plik Python, dokument i odpowiedź providera pozostają różnymi nośnikami. System rozpoznaje je przez stabilny protokół odczytu i wytwarza porównywalne deskryptory. Zmiana formatu pliku nie musi zmieniać roli obiektu, a zmiana roli wymaga nowej interpretacji nawet wtedy, gdy jego bajty pozostały identyczne.

Sam odczyt również ma wersję. Jego wynik zależy od adaptera, profilu, założeń, źródła i dostępnego kontekstu. Utrzymujemy stabilne zobowiązanie: te same jawne wejścia oraz te same reguły dają ten sam wynik. Aktualizacja reguł nie może po cichu przepisać historii. W przeciwnym razie system uznałby, że zmienił się świat, chociaż zmieniła się jedynie jego metoda opisu.

Zapis jest nadal potrzebny do pochodzenia, wersjonowania, ponownego wykonania i porównania. Utrwalamy obserwację, wersję czytnika, wynik, decyzję oraz odczyt efektu. Trwałe reguły odczytu i niezmienne świadectwa wcześniejszych odczytów uzupełniają się. Bez tych świadectw nie da się ustalić, czy kolejna generacja poprawiła program, czy tylko zmieniła interpretację poprzedniego wyniku.

## Minimalna ontologia: obiekt, obserwacja, artefakt, relacja

Warto rozdzielić sześć bytów. Obiekt istnieje poza aktualnym opisem; obserwacja przedstawia określony dostęp do niego. Deskryptor wiąże odczytane cechy ze źródłem i profilem. Artefakt jest adresowalną jednostką współpracy z tożsamością, rewizją i kontraktami. Instancja runtime jest konkretnym wykonawcą w czasie. Projekcja przedstawia wybrany fragment tego modelu w scenie, drzewie, tabeli lub panelu procesu.

Formalny zapis pomaga ujawnić zależności:

```text
O = observe(adapter_version, source_ref, payload, context)
D = read(reader_profile_version, O)
A = artifactize(logical_identity, D, geometry_profile)
R = relate(A.source_port, B.target_port, contract, evidence, gate)
P = compose(A*, R*, process_contract, generation_budget)
```

Funkcje te nie są zamienne. Obserwacja funkcji w AST dowodzi obecności określonej deklaracji w odczytanym źródle. Nie dowodzi, że funkcja została wywołana, zwraca deklarowany typ albo spełnia zamierzony cel. Węzeł dokumentu potwierdza strukturę tekstu; jego treść może nadal być hipotezą. Takie różnice muszą przetrwać przejście do artefaktu.

Relacja jest równie istotna jak obiekt. Przechowuje końce, predykat, kierunek, zakres, modalność, polaryzację, kontrakt i źródła. „Moduł importuje bibliotekę” jest innym twierdzeniem niż „usługa komunikuje się z biblioteką podczas konkretnej misji”. Współwystępowanie nazw tworzy co najwyżej kandydata relacji. Rzeczywisty przepływ wymaga dodatkowego powiązania producenta, konsumenta i obserwacji.

## Czternaście ścian jako gramatyka interfejsu

Obowiązujący profil `truncated-octahedron-14` ma sześć kwadratowych ról podstawowych i osiem sześciokątnych ról funkcjonalnych. Nazwy są obecne w `lion_polyhedral/model.py` oraz `lion_studio/model.py`. Nie należy zastępować ich nowym zestawem podobnych nazw w kolejnych importerach.

| Ściana | Pytanie rozstrzygane przez opis |
|---|---|
| `identity` | Co identyfikujemy i którą rewizję odczytaliśmy? |
| `contract` | Jakie wejścia, wyniki i warunki zobowiązują ten obiekt? |
| `boundary` | Gdzie kończy się jego odpowiedzialność i zakres działania? |
| `provenance` | Z jakiego źródła pochodzi opis i jak powstał? |
| `lifecycle` | W jakim stanie i fazie rozwoju znajduje się obiekt? |
| `observability` | Jak można sprawdzić jego działanie i rezultat? |
| `input` | Co może przyjąć przez określony port? |
| `output` | Co może przekazać przez określony port? |
| `context` | Jakie założenia i otoczenie ograniczają interpretację? |
| `knowledge` | Jakie informacje i świadectwa są z nim związane? |
| `cognition` | Jaką analizę lub propozycję może wytworzyć? |
| `composition` | Jakie części zawiera i jakie interfejsy deleguje? |
| `routing` | Jak adresujemy do niego komunikat i wiążemy wykonawcę? |
| `evolution` | Jak dopuszcza zmianę, porównanie i następną generację? |

Czternaście ról nie oznacza czternastu dowolnie wymiennych funkcji ani obowiązku aktywowania każdej funkcji w każdym obiekcie. Ściana jest miejscem kontraktowym. Na ścianie może istnieć wiele kafli, a kafel może posiadać wiele portów. Dokument badawczy i worker mogą mieć tę samą gramatykę opisu, zachowując zupełnie inne zdolności i granice.

Kształt nie tworzy uprawnień. Wykonawcze znaczenie kafla wynika z jawnego typu portu, kontraktu i bindingu do providera. `core_api.compile_registry` generuje adresy z modelu. Port pozbawiony właściwego bindingu pozostaje opisem. Ośmiościan ścięty daje wspólny język organizacji; nie zastępuje kontroli typów, jakości źródeł ani rzeczywistego routingu.

## Metaparametryzacja jako kontrolowana interpretacja

Pierwszy etap ustala dostępny nośnik i zakres odczytu. Adapter pliku odczytuje konkretne bajty oraz lokalizator. Adapter AST odczytuje składnię bez importowania modułu. Adapter dokumentu wydobywa sekcje i jawne odnośniki. Adapter providera przyjmuje wynik związany z rzeczywistym requestem. Dla nieobsługiwanego obiektu czytnik powinien zwrócić rozpoznawalny brak obsługi zamiast próbować wywoływać jego metody lub dowolnie introspektować wnętrze.

Drugi etap przypisuje cechy do parametrów struktury. Część przypisań jest obserwacją: obecność symbolu, treść deklaracji, hash źródła. Część jest interpretacją reguły: rozpoznana rola funkcji. Część pozostaje deklaracją autora: zamierzony cel, jednostka, warunek użytkowy. System zachowuje podstawę każdego przypisania. Jednolity deskryptor nie powinien usuwać różnicy między tymi klasami.

Trzeci etap nadaje stan epistemiczny. Brak informacji nie jest wartością zerową, pustym sukcesem ani zaprzeczeniem. Bramki Studio operują stanami TRUE, FALSE i UNKNOWN. Przykładowo brak testu typu wyjściowego może pozostawić kompatybilność UNKNOWN; ujemny wynik przeprowadzonego testu daje FALSE dla badanego warunku. Ta różnica wpływa na dalszą kompozycję oraz wybór eksperymentu.

Prawdopodobna interpretacja modelu zostaje hipotezą z pochodzeniem i warunkiem falsyfikacji. Walidator może potwierdzić jej format, ale nie prawdziwość. Dopiero odpowiedni test lub obserwacja dostarcza osobnego świadectwa. Wynik może wspierać hipotezę w konkretnym zakresie; nie zmienia automatycznie każdej podobnej hipotezy w fakt. Zgodność kilku modeli korzystających z jednego źródła nie zwiększa liczby niezależnych obserwacji.

## Dziewięć osi komunikacji i czternaście ról obiektu

Profil geometrii i payload 9D odpowiadają na różne pytania. Czternaście ścian organizuje interfejs jednostki. Osie `T,S,R,E,I,F,A,P,D` organizują jawną projekcję semantyczną konkretnego komunikatu lub operacji. Nie ma powodu wymuszać odwzorowania jeden do jednego między tymi zbiorami. Komunikat może dotyczyć kilku ról artefaktu, zachowując ten sam schemat osi.

Warstwa czytnika wiąże metaparametry z ich źródłami. Warstwa CoreAPI ustala adres oraz kontrakt operacji. Broker ustala rzeczywistego providera i zapisuje przebieg routingu. Wykonawca odpowiada za własną granicę efektu, a receipt umożliwia powiązanie wyniku z żądaniem. Dzięki temu można przejść od sensu propozycji do konkretnego skutku, nie zakładając, że kolejne przejścia już zaszły.

Istniejące `semantic_frame` w brokerach są własnymi payloadami Studio. Nie stanowią automatycznie kanonicznego `CommunicationEnvelope` federacji ani dowodu dopuszczenia runtime. Wartości osi mogą być nieznane. Wypełnienie ich tekstem przez model nie podnosi stanu dowodowego komunikatu i nie rejestruje nowego wykonawcy. Przyszły adapter do kontraktu właściciela musi zachować źródłowe identyfikatory, korelację, przyczynowość i digest rzeczywiście przekazanych danych.

## Tożsamość, rewizja i miejsce w Git

Tożsamość logiczna odpowiada na pytanie „który to obiekt w danym systemie?”. Hash treści odpowiada na pytanie „które dokładnie bajty lub dane?”. Lokalizator odpowiada na pytanie „gdzie można je odnaleźć?”. Rewizja deskryptora określa wersję opisu, a wersja czytnika metodę jego uzyskania. Żadna z tych wartości nie zastępuje pozostałych.

Zmiana nazwy pliku może zachować tożsamość funkcjonalnego komponentu. Dwa pliki o identycznych bajtach mogą mieć różnych właścicieli i różne role. Ta sama ścieżka na dwóch gałęziach może wskazywać odmienne obiekty źródłowe. Dlatego źródłowe powiązanie powinno przechowywać repozytorium, commit lub jawny snapshot lokalny, ścieżkę, blob/hash oraz zakres symbolu albo linii.

Dotychczasowy `source_inventory.index_directory` tworzy identyfikatory katalogów i plików na podstawie korzenia oraz ścieżki; symbole uwzględniają także linię i nazwę kwalifikowaną. To użyteczna tożsamość projekcji indeksu, lecz sama nie zapewnia zachowania tożsamości po przeniesieniu lub zmianie numeru linii. R6 przyjmuje jawne `identity_ref` dla odczytów. Późniejsza migracja indeksu powinna uzgadniać przeniesienia z rejestrem tożsamości, zachowując aliasy i przypadki niejednoznaczne.

Automatyczna sugestia rename jest kandydatem, dopóki nie rozstrzygnie jej reguła lub właściciel. Błędne połączenie dwóch bytów niszczy historię równie skutecznie jak tworzenie nowego bytu po każdej zmianie. Relacje split, merge i supersede wymagają własnych zdarzeń migracji. Powiązania do starej rewizji pozostają odtwarzalne.

## Zawieranie, poziom, topologia i układ sceny

Projekt potrzebuje kilku równoległych przestrzeni odniesienia. Zawieranie wskazuje kompozycję obiektu i jego części. Poziom abstrakcji jest deklarowany w nazwanej ramie. Topologia opisuje relacje oraz ich sąsiedztwo. Układ XYZ służy prezentacji lub konkretnej, jawnie zdefiniowanej metryce. Drzewo katalogów i drzewo Git pokazują jeszcze inne relacje.

`topology.py` już oddziela poziom `id/rank/frame_ref` od `parent_id`, szczegółowości oraz współrzędnych. Wyższy `rank` znaczy wyższą abstrakcję wyłącznie w porównywalnej ramie. Relacje `peer`, `defines`, `realizes` i `refines` nie wynikają z przesunięcia bryły w górę ekranu. Niepełny pomiar odległości lub siły pozostaje UNKNOWN bez jednostki, znaczenia, metody i źródła.

Ta separacja umożliwia istotną własność: ten sam artefakt może być nadrzędną kompozycją dla swoich części, partnerem innego artefaktu oraz realizacją kontraktu z wyższego poziomu. Przejście do wnętrza zmienia perspektywę. Nie ustanawia nowej władzy nad komponentem i nie kasuje relacji wychodzących poza aktualnie oglądany fragment.

## Jak relacje stają się procesem

Proces powstaje wtedy, gdy relacje określają kolejność, zależności danych, warunki uruchomienia, warunki ukończenia i reakcję na brak wyniku. Sama ścieżka w grafie nie wystarcza. Potrzebne są zgodne typy, kierunki portów, jednostki, rewizje końców oraz jawne reguły przekroczenia granicy kompozycji.

`model.validate_workspace` sprawdza strukturę i deklarowane powiązania. `model.simulate_workspace` propaguje ograniczone wartości w modelu. `evolution.validate_process` i `simulate_process` porządkują etapy, rozróżniają źródła wejść i obsługują skończone generacje. `variants.compare_variants` porównuje kandydatów według przypiętych kryteriów, zachowując kontrprzykłady. Te mechanizmy są komplementarne i nie powinny być nazwane jednym ogólnym „wykonaniem”.

W praktycznej pętli Python funkcje domenowe powinny przyjmować jawne, serializowalne wartości i zwracać nowe wartości. Obserwowanie źródła, projektowanie kandydata, ocena i wykonanie efektu mają osobnych dostawców. Ułatwia to uruchomienie tego samego eksperymentu w teście, CLI i Studio, a także odtworzenie go bez interfejsu graficznego.

## Minimalny działający wzorzec w Pythonie

Poniższy przykład korzysta z publicznego API R6. Uruchom go z zainstalowanym pakietem albo z katalogu projektu przy dostępnym `src` na `PYTHONPATH`. Opisuje obiekt JSON, wytwarza artefakt i projekt oraz sprawdza wynik istniejącym walidatorem. Nie importuje badanego programu, nie wykonuje model output i nie zapisuje kodu aplikacji.

```python
from lion_studio.artifact_core import (
    observe_value, artifactize, project_from_readings,
)
from lion_studio.model import validate_workspace

# Tożsamość pochodzi od właściciela; nie jest hashem tych bajtów.
identity = "urn:lion:studio:contract:example"
value = {"purpose": "describe artifact inputs", "version": 1}

reading = observe_value(
    value,
    identity_ref=identity,
    kind="json_value",
    context={
        "name": "Kontrakt przykładowy",
        "description": "Dane deklaratywne do porównywalnego odczytu.",
    },
)
artifact = artifactize(reading)
project = project_from_readings(
    [reading], project_id="urn:lion:studio:example",
    name="Odczyt i projekcja obiektu",
)
errors = [i for i in validate_workspace(project)
          if i["severity"] == "error"]
assert not errors, errors
assert project["artifacts"][0]["id"] == artifact["id"]

# Powtórzenie z identycznymi wejściami i profilem jest odtwarzalne.
repeated = observe_value(
    value, identity_ref=identity, kind="json_value",
    context={
        "name": "Kontrakt przykładowy",
        "description": "Dane deklaratywne do porównywalnego odczytu.",
    },
)
assert reading.to_dict() == repeated.to_dict()
print(artifact["id"], len(artifact["tiles"]))
```

To mały wzorzec pierwszego przejścia, a nie cała fabryka. Następne przejścia przyjmują wynik jako przypięte dane: opis portów, relacje, proces, kandydat, kryteria, wynik testu oraz ponowny odczyt. Provider kodu otrzymuje dopiero osobny plan dokładnych zmian. Gdy czytnik nie zna zachowania obiektu, deskryptor powinien pokazać tę lukę zamiast deklarować gotowy wykonywalny kontrakt.

Drugą część można wykonać po pierwszej. Wprowadza jawny profil parametru i dwa zgodne porty. Powstaje relacja przepływu, kompilowany plan procesu oraz kandydat wynikający z propagacji wartości. Pierwsza ocena czeka na readback. Druga przyjmuje jawnie dostarczony opis odczytu; pozostaje eksperymentem danych, bez uruchomienia runtime.

```python
from copy import deepcopy
from lion_studio.artifact_core import ReadingProfile
from lion_studio.artifact_evolution import compile_process, evolve
from lion_studio.model import simulate_workspace

def profile(face, direction):
    return ReadingProfile.from_dict({
        "schema": "lion.reading-profile/v1",
        "id": "example.count." + direction, "version": "1.0",
        "geometry": "truncated-octahedron-14",
        "parameter_bindings": {
            "v": {"pointer": "/v", "type": "integer", "unit": "count"}
        },
        "ports": [{"id": "value", "face": face,
                   "direction": direction, "parameter": "v",
                   "schema_ref": "lion.example.count/v1"}],
    })

readings = [
    observe_value({"v": 2}, "urn:example:producer",
                  profile=profile("output", "out"),
                  context={"name": "Producent"}),
    observe_value({"v": 0}, "urn:example:consumer",
                  profile=profile("input", "in"),
                  context={"name": "Konsument"}),
]
flow = project_from_readings(readings, project_id="urn:example:flow")
source, target = [artifactize(r) for r in readings]

def endpoint(node, face):
    tile = next(t for t in node["tiles"] if t["face"] == face)
    return {"artifact_id": node["id"], "tile_id": tile["id"],
            "port_id": "value"}

flow["relations"] = [{
    "id": "urn:example:flow:value", "kind": "dataflow",
    "source": endpoint(source, "output"),
    "target": endpoint(target, "input"),
    "source_revision": source["revision"],
    "target_revision": target["revision"],
    "contract_ref": "lion.example.count/v1",
    "gate": {"op": "literal", "value": True},
    "bindings": [{"source_parameter": "v", "target_parameter": "v",
                  "transform": "identity"}],
}]
assert compile_process(flow)["status"] == "READY"
simulation = simulate_workspace(flow)
assert simulation["status"] == "CONVERGED"
candidate = deepcopy(flow)
for node in candidate["artifacts"]:
    new_parameters = simulation["values"][node["id"]]
    if node["parameters"] != new_parameters:
        node["parameters"] = new_parameters
        node["revision"] += 1
revisions = {n["id"]: n["revision"] for n in candidate["artifacts"]}
for edge in candidate["relations"]:
    for side in ("source", "target"):
        edge[side + "_revision"] = revisions[edge[side]["artifact_id"]]
candidate["revision"] += 1

request = {
    "base_project": flow,
    "criteria": [{"id": "valid", "kind": "valid_model", "scope": {}}],
    "generations": [{"candidates": [{"id": "propagated",
                                      "project": candidate}]}],
}
pending = evolve(request)
assert pending["status"] == "AWAITING_READBACK"

# Fixture odczytu jest jawnym wejściem eksperymentu, nie atestacją świata.
request["generations"][0]["readback"] = {"project": deepcopy(candidate)}
checked = evolve(request)
assert checked["completed_generations"] == 1
assert checked["runtime_effect"] == "NONE"
print(checked["criteria_digest"], checked["proof_digest"])
```

Przykład celowo ocenia tylko poprawność modelu. Nie dowodzi, że przepływ spełnia wymaganie biznesowe, został wykonany przez workera lub zmienił plik. Taki zakres wymaga dodatkowego kryterium, rzeczywistego providera i odpowiedniego świadectwa. Funkcje `reconcile_readings`, `compile_process` oraz `evolve` w R6 umożliwiają oddzielne porównanie odczytów, analizę relacji i skończony eksperyment generacji. Dostarczony readback ma klasę `SUPPLIED_READBACK_NOT_RUNTIME_ATTESTATION`; automatycznie wygenerowany readback w trybie `simulated` pozostaje `SYNTHETIC_READBACK`.

## Pętla ewolucyjna i granica samomodyfikacji

Jedna generacja powinna mieć zamkniętą przyczynowość: obserwacja, luka, potrzeba, wariant, falsyfikacja, ocena, dopuszczony efekt, readback. Przed wygenerowaniem wariantu przypinamy źródła, profil odczytu, kryteria i budżet. Wynik negatywny zachowujemy jako wejście następnej generacji. UNKNOWN prowadzi do zebrania brakującego wejścia albo jawnego zatrzymania zależnej decyzji.

Skończony graf jednej generacji może zawierać wiele równoległych analiz. Sprzężenie zwrotne wiąże kolejne generacje. Taki model pozwala wskazać, które zdarzenie spowodowało zmianę, i uniknąć pętli bez warunku zakończenia. Limity generacji, rozmiaru, czasu i liczby wariantów należą do kontraktu eksperymentu, a nie do przypadkowej dostępności zasobów.

Zmiana czytnika, selektora lub falsyfikatora jest osobnym kandydatem. System powinien zachować wcześniejszą ocenę oraz przedstawić porównanie według starego i nowego kryterium. Kandydat nie poprawia wyniku przez usunięcie nieudanego testu. Sprawdzona lokalnie własność może stać się wersjonowanym kontraktem dla określonego zakresu; jej uniwersalność wymagałaby innego dowodu.

Materializacja pozostaje zadaniem niezależnego brokera i właściwego providera. `RoutingBroker` wybiera zarejestrowanego wykonawcę, a `StudioBroker` wykonuje dokładne plany UTF-8 we własnym zarządzanym worktree, z generacją, digestem, readback i śladem odzyskiwania. Ten mechanizm nie oznacza automatycznego prawa do zmiany dowolnego repozytorium. Commit, PR, merge i wdrożenie mają własne granice.

## Modeler jako własny model i techniczna budowa projektu

Samomodelowanie wymaga jednej tożsamości aplikacji oraz jawnych części: domeny artefaktów, czytników, źródeł, magazynów, CoreAPI, brokera, providerów, UI i adapterów runtime. `seeds._studio` już odczytuje lokalne źródła bez ich uruchamiania i tworzy źródłowo związany model. Ten model jest przydatny jako punkt wejścia do refaktoryzacji, ale deklaracje ról nadal wymagają kontroli rzeczywistych zależności.

Deterministyczny korzeń kompozycji tworzy konkretne adaptery i przekazuje je konsumentom. W Pythonie `main` powinien konfigurować proces, workspace i zależności, a logikę domeny pozostawiać wywoływalną bez startu serwera. Obecne `run_studio.py`, `run_broker.py` i `run_core.py` są odrębnymi wejściami. Broker może działać niezależnie od GUI, a testy i CLI mogą korzystać z tych samych kontraktów.

Docelowy podział katalogów wynika z odpowiedzialności. Domena utrzymuje tożsamości, odczyty, profile i walidację. Warstwa aplikacyjna koordynuje przypadki użycia. Adaptery źródeł obsługują Git, pliki i dokumenty. Providerzy wykonują efekty. UI przedstawia modele. Magazyny przechowują obserwacje i rewizje. Plik `app/composition.py` jest możliwym miejscem złożenia tych części w późniejszym refaktorze; samo utworzenie takiego pliku nie naprawia zależności.

Wewnętrzne API nie powinno być dowolnym importem modułu wskazanego przez model. Rozszerzenie rejestruje jawnego czytnika lub providera z wersją, wejściem, wyjściem i limitem efektu. Kontrakt montuje się do portu, a rejestr CoreAPI kompiluje adresowalną powierzchnię. Ta organizacja pozwala wymienić implementację bez zmiany znaczenia portu, jeżeli testy potwierdzą zachowanie zobowiązań.

## Migracja poprzedniego LION i repozytorium Git

Przetworzenie starego LION zaczyna się od odczytanego baseline, właścicieli i rzeczywistych producentów oraz konsumentów. Import katalogów tworzy obserwowalną mapę. Artefaktyzacja tworzy porównywalne deskryptory. Dopiero uzgodniony model docelowy pozwala projektować migrację kodu. Porządek katalogów jest projekcją tej migracji, a nie jej dowodem.

Pierwszy przyrost powinien przenieść małą pionową funkcję: od istniejącego wejścia, przez kontrakt i nowy adapter, do użytecznego wyniku. Zachowujemy dotychczasowy punkt wejścia albo jawny adapter zgodności. Test kontraktu porównuje zachowanie przed i po zmianie. Dopiero później wycofujemy poprzednią implementację, zachowując ślad następstwa i źródłowe odniesienia.

Praca w Git wymaga przypiętego commita, gałęzi lub worktree i dokładnego planu zmiany. Zmiana lokalnych plików nie jest jeszcze commitem; commit nie jest wdrożeniem. Provider transakcji Git powinien wykryć zmianę preimage, wykonać zaplanowaną deltę, przeprowadzić testy i zapisać receipt z referencjami wyniku. Taki provider wymaga własnej implementacji oraz sprawdzenia uprawnień; nie należy automatycznie utożsamiać go z obecnym providerem plików.

Końcowym warunkiem użytecznego przyrostu jest zamknięty przykład: stary komponent został odczytany, opisany, powiązany z kontraktem, zastąpiony lub opakowany kandydatem, a wynik rzeczywiście odczytano i porównano. Następna generacja wskazuje ten wynik oraz zachowany kontrprzykład. Wtedy modeler zaczyna być narzędziem ewolucji własnej aplikacji, a struktura mozaikowa organizuje także pracę nad nim.

## Źródła lokalne i zakres twierdzeń

Podstawą filozofii są `docs/PHILOSOPHY_0N_PL.md`, załączony tekst operatora oraz pliki projektu wiedzy: `06_SEMANTIC_LANGUAGE.md`, `11_FACTORY_BEANS_AND_MOSAIC.md`, `12_AUTHORITY_ACTION_RUNTIME.md`, `15_EVOLUTION_AND_HOMEOSTASIS.md` i `17_RESEARCH_AND_FALSIFICATION.md`. Opisują kierunek, rozróżnienia i właścicieli; zamrożony pakiet wiedzy nie zastępuje odczytu aktualnych źródeł przed zmianą federacji.

Podstawą opisu działających mechanizmów są lokalne pliki `src/lion_polyhedral/model.py` i `src/lion_studio/model.py`, pakiet `artifact_core/`, moduły `artifact_evolution.py`, `self_reading.py`, `source_inventory.py`, `topology.py`, `core_api.py`, `routing_broker.py`, `studio_broker.py`, `evolution.py`, `variants.py`, `knowledge.py`, `seeds.py`, a także korzenie uruchomieniowe. Sygnatury API R6 w przykładzie wymagają odpowiedniego wydania pakietu. Dokument nie deklaruje pełnej migracji federacji ani kompletnego autonomicznego przepisywania dowolnego programu.
