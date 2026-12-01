# Deterministyczny worker komunikacyjny R9

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Jest to rzeczywisty, opcjonalny proces HTTP zgodny z adapterem `communication_workers.py`. Nie jest adapterem admission istniejącego swarm ani dowodem działającego klastra. Studio nie instaluje Dockera, nie tworzy kontenerów i nie uruchamia tego workera automatycznie. Nie udostępnia on shell, Pythona `eval`, odczytu plików projektu, modeli ani API Dockera.

Capabilities analizują wyłącznie jawny JSON dostarczony przez operatora:

| Capability | Arguments | Wynik |
| --- | --- | --- |
| `json.digest` | `{"value": dowolny_JSON}` | SHA-256 kanonicznego JSON UTF-8 i liczba bajtów |
| `json.inspect` | `{"value": dowolny_JSON}` | Liczność typów, głębokość i skrót danych |
| `graph.analyze` | `{"nodes":["a","b"],"edges":[{"source":"a","target":"b"}]}` | Stopnie, silnie spójne składowe, cykle, kolejność topologiczna DAG |

Wynik grafu opisuje podane wejście; worker nie wykrywa sam relacji repozytorium. `source` i `context_digest` są powiązaniem żądania, nie dowodem posiadania artefaktu ani upoważnieniem do zmiany kodu. `authority_effect` i `execution_effect` pozostają `NONE`; plik SQLite jest jedynie lokalnym dziennikiem transportu i wyników.

## Uruchomienie lokalne w PowerShell

Z katalogu projektu:

```powershell
python .\tools\communication_worker.py --workspace .\workspace\communication-worker
```

Domyślny adres to `127.0.0.1:18991`, identyfikator `worker.json.local`. Można dodać `--token-file` wskazujący plik z losowym tokenem długości co najmniej 24 znaków. Token nie jest wysyłany do interfejsu ani zapisywany w logach.

Utwórz ręcznie `workspace/communication-workers.json` w Studio. Jest to konfiguracja gospodarza, nie treść przekazywana przez model:

```json
{
  "schema": "lion.studio-worker-compute/v1",
  "workers": [{
    "worker_ref": "worker.json.local",
    "origin": "http://127.0.0.1:18991",
    "contract_ref": "lion.studio-worker-compute/v1",
    "capabilities": ["json.digest", "json.inspect", "graph.analyze"],
    "timeout_seconds": 10
  }]
}
```

Jeżeli worker ma token, dopisz `token_file` z **absolutną ścieżką Windows** do tego samego tokena, np. `C:\\Users\\OPERATOR\\PycharmProjects\\0!n\\workspace\\secrets\\worker-token`. Studio odczytuje token po stronie backendu. Użyj adresu numerycznego; publiczny DNS, publiczne adresy, przekierowania i dowolne endpointy z interfejsu nie są obsługiwane. Sama rejestracja oznacza `CONFIGURED_NOT_LIVE_ATTESTED`; wykonany wynik jest osobnym dowodem.

## Opcjonalny kontener Docker

Poniższe polecenia budują jeden lokalny kontener. Wymagają działającego Dockera i dostępności obrazu bazowego. Nie zostały wykonane na Twoim Windows w ramach wydania. W katalogu projektu przygotuj token, buduj i uruchom:

```powershell
New-Item -ItemType Directory -Force .\workspace\secrets | Out-Null
$workerTokenPath = Join-Path (Resolve-Path .\workspace\secrets) 'worker-token'
if (Test-Path -LiteralPath $workerTokenPath) { throw 'Token już istnieje. Użyj istniejącego pliku albo innej ścieżki.' }
$workerRandomBytes = New-Object byte[] 32
$workerRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $workerRng.GetBytes($workerRandomBytes) } finally { $workerRng.Dispose() }
[IO.File]::WriteAllText($workerTokenPath, [Convert]::ToBase64String($workerRandomBytes))
docker build -f .\docker\communication-worker\Dockerfile -t lion-studio-worker:r9 .
docker volume create lion-studio-worker-r9-data
docker run --name lion-studio-worker-r9 --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 --memory 256m --cpus 1 --publish 127.0.0.1:18991:18991 --mount type=volume,source=lion-studio-worker-r9-data,target=/data --mount "type=bind,source=$workerTokenPath,target=/run/secrets/worker-token,readonly" lion-studio-worker:r9
```

Polecenie budowy korzysta z [reguł kontekstu](../../.dockerignore) w katalogu głównym. Dopuszczone są Dockerfile workera i `tools/communication_worker.py`. Dzięki temu lokalny dziennik, inne skrypty i token utworzony w `workspace/secrets` pozostają poza danymi wysyłanymi do buildera. Gdy do Dockerfile dodajesz polecenie `COPY`, wpisz do reguł kontekstu dokładną ścieżkę nowego pliku.

Worker wymaga tokena przy nasłuchu poza loopback, więc domyślny Dockerfile korzysta z montowanego pliku. Obraz nie zawiera sekretu. Wolumen zachowuje dziennik i tę samą tożsamość po restarcie; inny `--worker-ref` z tym samym dziennikiem jest odrzucany. Przy mapowaniu portu zachowaj `18991:18991`, ponieważ HTTP Host musi zawierać rzeczywisty port workera. Rejestracja w Studio wymaga `token_file` równego `$workerTokenPath` zapisanego jako absolutna ścieżka JSON. Nie uruchamiaj workera z publicznym mapowaniem portu.

`docker stop lion-studio-worker-r9` zatrzymuje ten konkretny kontener. Usuwanie wolumenu usuwa dowody idempotencji; nie jest częścią zwykłego restartu.

## Przykład planu w brokerze R9

W polu planu komunikacji użyj nogi typu `WORKER`:

```json
{
  "schema": "lion.studio-communication-plan/v1",
  "request_id": "operator-worker-001",
  "source": {"artifact_id": "studio:self", "revision": "1", "port": "analysis"},
  "context": {"purpose": "Sprawdzenie protokołu"},
  "legs": [{
    "leg_id": "digest",
    "kind": "WORKER",
    "worker_ref": "worker.json.local",
    "capability": "json.digest",
    "arguments": {"value": {"hello": "0!n"}}
  }],
  "aggregation": "ALL"
}
```

Najpierw utwórz plan, następnie wykonaj jego dokładny `plan_digest`. Broker nadaje ID obliczenia, wiąże źródło, kontekst i skrót payloadu. Zmiana rejestracji workera po utworzeniu planu unieważnia powiązanie. Kilka nóg można wykonywać równolegle; agregacja zachowuje ich osobne wyniki i pochodzenie.

## Kontrakt i odzyskiwanie

`GET /health` jest ograniczonym dowodem działającego procesu; `GET /v1/capabilities` przedstawia rzeczywiste capabilities. Ścieżki capabilities, submit i status wymagają `Authorization: Bearer ...`, gdy skonfigurowano token. Nagłówek `Origin` jest odrzucany; frontend komunikuje się przez backend Studio.

`POST /v1/artifact/compute` przyjmuje dokładne pola `schema`, `request_id`, `worker_ref`, `payload`, `payload_digest`, `authority_effect`, `execution_effect`. Payload ma `source`, `capability`, `arguments`, `context_digest`. Skrót to SHA-256 `json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)` w UTF-8. W R9 jest to kontrakt adaptera obliczeń powiązany z planem brokera; nie zastępuje kanonicznej federacyjnej `CommunicationEnvelope`.

Transakcja SQLite atomowo zapisuje wynik i receipt `COMPLETED`. Dokładna powtórka zwraca ten sam receipt; ten sam request ID z inną treścią zwraca HTTP 409. Nieprawidłowy digest, capability, efekt, graf lub JSON nie tworzą wpisu. Pola receipt wiążą ID, worker, źródło, kontekst, payload i output digest. Restart zachowuje gotowy wynik. Awaria przed commit nie tworzy fałszywego `COMPLETED`; niepewny wynik nie uzasadnia automatycznej powtórki wysłania przez broker.

`GET /v1/artifact/compute/{request_id}?payload_digest={sha256}` odczytuje istniejący wynik bez ponownego wykonania. Nieznany ID daje `NOT_FOUND`, nigdy potwierdzenie wykonania ani zgodę na resend. Dla znanego ID błędny digest obserwacji jest odrzucany. Bez digest nieznany ID daje HTTP 404, ponieważ worker nie może odtworzyć nieznanego powiązania. Limit wejścia to 100 000 bajtów, arguments 64 000 bajtów, grafu 1024 węzły/4096 krawędzi; JSON ma ograniczoną głębokość i liczność. Maksymalnie 16 równoległych połączeń jest przyjmowanych przez proces.

Test akceptacyjny uruchamia rzeczywisty serwer HTTP i adapter brokera na efemerycznym porcie, sprawdza wynik, restart, równoległe powtórki, konflikt ID, błędny digest, receipt i korelację. Nie poświadcza działającego swarm ani wdrożenia kontenera.
