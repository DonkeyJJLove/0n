# Kontrakt zarysu LOCAL — R16.9.16

`LOSSLESS_ADVISORY_OUTLINE_NOTATION_V1` jest przypięty w nowym programie, kontekście wykonania i wejściu szkicu. Dawne programy zachowują dotychczasowy parser, schemat i prompt.

Producent: LPCL/1.2 w development_outline.py. Format portu jest kompilowany z tego samego schematu, który sprawdza konsument; zawiera wszystkie limity, typy, wymagane pola i enumy. Osobny przykład rozróżnia główne needs, kroki i unknowns. Przykład nie opisuje zadania operatora.

Konsument: development_outline_format.py, następnie niezmienione pełne sprawdzenia portu oraz selected source scope i normalizacja advisory needs. Dozwolone są tylko:

- unknowns jako tekst — dokładnie jedna pozycja listy;
- unknowns[i] jako obiekt o jedynym kluczu reason i wartości tekstowej — dokładnie ten tekst;
- steps[i].verification jako tekst — dokładnie jedna pozycja listy.

Nie usuwa się dodatkowych pól. Nie przenosi się zagnieżdżonych needs, nie tworzy brakujących kroków, nie zgaduje ścieżek, nie naprawia urwanego JSON. Nadal obowiązują wykrywanie powtórzonych kluczy, skończona głębokość, rozmiar odpowiedzi i wszystkie limity pól.

Dowody: raw_response, response_sha256, format_evidence.raw_value_digest, effective_value_digest, lista operacji oraz output_digest. Readback ponownie dekoduje dokładnie zachowany tekst i odrzuca podmienioną propozycję, hash lub listę operacji. SaaS otrzymuje efektywną propozycję oraz dowód uzgodnienia formatu; surowy tekst pozostaje w trwałym dzienniku.

Korekta: do 24 niezależnych błędów PORT, wraz ze ścieżką i typami. Pierwszy komunikat nie zasłania pozostałych błędów. Do modelu trafia tożsamość poprzedniej odpowiedzi i diagnostyka, bez powielania jej wadliwej struktury. Dwie zadeklarowane fazy LOCAL i wspólny deadline nie są rozszerzane.

Następca: znane, zachowane odrzucenie starego formatu umożliwia przygotowanie jednego programu z nowym kontraktem. Dowód wskazuje poprzedni program, dokładną próbę i hash odpowiedzi. Stabilny fingerprint zapobiega pozorowaniu nowej przesłanki przez kolejne identyczne przygotowanie. Nieznany wynik nadal wymaga dokładnego odczytu; nie uruchamia nowej inferencji.

Zakres testów: dokładne dwie historyczne odpowiedzi, odmienne poprawne formy tekstowe, uszkodzone/niejednoznaczne obiekty, scope, podstawienia dowodów, trwałe dzienniki i restart, oddzielny start SaaS, historia następcy oraz stabilny DOM interfejsu. Odpowiedzi modeli są kontrolowane. Bez nowego wdrożenia do działającego projektu i bez zewnętrznej inferencji.
