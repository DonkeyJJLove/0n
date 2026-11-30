# R16.6.3 — naprawa rzeczywistej blokady ingressu

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Ta paczka aktualizuje zweryfikowane instalacje R16.6.1 albo R16.6.2. Zawiera również poprawki oczekiwania na start usług i sprawdzania komentarzy z R16.6.2; nie trzeba instalować jej osobno.

## Instalacja

1. Zatrzymaj `run_studio.py` przyciskiem Stop w PyCharm. Poczekaj na zakończenie procesów należących do Studio.
2. Rozpakuj ZIP poza projektem, np. w Downloads. W PowerShell przejdź do katalogu zawierającego `APPLY_R16_6_3.py`.
3. Wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6_3.py -Apply
```

4. Uruchom `run_studio.py` z projektu i odśwież interfejs przez Ctrl+F5. Pierwszy start przełączy wyłącznie rozpoznane konfiguracje na nową, przypiętą kopię brokera. Zachowa poprzednią kopię i konfiguracje. Sesja ChatGPT pozostaje w istniejącym profilu.

Bez `-Apply` skrypt pokazuje plan. Instalator nie zatrzymuje procesów. Przy własnych zmianach w zarządzanych plikach zgłasza konflikt i niczego nie nadpisuje. Nie uruchamiaj pliku `.py` przez `powershell -File`.

## Co było zepsute

Rzeczywista próba utworzenia wątku zatrzymała się przed wysłaniem:

`EXACT_TURN_LOOKUP_NONADVANCING_SEQUENCE_NO_ATTEMPT_ADMITTED`

Działający ingress zwrócił 1118 zdarzeń, ale tylko 1102 różne numery `seq`. Odtwarzanie licznika przy jego restartach opiera się na rekordach tur, a historia zdarzeń pozostaje w pliku. Starsze numery mogą się więc powtarzać. Broker błędnie wymagał ścisłego wzrostu wewnątrz strony historii.

Nowy odczyt bada całą otrzymaną stronę, wyznacza największy numer do następnego odczytu i osobno sprawdza tożsamość tury. Zachowuje odmowę przy dwóch turach jednego żądania, złych identyfikatorach, niedziałającym filtrze `after`, przekroczeniu limitów oraz niepewnym wysłaniu.

Naprawiono też jawne wznowienie konkretnego żądania po tej rozpoznanej odmowie. Wymaga ono zapisanego, zgodnego potwierdzenia zerowej liczby wysłań i nie tworzy nowej rozmowy kanonicznej. Odczyt stanu ani uruchomienie aplikacji nie wysyłają historycznych misji.

## Ponowna próba misji

Misja ma limit 10 minut od aktywacji. Jeżeli stara próba pokazuje `TIMED_OUT` albo `DEVELOPMENT_TIME_BUDGET_EXHAUSTED`, przygotuj nową misję dla wybranego pliku i jawnie ją uruchom. Aktualizacja nie przedłuża zapieczętowanego limitu starej misji.

Dla testu komentarza wybierz plik, tryb IMPLEMENT i polecenie `Dodaj w kodzie komentarz: "Cześć".`. Oczekiwany przebieg: rzeczywisty wątek ChatGPT w projekcie → odpowiedź przez SentinelX/MCP → zlecenie do lokalnego modelu → sprawdzenie komentarza i niezmienionego AST → zapis przez właściciela źródeł. Okno logowania służy tylko do logowania.

## Granica potwierdzenia

Nowy odczyt sprawdzono na rzeczywistym ingressie Windows: stara implementacja odrzuca tę historię, nowa kończy odczyt i poprawnie stwierdza brak tury bieżącego żądania. W tym sprawdzeniu wykonano wyłącznie GET, bez tworzenia tur i bez wysyłania do SaaS.

Testy kontrolowane sprawdzają tworzenie wątku, utratę potwierdzenia, korelację odpowiedzi, lokalnego workera i zapis. Pełny natywny przebieg nowego brokera przez ChatGPT pozostaje do potwierdzenia po instalacji tej wersji. `READY` usług nie jest dowodem takiego przebiegu.
