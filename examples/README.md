# Przykłady offline

`mosaic_fixture.json` zawiera siedem deskryptorów według jednego standardu:
application, assumption, contract, component, model worker, broker i evidence.
Aplikacja zawiera pięć elementów; component zawiera worker. Jedyna przyjęta
relacja prowadzi od brokera do publicznego portu component, który wskazuje port
wewnętrznego worker. Nie uruchamia to modelu ani brokera.

`message_candidate.json` jest kandydatem payloadu do referencjonowania przez
obecną CommunicationEnvelope; nie jest nową wersją tej koperty. Proponuje lokalną
zmianę deskryptora assumption z r1 na r2. Hash payload_bytes_sha256 obejmuje
bajty UTF-8 kanonicznego JSON pola changes. Pozostałe dwa digesty opisują wspólny
kontekst i projekcję. Nie są skrótami rzeczywistego promptu wysłanego do modelu,
ponieważ demonstrator nie wywołuje modeli.

Referencje fixture:, schema: i contract: są danymi demonstracyjnymi. Prototyp
sprawdza zgodność referencji schema i contract; nie pobiera ich treści, nie
waliduje payloadu według zewnętrznego JSON Schema i nie wydaje uprawnień.
