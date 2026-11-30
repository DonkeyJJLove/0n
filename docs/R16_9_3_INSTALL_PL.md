# R16.9.3 — instalacja poprawki workera

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagana baza: R16.9.2 (`0.16.9.post2`). Nowa wersja: `0.16.9.post3`; panel `16.9.3-rc1`.

Zatrzymaj Studio przyciskiem Stop w PyCharm oraz broker tego projektu. Rozpakuj `LION_FIX_R16_9_3.zip` do Downloads. W folderze zawierającym `APPLY_R16_9_3.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_3.py -Apply
```

Bez `-Apply` otrzymasz plan. Instalator sprawdza zgodność plików, tworzy kopię, zapisuje manifest na końcu i zachowuje workspace, misje oraz ustawienia modelu i sesji. Nie kończy procesów samodzielnie. Weryfikacja bazy pomija jeden historyczny wykluczony fixture HTML; paczka go nie zawiera. Nie są wymagane wyłączenia ochrony antywirusowej.

Uruchom Studio i odśwież panel przez Ctrl+F5. Sprawdź wersję `16.9.3-rc1`.

Przygotuj nową misję z dotychczasowym opisem i tym samym plikiem: **Rozpisz lokalnie**, a po gotowym zarysie **Uruchom flotę**. Poprzednia misja pozostaje w historii z oryginalnym błędem; instalator jej nie przepisuje ani nie uruchamia ponownie. Błąd przedstawiony w zgłoszeniu wystąpił już po poprawnym planie SaaS.

Oczekiwany przebieg: propozycja workera → sprawdzenie dokładnej kotwicy i kodu → recenzja SaaS → zapis przez właściciela źródła → odczyt zapisanych bajtów. Jeżeli model ponownie prześle pojedynczą dodatkową warstwę kodowania, dziennik pokaże jej odczyt i potwierdzenie kotwicy. Rzeczywisty brak fragmentu lub wiele dopasowań zatrzyma zadanie z konkretną przyczyną; zadanie i dron nie pozostaną w stanie pracy.

W poleceniu „print na końcu uruchomienia” warto odróżnić moment startu serwera od momentu jego zakończenia. Plan z tego zgłoszenia wybrał zapamiętanie czasu startu oraz wydruk po powrocie `main()`. Ponieważ `main()` uruchamia serwer, wydruk pojawi się po zakończeniu jego działania. Ta poprawka nie zmienia znaczenia historycznego planu.

Raport testów i ograniczenia są w `reports/r16_9_3/validation.json`. Testy używają utrwalonej odpowiedzi workera i kontrolowanych providerów. Pełny nowy obieg z kontem SaaS wymaga próby po instalacji.

Cofnięcie plików aktualizacji: uruchom ten sam instalator z `-RollbackBackup` i pełną ścieżką kopii wskazaną po instalacji. Bez `-Apply` wyświetli plan; z `-Apply` przywróci pliki. Przed cofnięciem zatrzymaj Studio i broker. Historia misji nie jest usuwana.
