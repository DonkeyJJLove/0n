# LION R16.9.21 — walidacja pełnego profilu usług

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Naprawia `VERIFICATION_CONTINUATION_PROVIDER_BLOCKED: CANONICAL_CONNECTION_BLOCKED: RUNTIME_HEALTH_PREDICATE_INVALID` w R16.9.20. Profil brokera zawiera dziewięć wymaganych pól, a oba walidatory dopuszczały osiem. Nowy wspólny walidator przyjmuje od 1 do 32 prostych warunków; obserwacja gotowości nadal wymaga spełnienia wszystkich pól, w tym rewizji i hashy.

Pakiet wymaga dokładnej instalacji R16.9.20. Zachowuje launcher, workspace, stare misje, kandydata i istniejący program recenzji. Nie uruchamia modeli ani wysyłki SaaS. Po uruchomieniu Studio istniejący mechanizm przygotowania migruje wyłącznie rozpoznany profil R19 lub R20, zachowując jego kopię. Własne konfiguracje i zmienione źródła nadal blokują automatyczną migrację.

1. Zatrzymaj Studio w PyCharm i zamknij działający broker.
2. Rozpakuj ZIP w Downloads. Otwórz PowerShell w katalogu zawierającym APPLY_R16_9_21.py.
3. Uruchom:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_21.py -Apply
```

Wywołanie bez `-Apply` wyświetla plan. Instalator weryfikuje bazę i sumy plików, tworzy kopię, a manifest zapisuje na końcu; nie nadpisuje nieznanych zmian.

4. Uruchom Studio i odśwież interfejs (Ctrl+F5). W istniejącym programie recenzji wybierz „Uruchom weryfikację”. Zachowane sprawdzenia i kandydat są ponownie używane; LOCAL i planowanie nie są wykonywane od nowa.

Program ma własny, nieprzedłużany automatycznie budżet 30 minut od dopuszczenia. Jeżeli upłynął, wybierz misję źródłową i „Dokończ recenzję kandydata”, przygotuj nowy program i jawnie uruchom weryfikację. Zachowany kandydat pozostaje ten sam. Nie należy uruchamiać całego zadania ani ponawiać starej wysyłki.

Poprawka usuwa wskazaną blokadę konfiguracji. Nie stanowi dowodu nowej odpowiedzi SaaS ani zakończenia zmiany manipulatora. Nadal wymagane są rzeczywiste dowody weryfikacji przed zapisem. Zakres i wyniki testów opisuje WYNIK_TESTOW.json; historyczne błędy szerszego zestawu raportowane są osobno.
