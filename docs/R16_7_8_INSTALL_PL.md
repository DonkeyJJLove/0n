# LION / 0!n R16.7.8 — recenzja, korekta, weryfikacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Aktualizacja dla kompletnej instalacji R16.7.7. Rozpakuj ZIP w Downloads, poza projektem.
Zatrzymaj run_studio.py przyciskiem Stop w PyCharm i zakończ broker tego projektu.
Samo zamknięcie karty przeglądarki pozostawia serwer. Instalator poda procesy blokujące zapis.

Z katalogu z APPLY_R16_7_8.py:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_8.py -Apply
```

Bez -Apply powstaje tylko plan. Instalator sprawdza cały znany stan instalacji, zachowuje
workspace, misje, konfigurację i pliki użytkownika, tworzy kopię wycofania. Konflikt kończy
operację przed zapisem. Nie wyłączaj ochrony antywirusowej, aby instalować pakiet.

Uruchom run_studio.py jako dotychczasowy użytkownik OPERATOR, odśwież UI Ctrl+F5.
Przy pierwszym starcie aplikacja przygotowuje nową przypiętą kopię brokera; zachowuje
poprzednią kopię oraz istniejący profil sesji. Panel logowania jest potrzebny tylko, gdy
brakuje sesji. Ustawienia modeli i tokeny pozostają przy dotychczasowym właścicielu.

Wybierz run_studio.py i utwórz NOWĄ misję „Dodaj pod koniec programu print ze statystykami
wykonania”. Sprawdź podgląd celu, źródeł i programu, następnie uruchom.
Dla tego precyzyjnego zadania zakres obejmuje launcher; szeroki rozwój funkcjonalności
nadal korzysta z doboru powiązanych źródeł. Jawny wybór źródeł ma pierwszeństwo.

Przebieg nowych misji: plan SaaS → worker LOCAL → kontrole aplikacji → recenzja SaaS.
Jeśli kod wymaga poprawy, worker otrzymuje uwagi oraz wyniki sprawdzeń i proponuje
jedną korektę względem oryginalnych plików. Następuje nowa kontrola i recenzja.
Zapis wymaga zatwierdzenia dokładnej wersji oraz aktualnych przypięć źródeł.
Drugi odrzucony wynik kończy misję bez zapisu. Brak dowodów, anulowanie, zmiana źródeł
lub nieznany wynik po restarcie nie powodują automatycznego powtarzania modelu.
Dotychczasowe misje nie są usuwane ani odtwarzane.

Widok pokazuje rundę 1/2 lub 2/2, pakiety kontekstu, wyniki sprawdzeń, uwagi do korekty,
archiwum odrzuconej propozycji i potwierdzenie zapisu. Pierwsza poprawna propozycja
nie wymaga dodatkowego wywołania modeli: etapy korekty jawnie przenoszą zatwierdzony wynik.

Sprawdzenia zachowania launchera obejmują sześć zakończeń programu i przekazanie argv.
To kontrolowany test sekcji __main__ na atrapach, bez uruchamiania Studio. Dowodzi
statystyk czasu procesu, nie statystyk misji. Dla pozostałego kodu testy zachowania
pozostają jawnie NOT_RUN; recenzja modelu nie zastępuje wykonanego testu.

Raport: reports/r16_7_8/validation.json. Nowa wersja jest kandydatem do testów: kontrolowane
przepływy i instalator zostały sprawdzone, ale nowa misja z rzeczywistym SaaS i lokalnym
modelem wymaga uruchomienia po instalacji w sesji właściciela Windows.
