# Od artefaktu na scenie do wyniku misji

Punktem wyjścia jest zapisany projekt wybrany z listy w nagłówku. Zaznaczenie obiektu ustala kontekst inspektora i działań dostępnych w **Manual**. **Autonomy** udostępnia połączenia, rozmowy, misje i stan wykonawców. Do odtworzenia przykładów sceny wystarcza projekt `demo` z [instrukcji startu](START.md).

## Scena i struktura

Przy selektorze projektu wybierz **Na żywo** albo **Historia**, aby otworzyć **Zgodność ze źródłami**. Przycisk wskazuje bieżący tryb i stan pomiaru. Numer `gN` identyfikuje odczyt konkretnego projektu i zakresu. W oknie wybierz **Uzgodnij teraz**, następnie przejrzyj **Różnice** i zweryfikuj konkretną ścieżkę. Po przeniesieniu pliku w IDE sprawdź nazwę i katalog docelowy. Zdarzenie o zmianie uruchamia weryfikację, a potwierdzenie daje kolejny odczyt. Przy niepełnym pomiarze sprawdź jego ograniczenia przed podjęciem decyzji o usunięciu pliku. Liczba obiektów widocznych na stronie sceny opisuje stronicowanie.

**Otwórz historię** służy do oglądania zapisanego kontekstu. **Wróć na żywo** ponownie wybiera bieżącą obserwację. Przy otwartym edytorze zachowaj własną treść i porównaj ją z nową wersją podstawy przed zapisaniem. Polecenie **+ Źródła z katalogu** jawnie dodaje źródła do projektu. Rejestrację źródeł oraz zgodę operatora na wykonanie zmiany opisuje [procedura META-SBOM](META-SBOM.md).

Pojedyncze kliknięcie bryły lub pozycji w drzewie zaznacza artefakt. Dwuklik otwiera jego wnętrze. W inspektorze widać nazwę, rodzaj, opis odpowiedzialności i zagnieżdżenie. Zakładki ścian, parametrów, relacji i źródeł prowadzą do informacji o wybranym obiekcie. Nawigator 3D pozwala ustawić widok i poruszać kamerą. Drzewo po prawej ułatwia wybór obiektu przykrytego przez inne bryły.

Wybierz **＋ Artefakt**, podaj nazwę, rodzaj i obiekt nadrzędny, opisz odpowiedzialność, a następnie zatwierdź formularz. **↗ Relacja** służy do łączenia artefaktów. Przy modelowaniu przepływu danych wybierasz producenta, konsumenta i ich porty. Typy danych, jednostki, kierunki portów i rewizje uczestniczą w walidacji. Relacja semantyczna może wskazywać dwa artefakty bez portów.

![Formularz nowego artefaktu z nazwą, rodzajem, obiektem nadrzędnym i odpowiedzialnością](obrazy/nowy-artefakt.png)

### Wybór do Manual po symulacji

W widoku LIVE wskaż plik albo jego funkcję w otwartym wnętrzu. Otwórz **Manual → Rozwój → Generacja** i poczekaj na zweryfikowaną tożsamość artefaktu. Możesz również użyć **Wybierz artefakt** w Manual. Powrót do nadrzędnej perspektywy nie wymaga zapisywania projektu. Przy powrocie z wnętrza pliku wynik symulacji zostaje zachowany, a kamera wraca do nawigacji; odtwarzanie otwórz ponownie jawnie. Samo przygotowanie programu nie uruchamia modelu ani nie dopuszcza zapisu źródeł.

Jeśli w czasie rozpoznawania zmieniła się generacja lub SHA-256 wybranego źródła, sprawdź komunikat, wróć na żywo i jawnie wybierz bieżący artefakt. Stare wskazanie pozostaje historyczne; przy braku potwierdzonych bajtów nie przygotujesz nowej misji dla tego pliku. Zapisany przebieg symulacji zachowuje własne przypięcie.

## Walidacja, symulacja i czas

**Sprawdź model** sprawdza strukturę projektu. W zakładce **Walidacja** odczytasz błędy i ostrzeżenia dotyczące bieżących połączeń. **Symuluj** oblicza przebieg modelu, uwzględniając bramki i powiązania parametrów. W przykładzie demonstracyjnym odbiorcy z niespełnionym lub nierozstrzygniętym warunkiem pozostają zablokowani. Widoczny wynik `CONVERGED_WITH_BLOCKS` zawiera liczbę kroków i listę rezultatów. Polecenie **Analizuj czas** służy do badania scenariusza czasowego. Symulację można wykonać bez aktywnego modelu generatywnego.

Aby prześledzić proces w pliku Python, zaznacz artefakt na scenie i wybierz **Symuluj**. Możesz również otworzyć plik w panelu **Pliki** i wybrać **Symuluj ten plik**. Dla odnośnika takiego jak **↗ run_studio.py** Studio sprawdza plik wskazany przez ten odnośnik w przypiętej generacji projektu. Przy zmianie treści albo braku potwierdzonego odczytu zobaczysz przyczynę w konsoli.

Zakładka **Symulacja** otwiera się automatycznie. Na scenie i w dzienniku odczytasz bieżący krok. Możesz zatrzymać odtwarzanie, przejść do następnego kroku, wskazać pozycję suwakiem lub otworzyć wiersz źródła. Zapis przebiegu zawiera kwalifikację modelu i SHA-256 źródła. W **Założeniach scenariusza** możesz wybrać wynik nierozstrzygniętego warunku i przeliczyć przebieg dla tej samej wersji pliku. Na przykład w `run_studio.py` wybór gałęzi w `launch` prowadzi do uruchomienia serwera w modelu albo do otwarcia strony istniejącej instancji. Przebiegi można odczytać z lokalnego zapisu. Rzeczywisty rozruch serwera oraz wynik sond sprawdzisz osobno w **Nadzorze Studio**.

Podczas odtwarzania w widoku 3D opcja **Śledź relację** prowadzi kamerę od kroku do kroku. Strzałka wskazuje kierunek między podpisanymi końcami bieżącej relacji. W `run_demo.py` ostatni krok pokazuje wywołanie z modułu `run_demo.py` do `lion_polyhedral.demo.main`. Możesz zatrzymać odtwarzanie i wybrać wiersz dziennika, aby obejrzeć tę relację. Wyłącz **Śledź relację**, aby swobodnie poruszać kamerą.

![Zakładka Symulacja z wynikiem obliczeń demonstracyjnego grafu](obrazy/symulacja.png)

## Źródła, wersje i zapis

**Architektura / Git** udostępnia indeksowanie lokalnych źródeł i przeglądanie katalogów architektury. Sprawdź źródło, zakres indeksu, rewizję i pominięcia zanim wykorzystasz relację w dalszej analizie. **Edytor źródeł** i **Dokumentacja** służą do pracy z treścią, a **Funkcjonalności** umożliwiają zebranie plików i obiektów w jednym zakresie, zapisanie migawki oraz porównanie dwóch migawek. **Baza artefaktów** udostępnia rekordy i ich rewizje.

**Zapisz** utrwala projekt i jego rewizję. Przy konflikcie zapisu odczytaj najnowszą rewizję i uzgodnij różnice. **Cofnij** działa na lokalnej edycji. Przywrócenie wcześniejszej utrwalonej rewizji tworzy kolejną pozycję historii. W **Projekty / archiwum** można zarządzać widocznymi projektami. W **Bazie artefaktów** samo wybranie projektu i polecenie **Ustaw bieżący projekt jako startowy** wywołują różne operacje.

**Eksportuj** zapisuje dokument projektu jako JSON. **Importuj** służy do wczytania dokumentu, sprawdzenia go i zapisania jako osobnego projektu. **Pakiet asystenta** tworzy ZIP z projektem i dostępnymi danymi towarzyszącymi. Dobierz rodzaj eksportu do odbiorcy i sprawdź jego zawartość przed udostępnieniem. Odtworzenie całego stanowiska wymaga także spójnej kopii jego danych i profili.

W oknie **Zgodność ze źródłami** wybierz **Eksportuj definicję**, aby przygotować przenośny dokument `lion.project-definition/v1`. Obejmuje tożsamość projektu, geometrię, opisy, porty, grupy i relacje. Przejrzyj treść opisów przeznaczonych do publikacji. Eksport pomija operacyjne metadane, załączniki, wartości parametrów i dowody źródłowe. **Importuj definicję** wczytuje ten format do projektu o wskazanym identyfikatorze i oczekiwanej rewizji. W nowym workspace oczekiwana rewizja wynosi 0. Kolizję rozwiąż po ponownym odczycie projektu. Identyczny import zwraca `UNCHANGED`. [Format i walidacja](../../src/lion_studio/project_definition.py)

## Rozmowa z lokalnym modelem

Otwórz **Autonomy → Broker 0!n**. W polu **Funkcja w Autonomy** wybierz **Rozmowa LOCAL**. Wybierz zapisany wątek albo **＋ Nowy wątek**, wpisz tekst w polu `message` i użyj **Wyślij**. **Podgląd** pozwala zobaczyć przygotowany plan. **Odczytaj stan** pobiera wynik tego samego wywołania. Do dalszego sprawdzania zachowaj identyfikatory sesji oraz żądania.

![Rzeczywisty formularz Rozmowa LOCAL na odłączonym stanowisku demonstracyjnym](obrazy/broker-local.png)

Zrzut przedstawia świeży workspace demonstracyjny bez podłączonych wykonawców. Na skonfigurowanym stanowisku wykonano osobną próbę przez tę samą funkcję. Zadanie „Oblicz 23 + 19” dało odpowiedź „Wynik dodawania 23 i 19 to 42.”. Odczyt osi czasu potwierdził jedną pozycję, stan transportu `DELIVERED` i stan wywołania `COMPLETED`. To wynik pojedynczego wywołania LOCAL.

Dla funkcji prowadzącej do SaaS sprawdź **Połączenie SaaS / LOCAL**. Gdy zobaczysz `LOGIN_REQUIRED`, zaloguj się w oknie tej integracji i ponownie sprawdź stan. Powiązanie powrotnej odpowiedzi potwierdza historia właściwego żądania i wątku.

## Uruchomienie misji

Przypisanie ról do modeli, powiązanie drona z workerem, odczyt stosu zadań, odzyskiwanie po odmowie i wznowienie tej samej misji opisuje [Praca z agentami w Studio](AGENTY.md).

1. Zaznacz artefakt na scenie. Wejdź w **Manual → Rozwój → Generacja**.
2. W polu **Oczekiwany rezultat** opisz zmianę albo wynik, który można sprawdzić. Przykład dla projektu ćwiczeniowego: „Wskaż relacje wychodzące z zaznaczonego producenta i ich odbiorców”.

   **Pełny cel UTF-8:** wklej tekst lub wybierz plik .md/.txt w polu importu. Studio pokazuje liczbę znaków Unicode, bajtów i SHA-256. Limit nowego, jawnie przypiętego celu: 65 536 znaków i 131 072 bajty UTF-8; przekroczenie blokuje przygotowanie zamiast obcinać tekst. Plik powyżej limitu nie zastępuje celu. „Przygotuj program” wiąże pełny cel i jego skrót; edycja po przygotowaniu blokuje uruchomienie starego programu. Historia poprzednich misji pozostaje niezmieniona; cel bez przypięcia o długości dokładnie 6000 znaków może być niekompletny i nie jest podstawą automatycznej kontynuacji. Przygotowanie nie dowodzi dostarczenia pełnego kontekstu konkretnemu modelowi; nadal obowiązują bramki pojemności i transportu.
3. Wybierz koordynatora. **Koordynator LOCAL** określa wykonawcę pierwszego kroku. Późniejsze role zależą od zatwierdzonego programu i dostępnych połączeń.
4. Wybierz **Przygotuj program** i przeczytaj zakres oraz przypięty obiekt. Polecenie **Uruchom w tle** rozpoczyna wykonanie.
5. Otwórz historię w **Manual → Rozwój**. **Odczytaj wywołanie** odświeża obserwację konkretnego przebiegu. W dzienniku sprawdź osobno wykonawcę, odpowiedź, walidację, zmianę i odczyt efektu. **Eksportuj dziennik JSON** utrwala materiał do dalszej analizy.

## Rozmowy R24 w osobnej bazie

Narzędzie `r24_conversations.py` uruchamiane z katalogu projektu odczytuje wcześniejszą spójną bazę R24 i potrafi prowadzić lokalne rozmowy w osobnej bazie roboczej. Utwórz bazę przykładową, zapisz wiadomość i odczytaj ją z nowego procesu:

```powershell
$py = '.\.venv\Scripts\python.exe'
$db = '.\proba-r24.sqlite3'
& $py -B .\r24_conversations.py --db $db init
& $py -B .\r24_conversations.py --db $db create --id demo-1 --key create-1 --title 'Próba'
& $py -B .\r24_conversations.py --db $db append demo-1 --key msg-1 --text 'Pierwszy wpis' --context-file .\r24_conversations.py
& $py -B .\r24_conversations.py --db $db messages demo-1
& $py -B .\r24_conversations.py --db $db events demo-1
```

W przykładzie plik CLI dostarcza powtarzalny kontekst do wyliczenia skrótu. Własne rozmowy powinny używać odpowiedniego pliku kontekstu lub jego sprawdzonego SHA-256. Zdarzenie `PERSISTED` potwierdza zapis w tej bazie. Do weryfikacji inferencji użyj osobnej drogi przez Broker. Zapis R24 wymaga bazy przygotowanej przez `init`. Polecenia `verify` i `list` umożliwiają odczyt zgodnej kopii archiwalnej.

Podstawa opisu: [interfejs sceny](../../src/lion_studio/web/index.html), [sterowanie projektem](../../src/lion_studio/web/app.js), [Broker](../../src/lion_studio/web/communication-devices.js), [obsługa misji](../../src/lion_studio/web/problem-solving.js), [R24](../../r24_conversations.py).
