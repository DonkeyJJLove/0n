# CoreAPI i niezależny broker routingu — R4

Broker jest osobnym elementem architektury. Studio korzysta z jego adaptera;
ten sam broker można uruchomić bez okna Studio. R4 udostępnia lokalny rejestr
providerów i transport HTTP na loopback, a nie produkcyjne związanie całej
federacji ani gotowy model LLM.

## Uruchomienie

W katalogu aplikacji uruchom broker w pierwszym terminalu:

```powershell
python run_broker.py --workspace workspace --port 18866
```

Broker wypisuje adres i ścieżkę pliku tokenu. Nie wypisuje wartości tokenu.
Domyślnie plik to `workspace/broker.token`; zawiera sekret wspólnego klienta
lokalnego. Na POSIX nowy plik jest tworzony z prawami `0600`.

W drugim terminalu można użyć wewnętrznego CLI bez Studio:

```powershell
python run_core.py status --broker-url http://127.0.0.1:18866 --broker-token-file workspace/broker.token
python run_core.py runs --broker-url http://127.0.0.1:18866 --broker-token-file workspace/broker.token
```

Polecenia `list`, `describe`, `invoke` i `pipeline` przyjmują obiekt JSON przez
stdin. CLI czyta i zapisuje UTF-8. W Windows PowerShell 5 przed przesyłaniem
polskich znaków przez potok ustaw także kodowanie nadawcy:

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::InputEncoding = $OutputEncoding
Get-Content -Raw -Encoding UTF8 request.json | python run_core.py invoke --broker-url http://127.0.0.1:18866 --broker-token-file workspace/broker.token
```

Bez parametrów `--broker-url` i `--broker-token-file` CLI tworzy adapter lokalny
tej samej klasy `RoutingBroker`, zapisując historię w podanym `--workspace`.
Nie jest to osobny proces usługi. Studio rozróżnia te dwa tryby w statusie.

## Format wywołania

```json
{
  "operation": "model.mock",
  "arguments": {"input": "Przykład propozycji"},
  "semantic9d": {
    "T": null, "S": "modelowanie", "R": null,
    "E": null, "I": null, "F": null,
    "A": null, "P": null, "D": null
  }
}
```

`model.mock` jest jawnym providerem demonstracyjnym: wynik ma `MOCK_ONLY` i
`model_observed: false`. Nie wykonuje inferencji. Transport nie przyjmuje
adresów URL providerów, poleceń powłoki, nazw modułów do zaimportowania ani
funkcji przesłanych jako tekst. Włączenie rzeczywistego modelu wymaga jawnej
integracji po stronie procesu hostującego broker:

```python
broker.register_provider(
    "local.my_model", my_model_adapter,
    kind="model", effects="NONE", contract_ref="my.model-contract/v1",
)
```

Adapter przyjmuje słownik argumentów i zwraca ograniczony dokument JSON.
Rejestracja działa w bieżącym procesie; funkcja nie jest serializowana do bazy
ani automatycznie odtwarzana po restarcie. Model nie może być zarejestrowany
z prawem `CODE_CHANGE`. Ewentualne wykonanie zmiany pozostaje osobnym krokiem
u deterministycznego providera efektów.

## Polecenia tworzone z definicji

`list` z wejściem `{"project": <pełny dokument projektu>}` zwraca providerów
i `registry`. Rejestr ma stabilny digest całego projektu i opisów poleceń.
Zmiana parametrów, relacji, topologii lub geometrii unieważnia ten digest.

| Definicja | Adres i zachowanie |
|---|---|
| Artefakt | `artifact/<id>` — odczyt opisu i współrzędnych |
| Ściana, płytka i port | `artifact/<id>/face/<rola>/tile/<id>/port/<id>` |
| Relacja | `relation/<id>` — odczyt endpointów, rewizji, kontraktu i bramki |
| Proces w `metadata.evolution_processes` | `process/<id>` — jawny provider `evolution.simulate` |

Identyfikatory w segmentach adresu są kodowane procentowo. Kompilator nie
interpretuje ich jako ścieżek do plików ani składni powłoki. Profil ma 14 ról
ścian ośmiościanu ściętego. Sama odległość, rozmiar bryły albo jej przesunięcie
nie przyznają prawa wywołania.

Port staje się wywoływalny dopiero po jawnym związaniu:

```json
{
  "metadata": {
    "core_api": {
      "provider_ref": "model.mock",
      "contract_ref": "lion.mock-model/v1",
      "input_argument": "input"
    }
  }
}
```

Taki obiekt umieszcza się w definicji portu lub jego płytki. Wywołanie portu
wymaga `registry_digest`, dokładnej `revision` artefaktu, zgodności typu
wejścia, kierunku `in`/`inout`, poprawnego profilu i zgodnego kontraktu
providera. Jeśli port jest celem `dataflow` albo `exposes`, trzeba podać także
`relation_id`; broker sprawdza endpointy, rewizje, granice i bramkę. Bramka
`FALSE` lub `UNKNOWN` blokuje wywołanie. Pominięcie `relation_id` nie omija
istniejących bramek. Port bez związania pozostaje `NOT_BOUND`.

## Składanie analiz i modelu

`pipeline` przyjmuje od 1 do 50 kroków w jawnej kolejności topologicznej.
`depends_on` wskazuje wcześniejsze kroki; cykle i odniesienia w przód są
odrzucane przed wykonaniem. `bindings` pobiera wynik przez JSON Pointer:

```json
{
  "steps": [
    {"id": "proposal", "operation": "model.mock", "arguments": {"input": {"answer": 42}}},
    {"id": "review", "operation": "model.mock", "depends_on": ["proposal"],
     "bindings": [{"step_id": "proposal", "pointer": "/proposal", "argument": "input"}]}
  ]
}
```

Do tego samego grafu można włączyć `model.validate`, `model.simulate`,
`temporal.analyze`, `evolution.simulate`, `algorithm.simulate`, `lpcl.compile`
i providery `code.*`. Każdy krok przechodzi przez broker oraz otrzymuje własny
trwały receipt. JSON nie pozwala rejestrować nowego providera.

## Pochodzenie i wyniki

`workspace/routing.sqlite3` przechowuje żądania, wyniki, trwałą tożsamość
brokera i lokalny łańcuch digestów receiptów. Tryb WAL wspiera współbieżny
odczyt. Przed wywołaniem providera powstaje rekord `STARTED`, a zakończenie
uzupełnia wynik. Rekord pozostawiony `STARTED` po przerwaniu procesu jest
nierozstrzygnięty; broker nie odtwarza automatycznie efektu.

`receipt.routing_status: DELIVERED` oznacza powrót z wywołania providera.
`provider_outcome` opisuje jego wynik. `COMPENSATED`, `RECOVERY_REQUIRED`,
`INVALID`, `CONFLICT`, `FAILED`, `ERROR`, `BLOCKED`, `UNKNOWN`, `REJECTED`,
`STEP_LIMIT` i `TIMEOUT` zatrzymują dalsze kroki pipeline. Zakończony transport
nie oznacza udanej zmiany kodu. Wynik efektu i readback należą do `StudioBroker`.

W R4 `code.*` dotyczy wyłącznie własnych katalogów `broker-worktrees`.
Związanie istniejącego repozytorium oraz kanoniczna authority federacji
pozostają `NOT_BOUND`. Receipt routingu ma zakres `LOCAL_BROKER_ROUTING` i
`production_observed: false`; nie jest kanonicznym broker receipt federacji.

HMK-9D pozostaje oddzielnym kandydackim payloadem semantycznym osi
T/S/R/E/I/F/A/P/D z referencją draftu. W tym formacie nie wolno deklarować
effectów ani podszywać się pod ścisły `CommunicationEnvelope`. Osie nie są
samodzielnym transportem i nie wydają decyzji authority.

## Ograniczenia i testy

Wejście i pojedynczy wynik mają limit 16 MiB. Suma wyników pipeline ma osobny
budżet; po jego przekroczeniu kolejne kroki nie są wywoływane, a szczegóły
już wykonanych kroków pozostają dostępne przez ich identyfikatory. Broker
HTTP wymaga tokenu, odrzuca nagłówek `Origin`, wymaga właściwego `Host` i
nasłuchuje tylko na `127.0.0.1`. Klient odrzuca przekierowania i zewnętrzne
adresy, a także omija konfigurację proxy systemowego.

Testy `tests/test_studio_routing_broker.py` sprawdzają niezależny proces,
transport, CLI, rejestrację providera modelowego, bramki, wersje, typy,
kontrakty, brak obejścia relacji, trwałość, rozróżnienie delivery/outcome,
zatrzymanie pipeline, budżet agregacji oraz rzeczywisty zapis i readback kodu
przez osobnego właściciela efektów.
