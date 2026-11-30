# R16.9.8 — wyjście workera i kontynuacja zadania

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Baza: R16.9.7 (`0.16.9.post7`). Nowa wersja: `0.16.9.post8`, panel `16.9.8-rc1`.

Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij broker tego projektu. Rozpakuj `LION_FIX_R16_9_8.zip` do Downloads, poza projektem. W folderze zawierającym `APPLY_R16_9_8.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_9_8.py -Apply
```

Bez `-Apply` otrzymasz wyłącznie plan. Plik `.py` uruchamiaj przez Python, nie przez `powershell -File`. Instalator sprawdza zatrzymanie procesów tego projektu; zamknięcie karty przeglądarki nie zatrzymuje backendu.

Instalator wymaga zgodnej bazy R16.9.7. Sprawdza integralność zarządzanych plików, tworzy kopię i zapisuje manifest na końcu. Nieznane lokalne zmiany blokują nadpisanie. Workspace, bazy, misje, bindy, sesje, cookies i konfiguracja modeli pozostają w projekcie. Historyczny fixture HTML jest pomijany przed odczytem bazy oraz wykluczony ze źródeł paczki. Paczka zawiera źródła UTF-8; nie wymaga wyłączania ochrony antywirusowej.

Po instalacji uruchom Studio, odśwież panel przez Ctrl+F5 i sprawdź wersję `16.9.8-rc1`. Otwórz zachowaną misję, której worker zakończył się problemem wyjścia. Panel rozróżnia znane ucięcie odpowiedzi od wyniku nieustalonego. Pokazuje dostępne dane próby, limity oraz działania dopuszczone przez backend.

Jeśli backend potwierdził zakończoną próbę i dopuszcza kontynuację, wybierz „Przygotuj kontynuację workera”. Przejrzyj zachowany plan, zakres, wykonane zadania i budżet nowego programu, a następnie wybierz „Uruchom kontynuację workera”. Samo przygotowanie nie uruchamia modeli. Kontynuacja dotyczy niedokończonej pracy workera; nie odtwarza zarysu LOCAL ani planowania SaaS. Oryginalna misja pozostaje historią.

Jeżeli LOCAL i kontrole już się zakończyły, ale SaaS jest niedostępny przy recenzji, zachowany program pokaże `SAAS_REVIEW_READY`. Po przywróceniu gotowości SaaS wybierz „Uruchom kontynuację workera” dla tego samego programu. Uruchomi to oczekującą recenzję bez powtarzania pracy LOCAL i bez wydłużania jego deadline.

Gdy wynik próby jest nieznany, użyj udostępnionego przez backend odczytu dokładnej próby. Odczyt korzysta z jej istniejącego zapisu, bez ponownego wywołania modelu. Brak potwierdzonego wyniku lub zmienione przypięcie nie są podstawą do automatycznej nowej inferencji. Panel wyjaśnia taki brak i zachowuje materiały zadania.

Nowe programy korzystają z jawnego kontraktu `FINITE_WORKER_FRAMES_V1`: skończone jednostki wyjścia, osobne tożsamości prób, zadeklarowane limity i wspólny deadline. Limit 48000 bajtów końcowego tekstu obejmuje również zaakceptowane jednostki częściowego szkicu z poprzedników; przygotowanie kolejnej kontynuacji nie zeruje ich kosztu. Ucięty JSON nigdy nie staje się propozycją kodu. Szkice powstają w pamięci; istniejące kontrole źródeł, dowodów, recenzji SaaS, dopuszczenia zapisu i odczytu nadal obowiązują. Szczegóły i granice opisuje `docs/R16_9_8_WORKER_OUTPUT_PL.md`.

Instalacja nie uruchamia misji, nie odtwarza wysyłek i nie stosuje propozycji zmian kodu. Cofnięcie plików: uruchom ten sam instalator z `-RollbackBackup` i pełną ścieżką kopii podaną po instalacji. Bez `-Apply` zobaczysz plan; z `-Apply` przywrócisz pliki. Przed cofnięciem zatrzymaj Studio i broker. Cofnięcie kodu nie usuwa historii baz ani nie cofa zmian źródeł zapisanych przez odrębne misje.

Wyniki i granice potwierdzenia zawiera `reports/r16_9_8/validation.json` w zatwierdzonej paczce. Testy z kontrolowanymi odpowiedziami nie są dowodem nowego obiegu z żywym SaaS. Rzeczywiste próby LOCAL, jeśli zostały wykonane podczas przygotowania wydania, mają osobną kwalifikację w raporcie.
