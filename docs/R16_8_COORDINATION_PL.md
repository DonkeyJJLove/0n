# Koordynacja R16.8

Właścicielami pozostają BranchDevelopment/FleetWorkflow, istniejący sterownik
faz, broker SaaS, ArtifactRegistry i SourceWorkspace. Nowy moduł koordynacji jest
adapterem stanu i dowodów w tym przebiegu. Prompty SaaS i LOCAL zachowują LPCL 1.2.
Model proponuje; admission, zapis i uzgodnienie mają osobnych właścicieli.

## Rodzaje potrzeb

| Rodzaj | Znaczenie | Działanie |
| --- | --- | --- |
| INPUT_FILE | Brakuje wejściowego pliku | Odkryj i przypnij źródło |
| READ_RANGE | Plik jest znany, fragment nie został udostępniony | Odczytaj zakres lub kwalifikowany symbol |
| CAPABILITY | Brakuje wykonawcy | Wskaż brakującą zdolność |
| VERIFICATION | Brakuje dowodu testu | Wskaż weryfikator lub brak wykonawcy |
| OUTPUT_ARTIFACT | Plik ma dopiero powstać | Sprawdź zdolność tworzenia |
| INTENT_AMBIGUITY | Nieuzgodnione znaczenie celu | Decyzja operatora |
| UNCLASSIFIED | Historyczny lub nieokreślony brak | Wyjaśnienie, bez założenia braku źródeł |

Zakresy są związane z hashem pliku. Python zachowuje kwalifikowane symbole, np.
`FlightRecorder.configure` i `UnavailableRecorder.configure` są odrębne. Projekcja
nie zamienia rozłącznych fragmentów w pozornie ciągły kod. Pokrycie oznacza bajty
przygotowane w projekcji; potwierdzenie dostarczenia SaaS pochodzi z osobnych
receipts. Nie mierzymy zrozumienia kodu przez model.

## Budżet i kontynuacja

Pierwsza propozycja LOCAL zachowuje limit 8000 znaków pełnego promptu, korekta
12000. Ten sam renderer tworzy i mierzy LPCL, JSON, opisy, wymagany kod i narzut.
Opcjonalny kontekst może się zmniejszyć; wymagane zakresy pozostają w całości
albo powodują jawne odroczenie. Runtime mierzy tokeny przez chat template
i tokenizer tego samego serwera oraz rezerwuje miejsce na odpowiedź.

Kontynuacja wskazuje poprzednika, zachowuje cel i wymagane przypięcia oraz zapisuje
generację. Fingerprint pomija samą zmianę identyfikatora misji i szum obserwacyjny.
Powtórzenie istotnego stanu nie uruchamia nowego wysłania. Budżet generacji jest
skończony. Nowe źródło lub zdolność musi dotyczyć konkretnego braku; sama nowość
nie dowodzi zakończenia zadania. Zmiana SHA unieważnia poprzednie pokrycie.
Każdy nowy program wymaga osobnego uruchomienia operatora.

Po przekroczeniu budżetu UI może przygotować nowy program ze strategią
`DECOMPOSE_REQUIRED_CONTEXT`. Planner dostaje poprzedni plan, jego wymagane
zakresy i pomiary. Ta jawna zmiana ograniczenia pozwala przeplanować mniejsze
zadania; kolejna identyczna próba bez nowego dowodu jest odraczana. Nie zwiększa
limitu promptu ani liczby dozwolonych wywołań bieżącego programu.

Odroczenie zachowuje `reason`, `missing_artifact`, `resume_state`, `next_step`.
To zastosowanie sprawdzalnych granic przejścia i niepowtarzania tych samych dowodów,
zgodne z odczytaną architekturą ai_platform i ideą defer z Geometrii Tygrysa.
Nie jest implementacją całej matematyki publikacji ani skalibrowanym modelem
prawdopodobieństwa.

## Możliwości i dowody

Katalog przedstawia implementacje wywoływane przez ten adapter. Nie zastępuje
federacyjnego capability binding ani autoryzacji. Podmiana istniejącego pliku
wymaga aktualnych przypięć, jednoznacznych kotwic, admission właściciela,
receipts i odczytu postimage. Python ma AST parse, JSON parser, JS Node --check
przy dostępnym Node. CSS/HTML/Markdown/tekst mają kontrolę tekstową, bez deklaracji
testu składni. Polecenia modeli nie stają się programem testowym.

Recenzent otrzymuje rzeczywiste kontrole i ograniczenia. Po zapisie UI rozróżnia
uzgodniony efekt źródłowy od wyników sprawdzeń zachowania. Ogólny cel nie staje się
dowiedziony dzięki samej zgodzie SaaS lub kontroli składni. Brak ogólnego
weryfikatora jest jawny.

## Pochodzenie

Diagnoza: `LION_COORDINATION_AUDIT_R1`. Rzeczywisty debug worker miał 8226 znaków
przy limicie 8000 i nie otrzymywał kompletnych potrzebnych funkcji. Odczytany
ai_platform master: `d367e47cf4f72e450cc212908b2cdfed14ceb805`.

Źródła: `LION/codex/TIGER_GEOMETRY.md`,
`LION/architecture/v1_4/LION_PROCESS_CONTRACT_PLANE.md`,
`cyber_lion/mission_control/control_plane_reconnaissance.py` oraz jego rzeczywiści
konsumenci w Mission Control. Adapter nie kopiuje globalnego schedulera ani nie
deklaruje wykonania nieobecnych w Studio kontraktów semantycznych.
