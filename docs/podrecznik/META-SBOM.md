# Jak sprawdzić i dopuścić zmianę źródeł Studio

W **Autonomy → META-SBOM** wybierasz, czy wykonawca zmian źródeł może wykonać konkretny plan. Zatwierdzenie otwiera możliwość zapisu. Efekt sprawdzisz później w tym samym panelu, po osobnym wykonaniu planu.

![Oczekujący wniosek o zmianę pliku w demonstracyjnym Studio](obrazy/meta-sbom.png)

## Odczytaj wniosek

Jeśli zaczynasz w **Generacja**, wybierz **Zapis wstrzymany · szczegóły**. Na karcie bieżącej misji kliknij **Otwórz wniosek META-SBOM** przy właściwym pliku. Studio otworzy **Autonomy → META-SBOM**, wyszuka ten wniosek po pełnym SHA-256 i pokaże jego bieżący stan. Możesz wrócić klawiszem **Esc**. Po zakończeniu misji skrót **Zapis potwierdzony · szczegóły** prowadzi do karty ze świadectwem zapisu i skrótem zapisanego pliku.

1. Otwórz **Autonomy**, następnie **META-SBOM**. Przycisk **Odśwież stan** pobiera nowy odczyt. Zakładkę można wybrać strzałkami i otworzyć z klawiatury.
2. Sprawdź **Ochrona tej instalacji**, **Obsługa zapisów** i numer **generacji**. Odczyt dotyczy korzenia źródeł i bazy powiązanych z działającym Studio. Wnioski innego katalogu danych należy odczytać w jego własnej instalacji.
3. Przy wniosku porównaj ścieżkę, identyfikator planu, SHA-256 wniosku i szczegóły manifestu. Otwórz **Zakres, zależności i skróty pliku**, aby sprawdzić kierunek `EXECUTE` lub `RESTORE`, rodzaj operacji, względne ścieżki, metadane stanu przed i po zmianie, skróty, zależności oraz koszt plikowy. Dla odtworzenia sprawdź identyfikator odtwarzanego świadectwa. Skrót wniosku identyfikuje cały manifest. Do polecenia zatwierdzającego skopiuj właśnie ten skrót.
4. Przeczytaj proponowane zmiany w widoku źródeł lub w misji. Manifest identyfikuje oczekiwaną treść przez jej skrót. Opinia modelu i podobieństwo treści nie nadają uprawnień.
5. W razie braku odpowiedzi serwera wynik pozostaje nieznany. **Odśwież stan** pobiera dane bez powtarzania decyzji. Pusty dziennik oznacza, że w tym odczycie nie ma zdarzeń. Status aktywnej ochrony dotyczy gotowości wykonawcy.

## Podejmij decyzję

1. Przy sprawdzonym pliku wybierz **Zatwierdź wniosek** albo **Cofnij dopuszczenie**. Porównaj cel, SHA-256 wniosku i generację widoczne w formularzu.
2. W sekcji **Ręczne generowanie kodu** wybierz **Kopiuj polecenie**. Jeśli przeglądarka nie zezwala na dostęp do schowka, panel zaznaczy polecenie. Skopiuj je wtedy skrótem **Ctrl+C**.
3. Otwórz PowerShell w katalogu źródeł działającego Studio. Wklej i uruchom polecenie. Lokalny program `meta_sbom_control.py web-code` wypisze jednorazowy kod ważny przez pięć minut. Polecenie zawiera wybraną akcję, skrót wniosku i generację. Kod obowiązuje w tym samym korzeniu i katalogu danych.
4. Wróć do tego formularza i wklej wynik terminala do pola **Jednorazowy kod operatora**. Wybierz **Potwierdź decyzję**, aby wysłać ją do Studio. **Anuluj** zamyka formularz i czyści pole. Po wysłaniu sprawdź komunikat serwera oraz stan wniosku.

Jeśli Studio korzysta z niestandardowego katalogu danych, podaj opcje globalne `--root` i `--workspace` przed nazwą polecenia. Poniższy przykład dla PowerShella odczytuje stan instalacji, a następnie pozwala wpisać konkretny skrót z tabeli i wydaje kod dla tej generacji.

```powershell
$python = '.\.venv\Scripts\python.exe'
$cli = '.\meta_sbom_control.py'
$scope = @('--root', (Get-Location).Path, '--workspace', (Resolve-Path '.\workspace').Path)
$state = & $python $cli @scope status | ConvertFrom-Json
$state.requests | Select-Object path, kind, state, digest | Format-List
$digest = Read-Host 'SHA-256 sprawdzonego wniosku'
& $python $cli @scope web-code approve --digest $digest --generation $state.generation
```

Przy instalacji z paczki wheel polecenie `lion-meta-sbom` ma te same opcje co skrypt w checkoutcie. Podaj źródła i katalog danych tej samej instancji. Przykładowy odczyt z aktywnego środowiska Pythona wygląda następująco.

```powershell
$root = (Get-Location).Path
$ws = (Resolve-Path '.\workspace').Path
lion-meta-sbom --root $root --workspace $ws status
```

Możesz podjąć tę samą decyzję bezpośrednio w terminalu. Po odczycie aktualnej generacji wykonaj jedną wybraną operację. Dla zgody jest to `& $python $cli @scope approve --digest $digest --generation $state.generation`. Dla cofnięcia zmień `approve` na `revoke`. Polecenie `status` pozwala sprawdzić wynik. Komunikat o przestarzałej generacji oznacza, że inna decyzja zmieniła stan. Odczytaj aktualne wartości i ponownie oceń zakres.

**Wstrzymaj zapisy** blokuje przyjmowanie nowych wykonań i cofa oczekujące dopuszczenia do stanu `PENDING`. **Wznów obsługę zapisów** pozwala ponownie rozpatrywać wnioski. Oba polecenia terminalowe, `pause` i `resume`, wymagają aktualnej generacji. Oba dotyczą całego chronionego zakresu. Już rozpoczęte operacje mogą wymagać odczytu lub odzyskania stanu.

## Wykonaj plan i sprawdź skutek

W widoku **Generacja** stan `WAITING_META_SBOM` oznacza, że misja przygotowała kandydata i czeka na decyzję o zapisie. Na osi czasu możesz nadal oglądać ostatnią odpowiedź modelu. Panel bieżącej misji wskazuje pliki i skróty wniosków. Przejdź do wniosku dotyczącego wybranego pliku i porównaj treść kandydata z celem misji. Wniosek `PENDING` czeka na operatora. Po ręcznej decyzji sprawdź jej wynik w księdze.

Termin misji biegnie także podczas oczekiwania na operatora. Wznów zapis przed terminem. Po jego przekroczeniu serwer przy próbie wznowienia kończy misję statusem `TIMED_OUT`. W przypadku kilku plików sprawdź świadectwo każdego z nich. Misja może czekać na kolejny plan po zapisaniu wcześniejszego pliku.

Wróć do funkcji Studio, która utworzyła plan. Dla bezpośredniego planu źródłowego wykonaj ten sam plan w widoku źródeł. W misji w stanie `WAITING_META_SBOM` porównaj ścieżki i skróty wskazane przy publikacji, dopuść wymagane wnioski i wybierz **Wznów zapis tej misji**. Samo otwarcie panelu, odczyt stanu oraz zatwierdzenie w księdze nie uruchamiają zapisu ani wezwania modelu. W widoku **Pakiety zmian funkcjonalności** wróć do tego samego pakietu i wybierz **Wykonaj dokładnie ten pakiet** albo **Przywróć zmienione pliki**, zależnie od kierunku wniosków. Przywrócenie wcześniejszej zawartości wymaga osobnego planu `RESTORE` oraz decyzji dla jego skrótu.

| Stan lub wynik | Co sprawdzić |
| --- | --- |
| `PENDING`, `APPROVED`, `REVOKED` | Wniosek odpowiednio oczekuje, otrzymał dopuszczenie albo został cofnięty. Na tym etapie zapis może jeszcze nie istnieć. |
| `STALE` | Źródło lub zależność zmieniły się przed zapisem. Przywrócenie dawnych bajtów nie ożywi zgody. Odczytaj bieżące bajty i przygotuj nowy plan. |
| `CLAIMED` | Wykonawca przejął plan. Odczytaj kolejne zdarzenie i identyfikator wykonania. |
| `APPLIED`, `RESTORED`, `COMPENSATED` | Sprawdź kierunek operacji, świadectwo i osobny wynik odczytu. Kompensacja dotyczy przywrócenia stanu po nieudanym wykonaniu. |
| `NEEDS_REVIEW`, `UNKNOWN`, `VIOLATION` | Ustal, czy odczyt był możliwy i jakie bajty znajdują się pod wskazaną ścieżką. Zachowaj identyfikator wykonania i powód. |
| `NOT_OBSERVED`, `CONFIRMED` | Pierwszy wynik oznacza brak odczytu po operacji. Drugi potwierdza zgodność lokalnego stanu z manifestem w chwili kontroli. |

**Dziennik decyzji i skutków** pokazuje czas UTC i kolejność zdarzeń. Rozwiń zdarzenie, aby odczytać skrót, powód, identyfikator wykonania i świadectwa, gdy są dostępne. Późniejsza modyfikacja pliku może zmienić jego bieżący stan. Odzyskiwanie po przerwanym wykonaniu może przywrócić pliki.

## Po decyzji operatora

Po zapisie sprawdź SHA-256 odczytanych bajtów w świadectwie misji. Otwórz widok projektu na żywo, uzgodnij źródła i porównaj względną ścieżkę oraz skrót w nowej obserwacji. Generacja obserwacji projektu i generacja uprawnień META-SBOM mają osobnych właścicieli. Odświeżanie sceny, odpowiedź LOCAL i pobranie publicznej definicji projektu nie udzielają zgody na zapis.

Do potwierdzenia synchronizacji odczytaj rodzica i pliki zatwierdzonego commita, potem sprawdź bieżący commit docelowej gałęzi na serwerze przez `git ls-remote origin refs/heads/main` (dla innej gałęzi podaj jej ref). W razie przerwania między etapami odczytaj istniejące pokwitowanie, stan pliku, lokalny commit i zdalną referencję, zanim ponowisz brakującą operację. Zmiana podstawy przez inną osobę wymaga ponownego porównania zakresu, testów i decyzji dotyczącej nowego planu.

Dla zintegrowanego przeglądu misji narzędzie publikacji porównuje przedobrazy z Gitem i fizyczne bajty ze świadectwem zapisu. W środowisku z zainstalowanym pakietem wyświetl plan poleceniem `python -m lion_studio.publish_review --root '<checkout>' --workspace '<workspace>' --review '<git-review:…>' --branch main`. Sprawdź rodzica, gałąź, pełny zakres i wynik testów tej wersji. Do potwierdzenia lokalnego commita dodaj do tego samego polecenia `--approve <plan_digest>`, podstawiając dokładny wynik przejrzanego planu. Osobna opcja `--push` z tą zgodą oznacza publikację zdalną. Przy chronionej gałęzi postępuj zgodnie z jej procedurą PR. [Wykonawca publikacji](../../src/lion_studio/publish_review.py)

## Powiązanie publikacji z aktualną misją

Przy pierwszym wykonaniu zatwierdzonego planu `PROBLEM_PUBLICATION` Studio dodatkowo odczytuje trwały rekord producenta z rejestru misji. Porównuje identyfikator i epokę misji, kandydata, korzeń źródeł, dokładny plan i termin. Konsument zużywa zgodę wyłącznie w fazie `FINISHING`. Odczyt odbywa się w tej samej transakcji SQLite co zajęcie jednorazowego mandatu. Plan ręczny i osobno autoryzowane przywrócenie korzystają ze swoich dotychczasowych dowodów.

`META_SBOM_ORIGIN_UNKNOWN` oznacza brak pełnego rekordu źródłowego. `META_SBOM_ORIGIN_CHANGED` wskazuje rozbieżność lub wygaśnięcie. `META_SBOM_MISSION_NOT_FINISHING` oznacza, że operator mógł już zatwierdzić plan, ale misja jeszcze nie przeszła do wykonania albo już je zakończyła. W tym przypadku sprawdź stan misji i jej zwykłą opcję wznowienia. Odmowa pozostawia pliki bez nowego zapisu i nie zużywa zgody.

SQLite serializuje decyzje właściciela. System plików ma oddzielną transakcję wykonawczą, dziennik odzyskiwania i odczyt bajtów po zapisie. Gwarancja modelu księgi MIR-23 nie przenosi się automatycznie na dowolnego zewnętrznego autora zmian pliku.

## Zakres zaufania R1

Kontrola obejmuje wykonania i odtworzenia obsługiwane przez `SourceWorkspace` w chronionym korzeniu. Na stronie mieści się 32 wnioski i 100 zdarzeń. Przyciski **Starsze** i **Nowsze** zmieniają stronę w wybranej liście. Odczyt kolejnej strony pobiera stan bieżący. Trasy `GET /api/meta-sbom/status` i `POST /api/meta-sbom/control` wymagają tokenu sesji Studio. Dla decyzji z przeglądarki wymagany jest również nagłówek `X-Lion-Meta-Operator` z jednorazowym kodem. Kod wydaje lokalny terminal.

Granicą uprawnień operatora jest konto systemowe. Osoba z możliwością wykonywania dowolnego kodu pod tym kontem może wywołać CLI. Osoba z dostępem zapisu do bazy może wpłynąć na lokalny rejestr. Porównanie plików działa w tym samym procesie, a dziennik SQLite stanowi lokalny ślad. Niezależna atestacja odporna na manipulację wymaga zewnętrznego źródła dowodu. Wysyłki do GitHuba, niezależne programy Windows i WSL, ruch sieciowy oraz pozostałe operacje hosta pozostają poza zakresem tej wersji.

[Implementacja kontroli](../../src/lion_studio/meta_sbom.py) · [CLI operatora](../../meta_sbom_control.py) · [Testy wykonawcy](../../tests/test_meta_sbom.py)

## Badanie DO-T na danych pomiarowych

W badaniu DO-T ten sam sposób dokumentowania obserwacji i skutku powiązano z fizycznymi pomiarami. Pokwitowanie wiąże wersję obserwatora, żądanie drugiego okna, zapisaną decyzję i ujawniony później klucz. Przykład można uruchomić osobno z trzech publicznych źródeł danych. [Repozytorium i instrukcja reprodukcji](https://github.com/DonkeyJJLove/do-t-semantic-cyclometer)

