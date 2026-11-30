# R11 — decyzje wynikające z federacji LION

Zakres analizy: kontrakty i granice odpowiedzialności potrzebne do budowy lokalnego urządzenia komunikacyjnego 0!n. Źródła pozyskano przez GitHub. Analiza manifestów peerów nie jest audytem całej ich implementacji ani dowodem dostępności usług. Szczegółowe blob SHA, ścieżki i oznaczenia częściowego odczytu zawiera `R11_SOURCE_LEDGER.json`. RAG projektu został użyty jako mapa do źródeł, nie jako zamiennik kodu.

## Źródła wykonawcze i kontrakty

`ai_platform` obserwowano na `d367e47cf4f72e450cc212908b2cdfed14ceb805`, `chunk-chunk` na `b8327059360b675d01d091d70ef3eaef17ed1972`.

| Źródło | Decyzja w R11 |
|---|---|
| `ai_platform/LION/architecture/v1_5/semantic_owners.json` i `FEDERATED_ARCHITECTURE_AS_IS.md` | ai_platform pozostaje właścicielem architektury globalnej; 0!n składa lokalne urządzenia i adaptery |
| `ai_platform/cyber_lion/contracts/communication_envelope.py` | Zachowany kanoniczny envelope R10; misja trafia do `mission_ref` z przypiętego bindu |
| `R24_CONVERSATION_IDENTITY_CONTRACT.md` | Osobne ID sesji, misji, drona, funkcji i natywnego wątku; zmiana bindu przez sukcesora, zamrożenie poprzednika |
| `cognitive_invocation.py` | Provider/session binding nie staje się tożsamością drona ani trwałej rozmowy |
| `chunk-chunk/contracts/process_semantics.py` | Wprost użyta kanoniczna implementacja `ProcessSemanticsSpec`, bez lokalnego redefiniowania schematu |
| `chunk-chunk/hmk9d_protocol.yaml` | Pełne źródło HMK-9D przypięte SHA-256; osie T,S,R,E,I,F,A,P,D i wybór mostów w bindzie |
| `LION_PROCESS_CONTRACT_PLANE.md`, reguły autoryzacji | Procesowe opisy i projekcje nie nadają praw do wykonywania misji; wykonanie pozostaje osobnym krokiem adaptera |

Vendored pliki są identyczne bajtowo z blobami GitHub:

- `hmk_process_semantics.py`: blob `899e478727c3905922c283b52684725caed3b876`, SHA-256 `e737933e5266c3ea8ad96b8d6e0d3ca19e431b64687ee0508341d7edaf70a994`.
- `data/hmk9d_protocol.yaml`: blob `b79cae3e224d000831959cc47a087698eb1cb527`, SHA-256 `a59f5cb776a4dfcdac601d822a71268988c66801c6f72731b450bf87f845f22b`.
- Licencja MIT: `data/HMK_VENDOR_LICENSE.txt`, źródłowy blob `eefd0d66cf3a7c91291b0b6c2bbf08f9e8e916d6`.

Kopia envelope R10 pozostaje zgodna z blobem `09db4786b08c11218be485335a3f8967325a1788`. Wybrany zbiór mostów jest metadanymi procesu, a nie emulatorem całego środowiska 9D. R11 nie implementuje automatycznie wszystkich operacji opisanych w YAML.

## Pozostałe peery — odczyt manifestów

| Peer i obserwowany HEAD | Rola istotna dla projektu |
|---|---|
| HA2D `f41cd0f089b714c9474a1f11757fc8c9bbcf1358` | Kontekst i pamięć: zachowanie pochodzenia i historii poprzednika |
| SymulacjaKaskadySieciowej `0a9413f36ee8cf7684bcb77f42abcaffcf59a60d` | Symulacja i falsyfikacja: wynik symulowany nie staje się obserwacją |
| glitchlab `0afffd9ac6e0d346735615352fba9a43791cb017` | Delta i inwarianty: zmiany konfiguracji mają jawne rewizje |
| hipotezy_nadawcze_LLM `25b432b7a57b83e0a97387bce4fce45eab5c15c9` | Hipotezy: poprawna struktura odpowiedzi nie dowodzi jej prawdziwości |
| mosaic_lab_pro.py `94c141c9f0bd8830bb9b93f11561056c629a5607` | Grafy: oddzielone relacje wewnętrzne i granice poddrzewa |
| sbom `48aab54cc260bfbfea4881f7a6f264caef814440` | Tożsamość i provenance: przypięte źródła, wersje i digests |
| swarm `91b0a4174300b5efb3e6072b44ad323136a77337` | Runtime workerów: opcjonalna funkcja workera używa istniejącego rejestru i capabilities |
| writeups `89348cf0235e3771e4a5e69bdb1fb22bd6a6e5f8` | Korpus badawczy: materiały RAG są jawnym wejściem operatora |

To kierunki kompozycji wynikające z analizy. R11 nie deklaruje uruchomionej integracji runtime z każdym peerem. Kanoniczne źródła peerów pozostają własnością ich repozytoriów; lokalny backend nie tworzy konkurencyjnych wersji ich modeli.

## Granice trwałości

Wersje urządzeń/kontraktów/bindów/funkcji/zmiennych są niezmienne. Sesja przypina konkretny zestaw, a przestrzeń operacyjna pełne poddrzewo. Ledger transportu odpowiada za wysyłkę i odczyt natywnego wątku. Outbox przenosi zapisane fakty do Bazy Artefaktów i pozwala ponowić wyłącznie projekcję, bez ponownego pytania do modelu. Nie jest to jedna transakcja rozproszona między wszystkimi bazami ani scheduler autonomicznych misji.
