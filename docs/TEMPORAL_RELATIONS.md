# Czas, oczekiwanie i wpływ poprzednika na następcę

Studio R2.1 dodaje lokalną analizę zadeklarowanych zależności czasu do dokumentu
`lion.polyhedral.studio/v2`. Oblicza najwcześniejsze terminy dla scenariusza, bez
wykonywania zadań. Nie obserwuje zegara rzeczywistego, brokerów ani zasobów.
Przesunięcie terminu jest wynikiem modelu przy podanych założeniach, a nie
potwierdzeniem wykonania procesu. Kontrakt implementacyjny i kształt wyniku
opisuje [TEMPORAL_CONTRACT.md](../TEMPORAL_CONTRACT.md).

## Niezależne znaczenia relacji

Zawieranie (`parent_id`), poziom abstrakcji (`metadata.topology.level`), pozycja
na scenie, przepływ danych i czas są osobnymi wymiarami. Umieszczenie artefaktu
wewnątrz aplikacji nie nadaje mu czasu trwania ani nie sprawia, że czeka na
rodzeństwo. Relacja `defines` nie staje się zależnością czasową przez samą nazwę.
Do analizy czasu wchodzi wyłącznie jawne `metadata.timing` relacji. Taki opis
może towarzyszyć relacji tego samego poziomu albo relacji między poziomami;
nie zmienia jej rodzaju semantycznego, bramki ani powiązań parametrów.
Zadeklarowana zależność czasu może przekraczać granice zawierania. Wynik
`COMPLETE` takiej analizy nie oznacza jednak, że przepływ danych może ominąć
publiczny interfejs rodzica, ani nie poświadcza gotowości runtime.

Szablon `temporal` pokazuje tę niezależność wprost. Metarama i cztery zadania
mają wspólnego rodzica. Metarama ma rangę abstrakcji 2, zadania rangę 0.
Jej cztery relacje `defines` opisują odpowiedzialności, lecz nie uczestniczą
w analizie czasu. Cztery relacje między zadaniami mają `level_relation: peer`
oraz jawny warunek finish → start. Obrót sceny, zmiana odległości brył albo
grupowanie gałęzi nie zmienia wyniku obliczeń.

## Deklaracje czasu

Artefakt z czasem zadania może zawierać:

```json
{
  "metadata": {
    "timing": {
      "duration": 5,
      "unit": "s",
      "release": 0,
      "deadline": null,
      "source_ref": "docs/TEMPORAL_RELATIONS.md#przyklad-dwoch-rownoleglych-galezi",
      "description": "Zadany czas syntetycznego scenariusza, bez pomiaru runtime."
    }
  }
}
```

`duration` to nieujemny czas trwania. `release` określa najwcześniejszy start
względem wspólnego zera scenariusza; pominięty oznacza 0. `deadline` jest
opcjonalnym terminem zakończenia względem tego samego zera. Te trzy wielkości
używają jednostki artefaktu. Obsługiwane jednostki to `ms`, `s`, `min`, `h`.
Na potrzeby obliczeń przelicza się je jawnie na sekundy: 1 ms = 0,001 s,
1 min = 60 s, 1 h = 3600 s. Wartości logiczne nie są liczbami czasu.

Brak całego `metadata.timing` lub `metadata.timing: null` oznacza brak opisu
czasu. Gdy opis jest obiektem, brak `duration`, `duration: null` i jawne
`release: null` oznaczają UNKNOWN. `unit` musi być podana jawnie; nie jest
domyślnie uzupełniana sekundami. Brak albo `null`
w `deadline` oznacza brak ograniczenia terminu. Nieznany czas zadania nie jest
automatycznie zerem. `source_ref` zachowuje przesłankę deklaracji; sam zapis
referencji nie dowodzi pomiaru. Szablon oznacza wartości jako
`DECLARED_DESIGN_NOT_RUNTIME`, a źródło dokumentacji wiąże z odczytanymi bajtami
i SHA-256, gdy plik dokumentacji jest dostępny w uruchomionym pakiecie.

Relacja czasowa ma własną jednostkę opóźnienia:

```json
{
  "metadata": {
    "timing": {
      "kind": "FS",
      "lag": 0,
      "unit": "s",
      "description": "Następca może rozpocząć się po zakończeniu poprzednika."
    }
  }
}
```

Pominięty `lag` oznacza 0, `lag: null` oznacza UNKNOWN. Ujemny `lag` jest
jawnym wyprzedzeniem, np. FS z `lag = -1 s` dopuszcza start na sekundę przed
zakończeniem poprzednika. Nie oznacza ujemnego czasu trwania. Czas trwania
i terminy artefaktu muszą być nieujemne. Wszystkie liczby muszą być skończone.

## Reguły obliczania

Niech `S` oznacza start, `F` zakończenie, `D` czas trwania, `R` ograniczenie
release, a `L` opóźnienie relacji po przeliczeniu na sekundy. Każde zadanie
spełnia `F = S + D` oraz `S >= max(0, R)`.

| Typ | Ograniczenie następcy B względem poprzednika A |
|---|---|
| FS — finish → start | `S_B >= F_A + L` |
| SS — start → start | `S_B >= S_A + L` |
| FF — finish → finish | `S_B >= F_A + L - D_B` |
| SF — start → finish | `S_B >= S_A + L - D_B` |

Dla acyklicznego grafu wybierany jest najwcześniejszy nieujemny start spełniający
wszystkie wymagane ograniczenia. Przy dwóch poprzednikach FS jest to maksimum
ich zakończeń z opóźnieniami oraz własnego release. Zadania bez zależności mogą
rozpocząć się równolegle; model nie zakłada, że istnieje jeden wspólny wykonawca.

Pole `waiting` wyniku to `start - release`. Mierzy przesunięcie względem własnego
release, a nie czas bezczynności procesora ani oczekiwanie od końca wybranej
gałęzi. `drivers` wskazuje wiążące relacje czasu. Termin całego scenariusza
`makespan` jest maksimum zakończeń i jest podawany tylko wtedy, gdy wszystkie
zadania otrzymały status `SCHEDULED`. Termin `deadline` pozwala zidentyfikować
spóźnienie; nie blokuje obliczeń i nie dodaje zasobów potrzebnych do realizacji.

## Przykład dwóch równoległych gałęzi

Wybierz nowy projekt z szablonu **Czas — równoległe gałęzie i oczekiwanie** (`temporal`), a następnie
uruchom **Analizuj czas**. To w pełni syntetyczny przykład procesu badawczego.

```mermaid
flowchart LR
    A[Badanie] --> B[Prototyp]
    A --> C[Projekt testów]
    B --> D[Walidacja]
    C --> D
```

Wszystkie cztery relacje mają FS, opóźnienie 0 s oraz aktualne przypięcie rewizji
obu końców. Wszystkie zadania mają release 0. Walidacja ma zadeklarowany termin
9 s; pozostałe zadania nie mają ograniczenia deadline.

| Zadanie | Czas trwania | Start bazowy | Koniec bazowy | `waiting` |
|---|---:|---:|---:|---:|
| Badanie (`temporal:research`) | 2 s | 0 s | 2 s | 0 s |
| Prototyp (`temporal:prototype`) | 5 s | 2 s | 7 s | 2 s |
| Projekt testów (`temporal:test-design`) | 3 s | 2 s | 5 s | 2 s |
| Walidacja (`temporal:validation`) | 2 s | 7 s | 9 s | 7 s |

Walidacja czeka na oba wyniki. Projekt testów kończy się w 5 s, ale prototyp
dopiero w 7 s; dlatego walidacja startuje w 7 s. Jej `waiting = 7 s` liczymy
od własnego release 0, a odstęp między zakończeniem projektu testów a startem
walidacji wynosi 2 s. Są to dwie różne wielkości.

Zmiana scenariusza przez `duration_overrides` nie zapisuje projektu ani nowych
rewizji. Każdy poniższy wariant jest liczony niezależnie względem bazowego
projektu, a nie po wcześniejszym wariancie.

| Zmiana czasu jednej gałęzi | Start walidacji | Koniec całego scenariusza | Zmiana względem bazy |
|---|---:|---:|---:|
| Bez zmiany: prototyp 5 s, projekt testów 3 s | 7 s | 9 s | 0 s |
| Projekt testów wydłużony do 5 s | 7 s | 9 s | 0 s |
| Projekt testów wydłużony do 7 s | 9 s | 11 s | +2 s |
| Projekt testów skrócony do 1 s | 7 s | 9 s | 0 s |
| Prototyp skrócony do 3 s | 5 s | 7 s | −2 s |

Wydłużenie nie zawsze przesuwa wspólny wynik: do chwili zrównania długości
gałęzi późniejszy prototyp nadal wyznacza start walidacji. Po przekroczeniu
tej granicy to projekt testów staje się ograniczeniem wiążącym. Skrócenie
wcześniej kończącej się gałęzi nie przyspiesza walidacji, dopóki czeka ona
na drugi wynik. Dla tej konkretnej konfiguracji:

```text
start_walidacji = 2 + max(czas_prototypu, czas_projektu_testów)
koniec_scenariusza = 2 + max(czas_prototypu, czas_projektu_testów) + 2
```

Przykładowe żądanie wariantu wydłużonego projektu testów:

```json
{
  "duration_overrides": {
    "temporal:test-design": {"value": 7, "unit": "s"}
  }
}
```

W Pythonie przekazuje się je jako drugi argument
`analyze_schedule(project, request)`. W lokalnym API `POST /api/schedule`
żądanie zawiera także pole `project` i wymaga zwykłego tokenu sesji edytora.
Jednostka wariantu jest niezależna od jednostki zapisanej przy zadaniu:
`7000 ms` daje ten sam wariant co `7 s`. Wariant dotyczy tylko zadania
z jawnym `metadata.timing`; nie tworzy zadania z dowolnego elementu aplikacji.

## Niepewność i granice

Do zbioru zadań wchodzą artefakty z `metadata.timing` i końce relacji mających
timing. Koniec relacji bez zadeklarowanego czasu pozostaje UNKNOWN. Korzeń
aplikacji i metarama przykładu nie mają czasu i nie są automatycznie dodawane
do harmonogramu przez zawieranie.

Bramki są oceniane na parametrach zapisanych w analizowanym projekcie.
Analiza nie uruchamia wcześniej symulacji przepływu danych. FALSE blokuje
wymaganą zależność, a UNKNOWN pozostawia ją nierozstrzygniętą; żadna z tych
sytuacji nie usuwa po cichu relacji z grafu. Nieaktualne przypięcie rewizji
również blokuje zależną analizę. Edycja czasu zadania jest zmianą semantyczną:
po zapisaniu zmiany w artefakcie trzeba świadomie ponownie związać jego
relacje. Wariant scenariusza pozwala zbadać sam wpływ czasu bez takiej zmiany.

Cykle w jawnym grafie zależności czasu otrzymują status `CYCLE`, a zależne
zadania mogą pozostać `BLOCKED` lub `UNKNOWN`. W tym przyroście nie rozwiązujemy
cyklicznych układów ograniczeń nawet wtedy, gdy szczególny cykl mógłby mieć
rozwiązanie. Pętla semantyczna bez relacji czasu nie jest przez to odrzucana.
Wynik `PARTIAL` nie otrzymuje wymyślonego pełnego terminu zakończenia.

Nie ma tu planowania zasobów, kolejek workerów, prawdopodobieństwa trwania,
automatycznej rezerwacji, wykonywania kodu z deklaracji ani pomiaru żywej
federacji. Są jawny graf, jednostki, przyczyny ograniczeń i powtarzalny wynik
dla zadanych wartości. Istniejące limity dokumentu Studio nadal obowiązują.

## Studio jako analizowalny artefakt

Szablon `studio` opisuje nową odpowiedzialność **Czas — równoległe gałęzie i oczekiwanie**, jej plik
`src/lion_studio/temporal.py` oraz deklarowaną zależność od reguł modelu.
Lokalny interfejs HTTP ma relację z tą odpowiedzialnością. Opis modelu obejmuje
też `topology.py`. Deskryptory powstają z bieżących lokalnych bajtów przy
tworzeniu projektu; nie odczytują stanu procesów i nie aktualizują historycznego
projektu bez nowego działania użytkownika. Samo opisanie modułu czasowego
nie przypisuje czasów trwania kodowi aplikacji.
