# Studio R2.1 — kontrakt lokalnej analizy czasu

Przyrost do istniejącego v2. To deterministyczna analiza zadeklarowanego grafu,
bez uruchamiania zadań, zegara rzeczywistego, zasobów ani brokerów. Zawieranie,
abstrakcja, przestrzeń i czas pozostają niezależne. Stare projekty bez nowych
pól działają bez zmian.

## Dane

Artefakt może mieć `metadata.timing = {duration:4, unit:"s", release:0,
deadline:null, source_ref:"", description:""}`. Wartości odnoszą się do wspólnego
zera scenariusza; nie są czasem ściennym. duration jest nieujemną skończoną
liczbą albo null (UNKNOWN). release >= 0, pominięte = 0 jako początek scenariusza;
jawne null = UNKNOWN. deadline >= 0 albo null/brak (brak ograniczenia).
Jednostki: ms, s, min, h; do obliczeń jawnie przeliczane na sekundy. Boolean nie
jest liczbą. source_ref to przesłanka deklaracji, nie dowód pomiaru.
Całe timing pominięte lub null oznacza brak deklaracji. Obiekt timing bez
duration oznacza zadanie o nieznanym czasie; unit musi być zawsze jawne.

Relacja może mieć `metadata.timing = {kind:"FS", lag:0, unit:"s", description:""}`.
kind: FS (finish→start), SS (start→start), FF (finish→finish), SF (start→finish).
lag jest skończony, może być ujemny (jawne wyprzedzenie), null = UNKNOWN;
pominięty lag=0. Brak timing oznacza, że relacja nie uczestniczy w analizie czasu.
Metadata nie zmienia rodzaju relacji ani przepływu danych. Końce muszą istnieć;
przypięte rewizje nadal obowiązują.

## API Pythona i HTTP

`temporal.validate_timing(project) -> issues` format taki jak walidator v2.
`temporal.analyze_schedule(project, request=None) -> result` jest czyste.
Żądanie opcjonalnie `duration_overrides:{artifact_id:{value:6,unit:"s"}}` — tylko
jawne zadania mające timing. Zmienia scenariusz, nie zapisany projekt.

POST `/api/schedule` z `{project,duration_overrides?}`; token i normalna walidacja.
Wynik:

```
{status:"COMPLETE"|"PARTIAL"|"EMPTY"|"INVALID", unit:"s", makespan:null|number,
 tasks:[{artifact_id,name,status:"SCHEDULED"|"UNKNOWN"|"BLOCKED"|"CYCLE",
         start:null|number,finish:null|number,duration:null|number,
         waiting:null|number,deadline:null|number,deadline_missed:null|boolean,
         drivers:[relation_id],reasons:[string]}],
 relations:[{relation_id,kind,status,lag_seconds:null|number,reason}],
 diagnostics:[issue],assumptions:[string],scenario:{duration_overrides:{...}}}
```

Zadania to artefakty z timing i końce relacji z timing (dla końca bez timing:
UNKNOWN). Wynik posortowany deterministycznie. SCHEDULED oznacza wynik planu.
makespan jest znany wyłącznie, gdy wszystkie zadania są SCHEDULED; częściowy
wynik nie udaje kompletnego terminu. waiting=start-release, drivers to wiążące
ograniczenia relacji. Spóźnienie wykrywane względem zadeklarowanego deadline;
nie czyni planu fizycznie wykonalnym.

Dla DAG wyznaczamy najwcześniejsze nieujemne starty z ograniczeń release i
relacji: FS startB>=finishA+lag; SS startB>=startA+lag;
FF startB>=finishA+lag-durationB; SF startB>=startA+lag-durationB.
Nieznana potrzebna wielkość nie jest zerem. Cykle zwracają CYCLE, następcy
nierozstrzygniętych zależności pozostają BLOCKED/UNKNOWN. Nie rozwiązujemy
cyklicznych układów ograniczeń w tym przyroście. Nie mylić cyklu semantycznego
z błędem całego projektu: ograniczenie dotyczy lokalnej analizy harmonogramu.

Bramki oceniane na zadeklarowanych parametrach bieżącego projektu (bez
poprzedzającej symulacji dataflow). FALSE blokuje spełnienie wymaganej relacji,
UNKNOWN pozostawia je nieznanym; nie usuwają po cichu zależności. Stare rewizje
blokują zależną analizę. Hierarchia nie dodaje automatycznych zależności czasu.
Jawne relacje czasu mogą przekraczać zawieranie: COMPLETE analizy czasu nie
oznacza wykonalności przepływu dataflow przez te granice. Przy nieznanym duration
może pozostać znany start; SS może z niego korzystać, FS wymaga znanego końca.

## Interfejs i eksport

Formularz czasu zadania w inspektorze artefaktu; formularz czasu relacji w
inspektorze relacji; przycisk „Analizuj czas”, dolna zakładka „Czas” z paskami
harmonogramu, jednostkami, przyczynami i polami scenariusza duration overrides.
Brak timingu nie dodaje go podczas oglądania. Usunięcie jawne. Edycja czasu
artefaktu jest semantyczna: zwiększa rewizję i wymaga ponownego związania relacji.
Zmiany scenariusza nie mutują projektu ani rewizji. Wynik resetowany po edycji.
Pakiet asystenta zawiera analizę czasu bazowego projektu jako osobny JSON.

Szablon `temporal` demonstruje dwie równoległe gałęzie i oczekiwanie na oba
wyniki; jawna zmiana czasu gałęzi pokazuje przesunięcie następcy i terminu.
Studio samo opisuje moduł temporal.py w swoim artefakcie.
