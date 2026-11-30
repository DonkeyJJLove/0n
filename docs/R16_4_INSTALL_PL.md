# R16.4 — nawigacja katalogu i sesja SaaS w tle

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wymagany zainstalowany R16.3. Paczka zawiera kod źródłowy, bez plików wykonywalnych.

Odnośnik ↗ pliku w nawigatorze jest sprawdzany względem przypiętego katalogu i wiązany z rzeczywistym węzłem. Zmiana widoku nie wymaga zapisu projektu; rzeczywiste edycje i szkice nadal go wymagają. Historia misji korzysta z tożsamości węzła katalogu. Projekcja dużej gałęzi rezerwuje stały rozmiar koperty misji, więc dopisanie mission_id nie zmienia wybranych reprezentantów. Prompt rezerwuje miejsce dla kontraktu transportowego; plan ogólny jawnie opisuje niepełny zakres kodu.

Pełne okno Mission/LPCL pozostaje ukryte. Wyłącznie jawne Logowanie otwiera osobne okno z istniejącym rendererem SaaS i tym samym profilem. X ukrywa logowanie i przenosi renderer do pracy w tle. Nawigacja do projektu nie pokazuje okna. Konsument kolejki pozostaje wyłączony; zapytanie wymaga jawnego startu określonej misji.

Dokładny dotychczasowy profil z włączonym autostartem przechodzi przygotowanie nowego runtime w tle. Zmieniony lub wyłączony profil nie jest automatycznie zastępowany. Profil, sesja logowania, workspace i źródła poprzednika są zachowane; znane konfiguracje mają kopie przed zmianą.

## Instalacja

Zatrzymaj Studio w PyCharm. Zakończ broker tego projektu przez jego menu Zakończ (X tylko ukrywa okno). Rozpakuj ZIP w Downloads, poza projektem. W katalogu z APPLY_R16_4.py uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_4.py -Apply
```

Bez -Apply powstaje wyłącznie plan. Instalator sprawdza cały znany manifest i nie nadpisuje własnych zmian. Jeśli wykryje procesy, zakończ wskazane instancje projektu; nie stosuj innego interpretera ani wymuszenia. Potem uruchom dotychczasowe run_studio.py i odśwież aplikację Ctrl+F5.

W UI wskaż plik albo odnośnik ↗, otwórz Backend / komunikacja → Funkcje → Rozwój gałęzi, wpisz cel i wybierz Podgląd promptu, następnie Zaplanuj w tle. Nie trzeba otwierać panelu Electron. Logowanie służy tylko do odnowienia sesji. Połączenie w tle zachowuje transport Node/Electron + MCP. READY nie dowodzi utworzenia wątku ani dostarczenia odpowiedzi.

## Zakres weryfikacji

Raport WYNIK_TESTOW.json zawiera wyniki regresji. Okno sprawdzono na dokładnie przekształconym źródle Electron z kontrolowanymi granicami systemowymi, nie na natywnym Windows. Przepływ na rzeczywistym server.py sprawdzono z produkcyjnym serwerem i Hubem oraz kontrolowanym zewnętrznym właścicielem runtime. Nie wysłano prawdziwego pytania do SaaS. live_saas_roundtrip=NOT_VERIFIED. To wersja do dalszych testów, nie potwierdzenie działania konta SaaS.

Rollback po zatrzymaniu Studio:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_4.py -RollbackBackup 'dokładna ścieżka kopii z instalatora' -Apply
```

Rollback przywraca kod. Nie cofa późniejszych konfiguracji runtime ani danych workspace. Własne zmiany blokują nadpisanie.
