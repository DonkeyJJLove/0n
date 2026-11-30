# R9.3 — utworzenie tury, wątku i powrót odpowiedzi SaaS

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R9.2 naprawiło odrzucanie kanonicznego JSON przed przyjęciem wiadomości. Kolejny rozpoznany stan jest inny: wiadomość ma kanoniczne `SAAS_QUEUED`, a próba transportu zwraca `WAITING_TURN_READY` bez dopuszczenia wysłania. ChatGPT nie otrzyma wtedy pytania i nie powstanie nowy wątek tylko dlatego, że lokalny gateway zapisał żądanie.

R9.3 dodaje brakujący producent tury dla dokładnego żądania oraz przekazanie ukończonego wyniku do brokera. Istniejący konsument tworzy wątek ChatGPT i zapisuje jego native bridge. Osobny mechanizm sprawdza wynik, dopiero wtedy pobiera claim i przekazuje odpowiedź. Globalna kolejka pozostaje wstrzymana. Naprawiono również normalizację identyfikatora brokera i użycie właściwego kontekstu przy zapisie bridge’a.

## Instalacja w istniejącym projekcie

Zatrzymaj Run Studio w PyCharm. Zamknij także osobne okno **LION Broker** przez **LION → Zakończ** albo X. Jest ono niezależne od procesu Studio. Rozpakuj kompletne `LION_POLYHEDRAL_STUDIO_R9_3.zip` obok projektu i w katalogu wydania wykonaj:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9_3.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9_3.ps1" -Apply
```

Cel pozostaje `C:\Users\OPERATOR\PycharmProjects\0!n`. Zwykły plan nie zapisuje projektu i nie zatrzymuje usług. Apply najpierw sprawdza właściciela OPERATOR na MOON, aktywny proces, integralność pakietu, lokalne konflikty i wszystkie plany przygotowania. Dopiero potem może zatrzymać dokładnie zweryfikowany gateway projektu przed wymianą kodu. Zachowuje zabezpieczenia R9.2 dla rzeczywistego łańcucha uv: przypięte bajty, właściciela, deklarację środowiska, konkretne powiązanie katalogowe, rodzica, argumenty i czas utworzenia procesu. Nie kończy aplikacji na podstawie nazwy Python lub numeru portu.

R9.3 zmienia przypiętą kopię mostu przeglądarkowego, jej konfigurację backendu i profil runtime. Aktualizacja rozpoznaje wyłącznie dokładne, znane poprzednie wersje oraz zachowuje ich kopie. Nie wymusza zastąpienia własnego profilu, zmienionego mostu lub lokalnie zmienionego kodu. `workspace`, historia rozmów, Git, ustawienia PyCharm, interpreter i pliki spoza manifestu pozostają zachowane. Zamknięcie starego okna brokera jest potrzebne do bezpiecznej zmiany przygotowanej kopii.

Po pomyślnym Apply uruchom dotychczasowy `run_studio.py` i odśwież Studio przez **Ctrl+F5**. Profil `runtime-services.moon-r9_3.json` uruchamia usługi dopiero z sesji ich właściciela. Sprawdź **Pokład Sterowania → Usługi** oraz **Sesja / przeglądarka**. Nowa rewizja obiegu żądania ma własną kwalifikację; sam health poprzedniej kopii mostu nie potwierdza nowej funkcji.

## Co zrobić z istniejącą wiadomością

Odczytaj jej zapisany stan i zachowaj identyfikatory żądania, gałęzi i rozmowy. Jeżeli wiadomość została już przyjęta jako `SAAS_QUEUED`, pracuj na tym samym żądaniu. Nie kopiuj jej do nowego planu wyłącznie dlatego, że w ChatGPT nie widać nowego wątku.

Po aktualizacji sprawdź sesję we własnym oknie brokera. Jeżeli wynik jednoznacznie potwierdza brak dopuszczonej próby transportu i udostępnia kontynuację, użyj działania transportu dla istniejącej gałęzi lub żądania. Nie tworzy ono kolejnego kanonicznego POST. Po dopuszczeniu próby lub przy niepewnym wyniku najpierw uzgadniaj istniejące identyfikatory. Odczyt stanu nie wysyła pytania ponownie.

`WAITING_TURN_READY` nie jest odpowiedzią modelu ani potwierdzeniem wysłania. Przyczyna może dotyczyć odszukania turnu lub bieżącej dostępności usług. Jeżeli po aktualizacji nadal nie znaleziono właściwego turnu w ograniczonym zakresie, zachowaj diagnostykę wyszukiwania i stan usługi wejściowej. Nie wznawiaj globalnego consumera i nie kasuj bazy w celu obejścia problemu.

Karta **Wątek ChatGPT: powiązany** pokazuje identyfikator wątku i bridge wyłącznie z kanonicznego dowodu wysłania. **UNBOUND** dotyczy przypięcia misji i ma odrębne znaczenie.

Nowe pytanie nadal wymaga wyboru **Modele → Odbiorca wiadomości → ChatGPT SaaS przez broker**, przygotowania planu i osobnego wykonania tego planu. Wybór modelu skonfigurowanego w gatewayu pozostaje innym kanałem. Logowanie przeprowadzasz samodzielnie w oknie swojej przeglądarki. Sam widoczny formularz ChatGPT nie poświadcza kanonicznego związania rozmowy. Wątek musi mieć dostępny konektor SentinelX, aby model mógł odczytać i ukończyć wskazaną turę. Mechanizm używa istniejącego poświadczenia mediatora DPAPI z sesji właściciela; nie wymaga nowego klucza API ani wpisywania sekretu w panelu.

## Zakres i powrót

Izolowany test rzeczywistego API i bazy potwierdził bridge, dowód wysłania, ASSISTANT oraz DELIVERED. Model, przeglądarka i zewnętrzny provider były w nim granicami testowymi; odpowiedź z sesji SaaS operatora wymaga osobnej próby. Odbiór końcowy wymaga odpowiedzi dokładnego żądania, zgodnych identyfikatorów i jej źródłowego pochodzenia. Raport wydania rozdziela regresję, próby transportu i rzeczywistą inferencję.

Rollback instalatora przywraca zarządzany kod. Przygotowana kopia przeglądarki, konfiguracja backendu, profil runtime, baza i dostarczone wiadomości mają własny zakres przywracania. Zachowaj ich kopie i logi. Nie łącz starego kodu z nowymi przypięciami bez osobnego uzgodnienia. Szczegóły: [komunikacja R9.3](R9_3_COMMUNICATION_PL.md); obsługa wyboru odbiorcy: [R9.1](R9_1_OPERATOR_PL.md).
