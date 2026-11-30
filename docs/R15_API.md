# R15 — katalog funkcjonalny i zgodność

Wywołania używają istniejącej bramki `/api/functional-spaces/<operacja>` oraz providera `core.functional_spaces.<operacja>`. POST wymaga tokenu Studio i zgodnego originu. Korzeń źródeł ustala serwer. Odczyty zachowują `runtime_effect: NONE`; zapis profilu, reguły lub zadania zmienia bazę, nie uruchamia modelu ani polecenia.

| Operacja | Argumenty | Wynik |
| --- | --- | --- |
| `catalog.list` | `q?`, `kind?`, `described_only?`, `description_state?`, `offset?`, `limit?` | `items`, `total`, `kinds`, `coverage` |
| `catalog.resolve` | jeden tryb: `artifact_id`; `path`; `project_id` + `object_id`; albo jawny szkic `project` + `object_id` | kanoniczny artefakt albo jawny odczyt szkicu |
| `catalog.detail` | `artifact_id`, `expected_revision?`, `perspective?`, para `snapshot_id?` + `snapshot_digest?`, `project?` | profil, źródła, relacje, dowody, luki i kontekst |
| `catalog.analyze` | jak `catalog.detail` | także ograniczone statyczne kandydatury zależności |
| `catalog.describe` | `artifact_id`, `description`, `expected_revision?`, `expected_artifact_revision?` | profil zapisany przez CAS |
| `compatibility.rules` | `artifact_id?` | zapisane reguły zgodności |
| `compatibility.save-rule` | `rule`, `expected_revision?` | reguła zapisana przez CAS |
| `compatibility.evaluate` | `snapshot_id`, `artifact_id?`, `intent?`, `generation?`, `proposed_changes?`, `persist?` | zdarzenia, zadania, niepokryte zmiany i ograniczenia |
| `compatibility.observe` | `paths?`, `receipt?` | sprawdzenie baz zakresów, zadania i błędy obserwacji |
| `compatibility.tasks` | `artifact_id?`, `snapshot_id?`, `status?` | zadania z oceną aktualności |
| `compatibility.update-task` | `id`, `expected_revision`, `status`, `evidence?` | wersjonowany stan zadania |

GET udostępnia wyłącznie odczyty: listę, szczegóły i analizę katalogu oraz listy reguł i zadań. `catalog.resolve` może rejestrować jawnie wskazane źródło albo synchronizować zapisany projekt, dlatego wymaga POST. Szkic przekazany jako `project` pozostaje tylko odczytem; nie jest przyjmowany do kanonicznej bazy.

## Profil artefaktu

`description` zawiera `present`, `purpose`, `future`, listy `responsibilities`, `inputs`, `outputs`, `compatibility`, `tags` oraz obiekt `generation`:

```json
{
  "present": "Przekazuje wiadomość zgodnie z kontraktem.",
  "purpose": "Łączy funkcję UI z wybranym bindem.",
  "future": "Obsłużyć dodatkowego wykonawcę bez zmiany bieżących bindów.",
  "responsibilities": ["Wybór kontraktu", "Zachowanie kontekstu"],
  "generation": {
    "number": 2,
    "predecessor_id": "",
    "goal": "Rozszerzyć transport przy zachowaniu kontraktu.",
    "acceptance_criteria": ["Dotychczasowe bindy zachowują identyfikatory."]
  }
}
```

Profil przypina rewizję artefaktu i źródła. Zmiana bajtów bez odświeżenia deskryptora powoduje `STALE_SOURCE`. Lista katalogu nie odczytuje wszystkich plików; pełną kontrolę aktualności wykonuje odczyt szczegółów. Widok historyczny korzysta z zamrożonych źródeł i opisuje bieżącą adnotację oddzielnie.

## Reguła zgodności

```json
{
  "rule": {
    "name": "Zgodność wymiany wiadomości",
    "enabled": true,
    "paths": ["src/lion_studio/communication_devices.py"],
    "events": ["SOURCE_CHANGED"],
    "tasks": [{
      "key": "verify-contract",
      "title": "Sprawdź zgodność istniejących bindów",
      "kind": "TEST",
      "target_path": "tests/test_communication_devices_r11.py"
    }]
  },
  "expected_revision": 0
}
```

Reguły wybierają `artifact_ids`, dokładne `paths` lub `relation_kinds`. Zdarzenia: `SOURCE_CHANGED`, `ARTIFACT_CHANGED`, `RELATION_CHANGED`. Zadania: `TEST`, `DOCUMENTATION`, `CONTRACT`, `REVIEW`, `GENERATION`. Stany: `OPEN`, `IN_PROGRESS`, `DONE`, `WAIVED`.

Ocena `AS_IS` używa `generation: 0`. Propozycje `TARGET` i `GENERATION` są osobne od obserwacji; `proposed_changes` zawiera `artifact_id`, `change_kind`, `description`. `persist: false` nie zapisuje zadań. Identyfikator zadania wynika z bazy, reguły, zdarzenia, szablonu oraz intencji i generacji, więc powtórzenie obserwacji nie dubluje efektu.

`DONE` wymaga dowodu; dla `TEST_RESULT` wynik musi być jawny. Referencja raportu jest zgłoszeniem operatora, nie atestem jego odczytania lub wykonania. Ponowna zmiana źródła, artefaktu lub reguły blokuje zamknięcie nieaktualnego zadania.

Po rzeczywistym zapisie i przywróceniu źródła wynik zawiera `compatibility`. Stany `RECORDED`, `PARTIAL`, `NEEDS_RETRY` opisują obserwację zgodności oddzielnie od pokwitowania właściciela źródła. Ponowienie obserwacji nie powtarza zapisu. Brak powiązanej bazy lub reguły pozostaje jawną luką.
