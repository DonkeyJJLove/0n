# R16.9.45 · koordynacja modeli i właścicieli narzędzi

Zmiany dotyczą mechanizmu rozwiązywania zadań, niezależnie od przykładowej modyfikacji manipulatora. Nie zawierają gotowej odpowiedzi ani poprawki CSS/JS do tego zadania.

## Przebieg

1. Pełne polecenie operatora, kontekst i zamrożone kryteria trafiają do komunikatu LPCL 1.2. Model proponuje obowiązki pracy i obserwacji wyniku.
2. Osobna rola ocenia przyszły plan. Jej mały, typowany port zwraca werdykt i uzasadnienie albo wskazuje zachowany kontekst do odczytu. Właściciel wiąże opinię z dokładnym hashem planu. Opinia pozostaje w klasie INFER.
3. Negatywna ocena wraca do projektanta korekty. Może on poprawić tylko wskazane istniejące rekordy lub dodać brakujące obowiązki. Może zmienić także ich błędną kategorię. Pełne znaczenie obowiązków pozostaje w wejściu; nie trzeba ponownie generować całego planu. Zmieniony plan wymaga oddzielnej oceny.
4. Koordynator wybiera konkretny obowiązek, model wykonawczy i zakres plików. Metadane właściciela z wyboru UI lub `source.discover` umożliwiają wskazanie małego pliku jako `CURRENT_FILE`. Właściciel przechwytuje rzeczywiste bieżące bajty i hash. Większe pliki wymagają rzeczywiście zaobserwowanego zakresu.
5. Worker proponuje zmiany. Właściciel waliduje je i zachowuje wspólnego kandydata. Sam kandydat lub niezmieniona migawka nie uruchamia automatycznego tworzenia raportu; ta rola wymaga wyników rzeczywistych narzędzi danych lub aktualnych sprawdzeń.
6. Sprawdzenia wykonują zarejestrowani właściciele narzędzi na konkretnym kandydacie. Recenzent ocenia kod i wyniki; propozycja testu i wypowiedź modelu nie są dowodem PASS. Zapis nadal wymaga istniejącego kontraktu właściciela źródeł i potwierdzenia odczytu po zapisie.

## Zachowana pamięć i granice

- Oryginalne odpowiedzi modeli, transport, źródła, obserwacje i odrzucone propozycje pozostają w archiwum misji. Sterujący błąd i powtórzony odczyt nie stają się nową wiedzą.
- Zgłoszona potrzeba wejścia workera blokuje powtarzanie tego samego zlecenia bez nowego materiału lub jawnej korekty zakresu.
- Niezależne wyniki danych mają osobne tożsamości. Budowa drugiego wyniku nie może nadpisać pierwszego. Końcowa ocena obejmuje wszystkie zadeklarowane wyniki.
- Odmowa rozmiaru przed wysłaniem jest odróżniona od nieznanego wyniku wysyłki. Nieznanej wysyłki nie ponawia się automatycznie. Przy dopuszczalnym przejściu do LOCAL zachowane są pełne wymagane dane.
- Limity programu, kontekstu i transportu pozostają skończone. Nowe moduły nie zwiększają budżetu ani nie nadają modelowi uprawnień do wykonania narzędzi.

Wyniki regresji, rzeczywistych wywołań i niezależnej obserwacji zachowania znajdują się w raporcie dołączonym do wydania. Ich zakres nie jest deklaracją rozwiązania każdego możliwego zadania ani sprawdzenia wszystkich funkcji aplikacji.

## Wykonanie zatwierdzonego planu

Nowe misje z oceną planu otrzymują politykę `DECLARED_SOURCE_WORK_V1`. Właściciel przekazuje zadeklarowane przez model jednostki pracy do workerów z dokładnym identyfikatorem, opisem zadania i zakresem plików. Domyślne miejsce wykonania to LOCAL; `default_worker_provider` w API dopuszcza także SAAS. Parametry te są częścią dopuszczonego programu. `COORDINATOR_WORK_V1` zachowuje jawne wybieranie każdego zlecenia przez koordynatora i służy zgodności z wcześniejszym protokołem.

Rezerwacja zlecenia zużywa zwykły krok programu. Dla tej samej wersji obowiązku automat wykonuje najwyżej jedną próbę; błąd lub propozycja bez zmian wracają do koordynatora i nie wywołują automatycznego ponowienia. Zmieniony obowiązek wymaga nowej oceny planu. Propozycja workera nie zamyka dowodu, a niewykonane zależności nadal blokują zlecenie.

Przy zbyt dużym widoku ogólnego koordynatora LOCAL właściciel może użyć jawnej nawigacji po archiwach przed dopuszczeniem wywołania. Pełne polecenie, kontekst operatora, zamrożone kryteria, wybrany literalny fragment źródła i zakres gramatyki są zachowane. Pozostałe archiwa są oznaczone jako nieodczytane. Nie zwiększa to limitu 30 000 znaków ani kontekstu modelu.

## Sprawdzenia modułów Python

Ograniczony checker potrafi sprawdzać próbki funkcji w zamkniętym grafie przypiętych plików `.py`: skalarne stałe modułów, import nazwanej czystej funkcji z innego przypiętego modułu, aliasy, domyślne parametry, nazwane argumenty wywołań pomocniczych oraz proste f-stringi. Źródła są przekształcane do ograniczonego IR. Checker nie importuje kodu projektu, nie uruchamia jego obiektów kodowych i nie korzysta z mechanizmu importów Pythona. Zależności muszą należeć do przypiętego wejścia i mieć zgodne hashe; obowiązują wspólne limity rozmiaru, liczby kroków, wywołań, głębokości i wartości.

Pozostają niedopuszczone m.in. moduły zewnętrzne, dynamiczne wywołania, importy cykliczne, formatowania z format-spec oraz efekty na poziomie modułu. Niedostępność checkera opisuje granicę obserwatora, a nie dowodzi błędu kandydata.

Duży plik zadeklarowany w planie może otrzymać jeden początkowy odczyt o limicie 4000 znaków. Następny worker używa rzeczywiście zaobserwowanych współrzędnych tej strony. Dalsza eksploracja wymaga odrębnego wyboru; automat nie przewija w ten sposób całego projektu. Odczyt wejścia nie jest wykonaniem pracy ani dowodem osiągnięcia celu.
