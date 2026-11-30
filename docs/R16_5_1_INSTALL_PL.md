# R16.5.1 — pusty szkic nawigacji nie jest edycją projektu

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Poprawka wymaga zainstalowanego R16.5. Zachowuje sesję SaaS i kod renderera; poprawia metadane profilu oraz przygotowuje jawny profil usług moon-pr456-r16_5_1 przez migrację dokładnej znanej konfiguracji z kopią.

Rzeczywisty endpoint /api/architecture/navigate zawsze przekazuje typed draft do scope_view, również gdy nodes=[] i relations=[]. Wtedy metadata.navigation.draft_applied=true. Przygotowanie misji regenerowało widok bez argumentu draft, uzyskując false, i odrzucało niezmieniony widok jako DEVELOPMENT_SAVE_PROJECT_FIRST. Poprzedni test budował widok bez rzeczywistego producenta API; nie odwzorowywał tego zachowania. Błąd odtworzono przed zmianą dwoma nieudanymi przygotowaniami po publicznej nawigacji HTTP.

Przygotowanie najpierw sprawdza schemat, katalog, rewizję i pustą zawartość szkicu, a następnie regeneruje dokładnie taki sam widok. Nie pomija porównania, nie uznaje dowolnego szkicu za zapisany i nie akceptuje zmienionych pozycji, opisów ani przypięć. Dla rzeczywistej różnicy komunikat i dziennik VIEW_MISMATCH podają nazwę pierwszego pola, bez jego wartości.

Osobna blokada odczytana z działającej diagnostyki to BROWSER_PROFILE_OUTPUT_DRIFT. Profil R16.5 miał main_sha256 z R16.4, mimo że files[src/main.cjs] wskazywało nowy plik. Poprzedni test sprawdzał mapę plików, ale nie wykonywał całej walidacji desired(). Poprawiono deklarację, przypięto nowy hash metadanych i utworzono jawne wersje helperów/konfiguracji. Wszystkie opublikowane stare profile pozostają niezmienione. Digest i treść 45 plików renderera R16.5 są zachowane.

## Instalacja

Zatrzymaj Studio w PyCharm. Rozpakuj ZIP w Downloads, poza projektem. Z katalogu z APPLY_R16_5_1.py wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_5_1.py -Apply
```

Bez -Apply otrzymasz plan. Działający broker lub Studio blokuje zapis; instalator nie kończy procesów. Zastosowano ten sam sprawdzony filtr procesów R16.5. Workspace, profil SaaS, konfiguracja, prywatne pliki i dzienniki są zachowane. Własne zmiany źródeł blokują nadpisanie.

Uruchom dotychczasowy run_studio.py, odśwież Ctrl+F5, ponownie wybierz plik/odnośnik ↗ i przygotuj misję. Samo wejście w inną perspektywę nie wymaga zapisu. Rzeczywisty szkic zmian nadal wymaga zapisu do katalogu.

## Zakres dowodu

Z hosta odczytano 38 plików dokładnie wskazanych przez installed_source_pins.json; każdy hash i rozmiar sprawdzono. Żaden z nich nie był wykonywany. Na tych pełnych źródłach stary desired() odtwarza PROFILE_OUTPUT_DRIFT. Nowy desired(), plan, prepare(Apply), weryfikacja 45 plików oraz ponowne prepare() przechodzą z ALREADY_PREPARED. To kontrolowany test granicy właściciela/katalogu docelowego w Linux, bez startu Electron i bez odczytu poświadczeń; nie dowodzi natywnego uruchomienia w sesji Windows.


Nowy test używa publicznego endpointu nawigacji, browser JSON roundtrip, koperty projektu aplikacji i publicznego przygotowania misji. Obejmuje także ponowną nawigację z pustym prior_draft oraz odmowę po rzeczywistym przesunięciu obiektu. Dla rzeczywistego pliku server.py obejmuje przygotowanie przez HTTP, produkcyjny serwer/Hub i archiwizację odpowiedzi bez odpytywania z UI, z kontrolowanym zewnętrznym właścicielem runtime.

Nie wykonano prawdziwej wysyłki SaaS i nie potwierdzono nowego wątku na koncie. Ta poprawka usuwa lokalną blokadę przygotowania. Raport testów i zachowana reprodukcja błędu znajdują się w WYNIK_TESTOW.json i reports/r16_5_1/.

Rollback kodu po zatrzymaniu Studio/brokera:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_5_1.py -RollbackBackup 'dokładna ścieżka kopii z instalatora' -Apply
```
