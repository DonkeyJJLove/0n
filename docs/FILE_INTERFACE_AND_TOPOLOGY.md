# Interfejs pliku i topologia abstrakcji

Ten dokument definiuje opcjonalne rozszerzenia `metadata` projektu `lion.polyhedral.studio/v2`: opis statycznego interfejsu pliku oraz opis poziomów i relacji topologicznych. Rozszerzenia zachowują istniejące tożsamości artefaktów, ownerów, źródła i pozostałe pola. Nie wprowadzają schedulera ani nowego właściciela wykonania.

Opis pliku jest odczytem lokalnych bajtów i kandydatem uzyskanym z analizy statycznej. Nie poświadcza przynależności do commitu, zachowania runtime, publicznego API ani prawdziwości kontraktu. Topologia jest jawnym opisem modelu, którego interpretacja wymaga wspólnej ramy odniesienia.

Deklaratywne schematy JSON Schema draft 2020-12 znajdują się w [file_interface.schema.json](../specs/file_interface.schema.json) i [topology.schema.json](../specs/topology.schema.json). Studio pozostaje aplikacją standardowej biblioteki Python, bez zależności od silnika JSON Schema. Wykonywalna funkcja `validate_file_interfaces(project)` sprawdza podstawowe pola i typy deskryptorów, importów, eksportów oraz sygnatur. Porównuje ścieżkę i SHA zapisane przy imporcie z deskryptorem pliku, a dla rekordów `sources` o tej samej ścieżce sprawdza zgodność podanego SHA, a także rozmiaru, jeśli źródło zawiera `bytes`. Sprawdza tekstowy kształt `contract_refs`, `symbol_ref` i kandydatów importów; nie rozwiązuje tych odniesień do istniejących kontraktów, symboli lub modułów. Jest włączona do walidacji modelu workspace. Nie stanowi uniwersalnego silnika JSON Schema i nie jest deklaracją pełnej zgodności ze wszystkimi możliwościami tego standardu.

Wykonywalne sprawdzenia topologii i porównanie endpointów realizuje `src/lion_studio/topology.py`, również wywoływany przez walidację workspace. Schematy opisują kształt danych. Walidator workspace sprawdza istnienie końców relacji w projekcie, a walidator topologii porównuje zadeklarowane ramy i rangi, sprawdza skończoność liczb oraz wskazuje błędy, ostrzeżenia i braki. Walidacja deskryptora nie otwiera ponownie pliku, nie wylicza hasha jego aktualnej zawartości i nie potwierdza istnienia źródła w danym commicie. Tekstowe sygnatury pozostają danymi: poprawny kształt nie dowodzi poprawności anotacji, wartości domyślnej ani zachowania funkcji. Żaden z tych mechanizmów nie potwierdza prawdziwości deklaracji ani zgodności runtime.

Publiczna funkcja `describe_file_interface(relative_path, data)` przygotowuje deskryptor z podanych bajtów, bez otwierania plików i bez wykonywania źródła. Korzystają z niej skaner i samoopis danych startowych. Sama funkcja nie dowodzi istnienia pliku pod przekazaną ścieżką; dopiero skaner wiąże opis z własnym odczytem. Funkcja odrzuca ścieżki bezwzględne, segmenty `.`/`..`, puste segmenty, backslash, dwukropek i NUL.

## `metadata.file_interface`

Artefakt reprezentujący odczytany plik może zawierać:

```json
{
  "metadata": {
    "file_interface": {
      "schema": "lion.file-interface/v1",
      "path": "src/example.py",
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "bytes": 120,
      "media_type": "text/x-python",
      "encoding": "utf-8",
      "language": "python",
      "exports": [],
      "imports": [],
      "contract_refs": [],
      "effect": "READ_ONLY_SOURCE",
      "resolution": "STATIC_CANDIDATE"
    }
  }
}
```

Hash i rozmiar powyżej są wartościami ilustracyjnymi. W deskryptorze skanera pochodzą z rzeczywiście odczytanych bajtów.

| Pole | Znaczenie i reguła |
|---|---|
| `schema` | Dokładnie `lion.file-interface/v1`. |
| `path` | Niepusta względna ścieżka POSIX względem korzenia skanu. Używa `/`; nie zawiera `..`, segmentów `.`, pustych segmentów, NUL, początkowego `/`, dysku Windows ani UNC. Nie jest globalnym identyfikatorem artefaktu. |
| `sha256` | 64 małe cyfry szesnastkowe SHA-256 oryginalnych bajtów; obejmuje BOM, kodowanie i zakończenia linii. |
| `bytes` | Całkowita nieujemna liczba odczytanych bajtów. Wartość logiczna nie jest liczbą całkowitą tego kontraktu. |
| `media_type` | Wymagany klucz: niepusty typ MIME lub `null`, gdy nieustalony. Typ dobrany po rozszerzeniu jest klasyfikacją statyczną, nie potwierdzeniem zawartości. |
| `encoding` | Wymagany klucz: niepusta nazwa kodowania tekstu lub `null`. Dla nierozpoznanych danych nie należy deklarować UTF-8 przez domniemanie. |
| `language` | Wymagany klucz: niepusta nazwa języka, np. `python`, albo `null`. Nie oznacza uruchomienia parsera tego języka. |
| `exports` | Tablica kandydatów deklaracji symboli; format poniżej. Pusta tablica nie dowodzi braku API, zwłaszcza po błędzie parsera lub osiągnięciu limitu. |
| `imports` | Tablica statycznie znalezionych importów; każdy zachowuje `resolution: UNRESOLVED_RUNTIME`, również po wskazaniu lokalnego kandydata. |
| `contract_refs` | Tablica jawnych odniesień do kontraktów. Domyślnie `[]`; podobna nazwa symbolu nie tworzy referencji kontraktowej. |
| `effect` | Dokładnie `READ_ONLY_SOURCE`: określa zakres czynności indeksatora. Nie orzeka o efektach, jakie wykonałby skanowany program. |
| `resolution` | Dokładnie `STATIC_CANDIDATE`: opis nie jest dowodem wiązania ani zgodności runtime. |

Całe rozszerzenie `metadata.file_interface` jest opcjonalne: gdy nie ma deskryptora, należy pominąć ten klucz. Jeśli klucz występuje, jego wartość musi być obiektem zawierającym wszystkie pola z powyższej tabeli. Wśród tych podstawowych pól wyłącznie `media_type`, `encoding` i `language` dopuszczają `null` jako UNKNOWN; pusty tekst nie zastępuje `null`. Brak obowiązkowego klucza, `file_interface: null` oraz `null` zamiast ścieżki, SHA lub rozmiaru powodują błąd walidacji. Walidator nie uzupełnia braków wymyślonym hashem, zerem ani rozmiarem. Pusta tablica `exports`, `imports` lub `contract_refs` oznacza zapisany pusty zbiór wyników w zakresie analizy; brak tablicy jest błędem formatu.

### Deklaracje i sygnatury

Rekord `exports` zawiera `symbol_ref`, `pointer`, `name`, `qualified_name`, `kind`, `line`, `end_line`, `signature`, `bases`, `scope` i `classification: DECLARATION_CANDIDATE`. `scope` zachowuje zakres leksykalny deklaracji; pusty tekst oznacza poziom modułu. Funkcja `describe_file_interface` tworzy `symbol_ref` jako `symbol-locator-` z hashem danych `{path, sha256, pointer}`. Skaner może jawnie związać ten rekord z identyfikatorem kandydata artefaktu symbolu w workspace, zachowując lokalizator źródłowy. Obie postacie są odniesieniem do konkretnego źródła; żadna nie ustanawia logicznej tożsamości symbolu ani stabilnego identyfikatora interfejsu po zmianie ścieżki lub refaktoryzacji.

Nazwa `exports` oznacza tu znalezione deklaracje, również zagnieżdżone. Indeksator nie interpretuje `__all__`, nie uruchamia dekoratorów i nie rozstrzyga, co Python rzeczywiście udostępni po wykonaniu modułu. Aktualny opis zachowuje limit 64 kandydatów symboli na plik. Dodatkowe pola `analysis`, `symbol_count` i `gaps` zachowują zakres analizy, całkowitą liczbę wykrytych deklaracji oraz pominięcia lub błędy AST; `symbol_count` może być większe od długości `exports`. Skaner przenosi odpowiednie luki także do raportu skanu.

Numery linii eksportów i importów zaczynają się od 1. Diagnostyka `gaps[].line` może natomiast zawierać `0` lub `null`, gdy parser nie ustalił wiersza, np. przy błędnym kodowaniu. Nie należy przekształcać takiej diagnostyki w odwołanie do konkretnej linii źródła.

Sygnatura funkcji jest obiektem danych:

```json
{
  "async": false,
  "parameters": [
    {
      "name": "value",
      "kind": "POSITIONAL_OR_KEYWORD",
      "annotation": "int",
      "default": "0",
      "has_default": true
    }
  ],
  "return_annotation": "int",
  "type_parameters": [],
  "decorators": []
}
```

Dozwolone rodzaje parametrów to `POSITIONAL_ONLY`, `POSITIONAL_OR_KEYWORD`, `VAR_POSITIONAL`, `KEYWORD_ONLY` i `VAR_KEYWORD`. `annotation`, `default`, `return_annotation`, elementy `type_parameters` oraz `decorators` zachowują tekst źródłowy wydobyty z AST przez `ast.get_source_segment`. Nie są obliczane przez `eval`, `exec`, import modułu, odczyt atrybutów runtime ani wywołanie funkcji. `default: "None"` z `has_default: true` jest zadeklarowanym wyrażeniem; `default: null` z `has_default: false` oznacza brak wartości domyślnej. Jeśli fragmentu nie można odzyskać, pozostaje nieznany; `has_default` pozwala odróżnić ten przypadek od braku deklaracji.

Klasa ma `signature: null` oraz dodatkowe `bases`, tablicę tekstowych fragmentów baz. Indeksator nie wyprowadza sygnatury konstruktora z dziedziczenia, metaklas lub dekoratorów. Dotyczy to także `async`: zapis flagi nie uruchamia korutyny.

Rekord importu zachowuje wymagane pola statycznego odczytu: `module`, `name`, `alias`, `level`, `line`, `kind`, `resolution`, `local_candidate_ids` i `reason`. Sam `describe_file_interface` zwraca `resolution: UNRESOLVED_RUNTIME`, pustą tablicę lokalnych kandydatów i `reason: NOT_RESOLVED_BY_FILE_PARSER`. Skaner może uzupełnić `file`, `source_artifact_id`, `source_sha256`, `source_module`, `source_is_package` oraz wynik lokalnego dopasowania. Pola te są opcjonalnym związaniem z workspace, nie warunkiem poprawności opisu samych bajtów. `level` opisuje składnię importu względnego, nie poziom abstrakcji. Pojedynczy lokalny kandydat może utworzyć relację `imports`, ale rekord nadal ma `resolution: UNRESOLVED_RUNTIME`. Nie zbadano dynamicznych importów, rzeczywistego `sys.path`, hooków importu ani warunków wykonania.

## Poziom artefaktu: `metadata.topology.level`

```json
{
  "metadata": {
    "topology": {
      "level": {
        "id": "architecture-specification",
        "rank": 4,
        "frame_ref": "lion.frame.design"
      }
    }
  }
}
```

`id` identyfikuje zadeklarowany poziom, `rank` jest liczbą całkowitą, a `frame_ref` wskazuje ramę jego interpretacji. Wyższy `rank` oznacza wyższy poziom abstrakcji. Wartość logiczna nie jest dopuszczalnym `rank`. Nie istnieje automatyczne domyślne przypisanie poziomu z typu artefaktu, nazwy katalogu lub jego położenia na ekranie. Rangi mogą być porównywane wyłącznie w tej samej, jawnie wskazanej ramie; identyfikatory dwóch różnych poziomów mogą mieć tę samą rangę.

Trzy wymiary pozostają niezależne: `metadata.topology.level` określa poziom abstrakcji, `axes.detail` przyjmuje poziom szczegółowości `L0`–`L6`, a `parent_id` określa pojedyncze acykliczne zawieranie. Rodzic nie staje się przez to bardziej abstrakcyjny, a `L6` nie wyznacza rangi 6. `position`, `size`, obrót bryły i wielkość ścian należą do profilu prezentacji; nie zmieniają poziomu ani relacji semantycznej.

## Topologia relacji: `relation.metadata.topology`

```json
{
  "metadata": {
    "topology": {
      "level_relation": "defines",
      "distance": {
        "metric": "declared-dependency-hops",
        "value": 2,
        "unit": "hop",
        "method": "count edges in a declared dependency path",
        "source_ref": "evidence:dependency-path-1"
      },
      "strength": {
        "value": 0.8,
        "unit": "normalized",
        "meaning": "declared coupling weight; not calibrated probability",
        "source_ref": "hypothesis:coupling-1"
      },
      "dynamics": {
        "mode": "event",
        "law": "reassess after a source revision change",
        "time_unit": null
      }
    }
  }
}
```

Przykład jest deklaracją modelu. Wartości `2` i `0.8` nie są pomiarami aplikacji, a `source_ref` wymaga rozstrzygnięcia względem rzeczywistych źródeł projektu.

`level_relation` może mieć wartość `peer`, `defines`, `realizes` lub `refines`. Jest dodatkowym opisem relacji, niezależnym od `relation.kind`, polaryzacji, modalności, bindingów parametrów i bramki. `defines` jest skierowane od wyższej abstrakcji do niższej, więc wymaga `source.rank > target.rank` we wspólnej ramie. `peer` wymaga jednakowych rang. Niezgodny kierunek `defines` lub nierówne rangi `peer` powodują ostrzeżenie; nie wolno naprawiać ich przez automatyczne przestawienie końców. Dla `realizes` i `refines` nazwa sama nie ustanawia dodatkowej nierówności rang; dokładny kontrakt może ją określić jawnie.

Porównanie `summary` opisuje **źródło względem celu**:

| Wynik | Warunek |
|---|---|
| `same` | Oba końce mają poprawne poziomy, ten sam niepusty `frame_ref` i równy `rank`. |
| `upper` | W tej samej ramie `source.rank > target.rank`. |
| `lower` | W tej samej ramie `source.rank < target.rank`. |
| `incomparable` | Różne ramy, brak endpointu lub brak/niepoprawność danych potrzebnych do porównania. |

Nieporównywalność pozostaje jawna i daje ostrzeżenie, jeśli relacja deklaruje warunek poziomów, którego nie można sprawdzić. Nie wolno mapować rang między ramami na podstawie zgodnych liczb, podobnych nazw lub sąsiedztwa brył. `summary` jest wynikiem obliczenia dla bieżących końców relacji; zapisany wcześniejszy wynik nie zastępuje ponownego porównania po zmianie poziomów.

### Odległość, siła i dynamika

`distance` obejmuje `metric`, `value`, `unit`, `method` i `source_ref`. Znana wartość musi być skończoną liczbą nieujemną; `NaN`, nieskończoność, wartość ujemna i boolean są niepoprawne. Jednostka i metoda muszą być jawne, aby wynik dało się zinterpretować. Brak wartości oznacza UNKNOWN, nie brak połączenia. Różnica rang nie staje się automatycznie odległością. Współrzędne prezentacji nie ustanawiają fizycznej odległości, opóźnienia sieci, kosztu ani odległości semantycznej.

`strength` obejmuje `value`, `unit`, `meaning` i `source_ref`. Znana wartość jest skończoną liczbą nieujemną. Jednostki `normalized` i `probability` ograniczają zakres do `[0, 1]`; inne jednostki są jawnie nazwane i interpretowane według ich kontraktu. Sam zakres `[0, 1]` nie czyni wagi prawdopodobieństwem. `meaning` opisuje znaczenie wielkości, a `source_ref` wskazuje jej przesłankę lub pomiar. UNKNOWN nie może być zamieniane na zero ani traktowane jako dowód słabego związku.

`dynamics.mode` ma jedną z wartości `static`, `event` lub `continuous`. `law` przechowuje opis albo obiekt JSON prawa zmiany wyłącznie jako dane; nie wykonuje kodu, zapytań, wyrażeń ani harmonogramów. `time_unit` określa jednostkę czasu. Dla `event` i `continuous` brak niepustego prawa lub jednostki czasu powoduje ostrzeżenie i status UNKNOWN, także w powyższym przykładzie z `time_unit: null`. Tryb `continuous` nie uruchamia symulacji ciągłej, a tryb `event` nie rejestruje automatyzacji. Zmianę projektu nadal wykonuje istniejąca ścieżka edycji i zapisu.

## Zachowanie danych i integracja

Oba rozszerzenia są opcjonalne. Starsze projekty zachowują dotychczasowe znaczenie; nie należy nadawać im fikcyjnych poziomów, metryk ani deskryptorów źródła. Znane pola są sprawdzane, a nierozpoznane rozszerzenia `metadata` zachowywane w odczycie, zapisie, migracji i eksporcie. Odniesienia do kontraktów, źródeł i ownerów pozostają odniesieniami; nie tworzą nowych capabilities lub autoryzacji.

Skaner pozostaje ograniczonym odczytem źródeł: AST nie wykonuje modułu, importy pozostają nierozstrzygnięte runtime, a zmiana bajtów tworzy odrębne związanie ze źródłem. Raport może być częściowy i nieatomowy. Eksport materiału projektowego przenosi `file_interface` i `topology` jako dane kandydata wraz z całym kontekstem projektu; nie zmienia skanowanych plików ani ich ownerów. Dziennik zapisuje zdarzenia edycji projektu, nie ogłasza wykonania opisanego kodu lub potwierdzenia deklarowanego prawa dynamiki.
