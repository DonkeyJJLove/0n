# LION Polyhedral Studio R4 — analiza produktowa

Data: 2026-10-16. Zakres: odczyt lokalnych wejść, istniejącego frontend R3.1, projektowanie nowych przepływów. Dokument nie jest obserwacją żywej federacji.

## Wniosek

Doprecyzowanie operatora uwzględnione w R4: broker jest niezależnym artefaktem przetwarzania, a nie nazwą providera zmieniającego pliki. Symulacje i złożone analizy przechodzą przez RoutingBroker; CoreAPI kompiluje powierzchnię CLI z definicji obiektów, geometrii, relacji i procesów. Provider plikowy jest tylko jednym z jego konsumentów.

Studio powinno połączyć trzy odrębne funkcje na tych samych identyfikatorach: projektowanie grafu i jego opisów, eksperymentowanie z deterministycznymi algorytmami oraz przekazywanie dokładnej zmiany do wykonawcy. Scena 3D jest wspólną mapą tych funkcji. LPCL Panel i Mission Control nie mogą być samymi nazwami zakładek: pierwszy zapisuje i kompiluje dokładne źródło, drugi pokazuje plan, wykonanie, odczyt rezultatu i historię.

Samopis programu powinien być zwykłym modelem Studio, zachowującym rozróżnienie między modelem własnego kodu a aktywną konfiguracją procesu. Zmiana opisu lub symulowanego parametru nie wdraża nowej wersji serwera.

## Źródła i zakres

Przeczytano treść plików orientacyjnych i projektowych `project_sources/01-00_START_HERE.md`–`24-23_EVOLUTION_EXECUTION_PROMPT.md` w zakresie opisanym przez poniższe wymagania. Pliki JSON 25–30 przeanalizowano jako indeks historyczny, owner map, source vector, coverage, routing cases i manifest. Rekordy historyczne z indeksu nie są pełnymi payloadami; nie twierdzimy, że historyczne 211 dokumentów zostało odtworzonych.

Szczegółowy odczyt objął:

- `11-10_LPCL_AND_MISSION_CONTROL.md`: LPCL1.2, kontrakty faz, oryginalny kompilator/ingress, jeden właściciel postępu.
- `13-12_AUTHORITY_ACTION_RUNTIME.md`: propozycja, decyzja, admission, wykonanie, obserwacja i reconciliacja są oddzielne.
- `07-06_SEMANTIC_LANGUAGE.md`, `08-07_CONTEXT_AND_RELEVANCE.md`, `14-13_PROVENANCE_MEMORY_AND_EVIDENCE.md`: typowane relacje, dowody, nieznane, źródła i wersje.
- `21-20_ARCHITECTURE_REQUIREMENTS.md`, `22-21_MISSION_PROGRAM_DESIGN.md`: funkcjonalna generatywność i skończone misje.
- `upload/LION_RECON_2026-10-15(1).md`: historyczny rozdział master/staging/runtime, dostępność hostów i nierozliczone handoffy. Stan dokumentu nie jest dzisiejszym live health.
- `analysis/studio_r4_inputs/LION_AUTONOMOUS_IMPLEMENTATION_R6_2026-10-13(20261016-082318)/.../LION_AUTONOMOUS_EXECUTION_PLAN_R6_2026-10-13.md`: jeden Mission Control, lokalne kandydaty i odrębne skutki.
- `analysis/studio_r4_inputs/LION_SEMANTIC_PRE_MODEL_FILTER_R1(9)/README.md`, `INTEGRATION_NOTES.md`: typowany interpreter, nie dowolne rozumienie naturalnego tekstu ani authority.
- Pakiety ON R1 oraz komunikacji holomozaikowej R2: ontologia kodu, metadrzewo i draft HMK9D jako semantyczne osie, nie samodzielny transport.

Przegląd implementacji: `src/lion_studio/web/index.html`, `app.js`, `workbench.js`, `style.css`. Dotychczasowe źródła pokazują lokalne3D, nawigację Git/design, opisy przez formularze/JSON, zapis rewizji i symulacje. Nie pokazują osobnego trwałego panelu LPCL ani zintegrowanego panelu efektów kodu.

## Rozróżnienia niezbędne w produkcie

| Obiekt | Znaczenie | Nie wynika z niego automatycznie |
|---|---|---|
| 14 ścian bryły | Role interfejsowe widoku | 14 wymiarów protokołu |
| HMK9D T/S/R/E/I/F/A/P/D | Osie znaczenia i kontekstu | Transport, scheduler, uprawnienie |
| Opis/scaffold | Reprezentacja roli, założeń, dowodów i luk | Prawdziwość twierdzenia |
| Algorytm | Ograniczona deterministyczna transformacja modelu | Inferencja AI, uruchomienie kodu |
| LPCL source + compile receipt | Dokładny program i wynik kompilacji | Rejestracja misji, start, completion |
| Niezależny broker routingu | Zestawienie funkcji deterministycznych, analiz i providerów modeli; osobny proces lub adapter | Globalne authority i przejęcie schedulera ai_platform |
| Provider zmiany kodu | Wykonawca planu w swoim zakresie kandydackim, wywoływany przez broker | Wdrożenie ai_platform lub runtime federacji |
| Receipt | Raport wykonawcy | Niezależna obserwacja całego systemu |

## Układ roboczy

Nie-modalny pokład pod sceną 3D. Otwierany z głównego paska i zamykany bez utraty kamery lub wyboru. Zaznaczony artefakt i jego wersja pozostają widoczne. Zakładki:

1. Opisy — wymagania, kontrakty, hipotezy, założenia, dowody, luki i osie9D.
2. Algorytmy — reguły transformacji, limity iteracji, symulacja i ślad.
3. LPCL — nazwa, dokładne źródło, zapis wersji, kompilacja i kontrakty faz.
4. Mission Control — binding lokalnego wykonawcy, plan zmian, symulacja, efekt i odczyt rezultatu.
5. Core API — deklarowana powierzchnia poleceń niezależna od widoku3D; wywołanie i obserwowalny wynik.

Nie używamy futurystycznych wskaźników sugerujących pomierzone CPU, agentów lub postęp. Futurystyczny charakter daje przestrzeń, hierarchia wizualna, czytelna telemetria rzeczywistych zdarzeń i mapa wspólnych obiektów.

## Przepływy użytkowe

### Opis zaznaczonego artefaktu

Użytkownik wybiera bryłę lub relację, otwiera Opisy i wiąże nowy opis z dokładnym obiektem oraz rewizją projektu/katalogu. Edytuje cel, odpowiedzialność, wejścia, wyjścia, warunki, inwarianty, hipotezy, dowody i luki. Zapis tworzy rewizję w bazie, nie zmienia źródłowego Git. Odczyt poprzedniego opisu zachowuje oryginalny target_ref. Zmiana wyboru na scenie nie przepina po cichu edytowanego opisu.

### Deterministyczny eksperyment

Użytkownik wybiera parametr źródła i celu, transformację scale/offset/clamp/threshold, opcjonalny warunek oraz limit iteracji. Może dodać kolejne reguły przez pełny JSON. Symulacja na aktualnym dokumencie projektu zwraca kandydat, input/config/output digests i trace. Kandydat jest eksportowany lub przekazywany jako dane; nie zmienia sam źródeł i nie zyskuje statusu live.

### LPCL

Użytkownik zapisuje dokładne źródło pod nazwą. Kompilacja oryginalnym, przypiętym kompilatorem zwraca CanonicalProcessIR, FleetMissionIR i PhaseExecutionContracts, source_sha256 oraz diagnostykę. Panel wyraźnie opisuje, czy wynik jest kanoniczną kompilacją, czy brakuje integracji. Nie ma fikcyjnego przycisku 'uruchom federację', gdy runtime jest NOT_BOUND. Źródło można przygotować i kompilować bez gotowego późniejszego runtime.

### Materialny kandydat kodu

Użytkownik tworzy binding do katalogu należącego do lokalnego brokera Studio. Wprowadza ścieżkę względną i nowe bytes kodu, dla istniejącego pliku podaje jego odczytany before_sha256. Proponuje plan z intencją. Panel pokazuje diff, piny, fazy i ramkę semantyczną9D. Symulacja planu sprawdza warunki bez zapisu. Osobne wykonanie przesyła dokładny plan_id/digest/generację do brokera; broker zapisuje bytes, odczytuje je i utrwala receipt. Historia po restarcie pozostaje dostępna. Operacja dotyczy kandydackiego worktree, nie produkcyjnego repo.

### Core API

Użytkownik może wykonać ten sam deterministiczny przypadek z katalogu poleceń bez zależności od wyboru bryły, obracania kamery lub innych interakcjiGUI. Edytuje argumenty, podaje dokument projektu tam, gdzie wymagany, wywołuje provider i widzi wynik oraz pochodzenie. Pipeline ma ograniczony zbiór kroków i jawny wynik każdego kroku. Ten widok jest narzędziem inspekcji istniejącego core, nie drugim schedulerem.

## Kryteria odbioru frontend

- Pokład otwiera się i zamyka klawiaturą; scena pozostaje widoczna i interaktywna.
- Opis konkretnej relacji zapisuje relation_id, opis bryły artifact_id; nie zamienia ich przypadkowo po zmianie wyboru.
- Niezapisany tekst panelu pozostaje po przejściu do drugiej zakładki.
- Treść źródeł, etykiet i błędów jest renderowana jako tekst, bez wykonywania HTML.
- Zapis stale rewizji powoduje widoczny konflikt, nie ciche nadpisanie.
- Symulacja pokazuje qualification=SIMULATION_ONLY i rzeczywisty trace.
- Kompilacja LPCL pokazuje exact source digest i wynik rzeczywistego kompilatora; nie oznacza misji jako COMPLETE.
- Plan brokerowy ma pinned digest i generation; wykonanie wysyła dokładnie te wartości, a odrzucony stale plan pozostaje odrzucony.
- Po wykonaniu można ponownie odczytać receipt i rzeczywiste hashes plików.
- Brak bindingu federacyjnego jest opisany jako NOT_BOUND; historyczny port lub dokument nie zmienia tego statusu.
- Przy1200×800 i1440×1000 dostępne są wszystkie zakładki oraz przewijanie formularzy; brak poziomego ucięcia krytycznych przycisków.

## Zalecana kolejność dalszego rozwoju

Najpierw bieżący upgrade z trwałymi opisami, indeksami, algorytmami, kompilatorem i lokalnym efektem kandydackim. Następnie osobny adapter źródłowo związany z istniejącym Mission Control — odczyt stanu i eksport programów. Dopiero po uzgodnieniu rzeczywistej ścieżki ownera/admission można włączyć zdalny runtime. Wymiana samej nazwy endpointu nie jest tą integracją.
