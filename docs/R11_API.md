# API urządzeń komunikacyjnych 0!n

Baza: `http://127.0.0.1:18765/api/devices/`. Te same operacje obsługują konfigurator, Pokład i klienta `/broker.html`. Serwer słucha wyłącznie na loopback. POST wymaga JSON i operatorowego `X-Lion-Token` bieżącego Studio. Osobny token workera R10 nie pozwala edytować konfiguracji. Obowiązują dotychczasowe kontrole Host i Origin.

| Metoda | Operacja | Dane |
|---|---|---|
| GET | `catalog` | Bieżące rekordy, ostatnie sesje, stan transportu i kolejki projekcji |
| GET | `record?kind=...&id=...&revision=...` | Bieżąca lub wskazana rewizja |
| GET | `history?kind=...&id=...` | Niezmienne rewizje konfiguracji |
| GET | `session?id=...`, `space?id=...`, `invocation?id=...` | Zapisane sesje, snapshoty i wyniki |
| GET | `timeline?session_id=...&offset=0&limit=50` | Historia (limit 1–100) |
| GET | `schema` | Lista operacji |
| POST | `save` | `{kind,id,name,data,expected_revision,status}` |
| POST | `scope/preview` | `{scope}` |
| POST | `session/create` | `{session_id,function:{id,revision,digest},predecessor?}` |
| POST | `plan` | `{request_id,session_id,input,participant_id?,from_invocation?,input_mapping?}` |
| POST | `execute` | `{request_id,plan_digest}` |
| POST | `output/capture` | `{request_id,id,name,value_schema,pointer?,expected_revision?}` |
| POST | `registry/sync` | `{}` |

`kind`: DEVICE, CONTRACT, BINDING, FUNCTION, VARIABLE. Wszystkie referencje konfiguracji mają komplet `{id,revision,digest}`. Rewizja przy zapisie jest warunkiem optymistycznej kontroli współbieżności; konflikt zwraca HTTP 409. Idempotencja sesji i wywołań jest po ich identyfikatorach. Ponowienie tego samego ID z innymi danymi kończy się błędem. `execute` sprawdza digest zamrożonego planu, a natywny transport utrzymuje własną trwałą blokadę pojedynczej wysyłki.

Przykład rzeczywistego obiegu z JavaScript działającego w aplikacji (bez zaszytego tokenu):

```javascript
const api = window.LionStudio.apiWorkbench;
const catalog = await api('/api/devices/catalog');
const f = catalog.records.find(x => x.id === 'function-project-chat');
const exact = x => ({id:x.id, revision:x.revision, digest:x.digest});
const session = await api('/api/devices/session/create', {
  session_id:'session-'+crypto.randomUUID(), function:exact(f)
});
const plan = await api('/api/devices/plan', {
  request_id:'request-'+crypto.randomUUID(), session_id:session.id,
  input:{message:'Przedstaw cel bieżącego projektu.'}
});
// Po obejrzeniu planu i decyzji operatora:
await api('/api/devices/execute', {request_id:plan.id, plan_digest:plan.plan_digest});
const history = await api('/api/devices/timeline?session_id='+session.id);
```

`from_invocation` dopuszcza tylko wynik o stanie COMPLETED. Mapowanie np. `{"message":"/output/text"}` odczytuje sprawdzony wynik poprzednika. `input` może jawnie nadpisać zmapowany port; końcowy obiekt nadal przechodzi walidację kontraktu. Sama zgodność typów nie stanowi dowodu prawdziwości odpowiedzi modelu.

Opis HMK jest dołączany do planu jako kanoniczny `lion.process-semantics/v1`; jego `authority_effect` i `execution_effect` pozostają NONE. Operację wykonuje jawne `execute` przez istniejący, skonfigurowany adapter. Rekordy projekcji w Bazie Artefaktów opisują ten obieg, nie nadają uprawnień do wykonania.
