# 0!n R10 — broker holomozaikowy w aplikacji

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R10 integruje podsystem z serwerem i interfejsem Studio. Wejściem jest **Broker 0!n** w górnym pasku albo pierwsza zakładka Pokładu Sterowania. Moduł posiada trwały rejestr rozmów i prób, graf artefaktów oraz natywną sesję SaaS. Wcześniejsze bazy, rozmowy, konfiguracje, źródła i dodany wcześniej `tools/saas_l7` pozostają zachowane. Dołączona pamięć doświadczeń dokumentuje przyczyny poprzednich awarii. Nowy podsystem nie pobiera historycznych pendingów do automatycznej wysyłki.

## Instalacja i pierwsza rozmowa

Zatrzymaj Run Studio w PyCharm i zamknij jego osobne okno brokera. Rozpakuj cały `LION_POLYHEDRAL_STUDIO_R10.zip` w Downloads, poza projektem. Wejdź w katalog zawierający `APPLY_R10.ps1` i wykonaj:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R10.ps1" -Apply
```

Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. Bez `-Apply` otrzymasz plan bez zmian. Instalator zachowuje pliki użytkownika, sprawdza integralność, odmawia nadpisania nieznanych lokalnych zmian i zapisuje dokładną kopię poprzednika w `.lion-upgrade-backups`. Rozpoznane działające procesy projektu blokują zapis; komunikat podaje PID. Skrypt uruchamiasz pod kontem `OPERATOR`, z jego interpreterem `.venv` lub jawnym `-PythonExe`. Nie potrzebujesz nowego klucza API.

Po instalacji uruchom dotychczasowy `run_studio.py` i odśwież stronę przez Ctrl+F5. Otwórz **Broker 0!n**. Studio rozpoczyna własną próbę uruchomienia sesji przeglądarkowej w tle, z przypiętym istniejącym Electronem. Przycisk **Otwórz przeglądarkę / logowanie** pokazuje jej okno. Gdy logowanie wygasło, zakończ je samodzielnie. Przeglądarka korzysta z istniejącego profilu poprzednika na miejscu i tej samej partition, bez kopiowania cookies. Równoczesne używanie tego profilu przez stary broker blokuje nową instancję; zamknij poprzednie okno przed startem.

Wybierz **Nowa rozmowa**, trasę **ChatGPT SaaS · wątek natywny** oraz rolę. Wpisz pytanie, wybierz **Przygotuj pytanie**, sprawdź plan, a następnie **Wyślij ten plan**. Przygotowanie nie wysyła. Dopiero wykonanie umieszcza dokładnie jedno własne żądanie w kolejce tego brokera. Odczyt stanu i odświeżanie strony nie wysyłają ponownie.

Po odpowiedzi broker ponownie otwiera zapisany URL, odnajduje własny znacznik pytania, porównuje jego treść i odczytuje tę samą odpowiedź. Dopiero wtedy zapisuje `DELIVERED`, powiązanie rozmowy i wynik. Adres SaaS jest widoczny przy rozmowie. Następne pytanie w tej rozmowie trafia do tego samego wątku; **Nowa rozmowa** tworzy nową tożsamość lokalną i nowy natywny wątek przy pierwszej wiadomości.

## Obieg i pochodzenie

Pytanie oraz odpowiedź posiadają koperty `lion.communication-envelope/v1`, używane przez źródłowy kontrakt ai_platform. Oryginał i blob wskazano w `docs/analysis/R10_ENVELOPE_ORIGIN.json`. Payload jest przechowywany oddzielnie, z własnym SHA-256. Koperta zachowuje nadawcę, odbiorcę, conversation, correlation, causation i payload reference. Wynik modelu ma `authority_effect=NONE` i pozostaje propozycją.

Lokalny schemat `0n.holomosaic.message/v1` opisuje projekcję wywołania Studio, rolę, źródło, artefakty, epokę i próbę transportu. Nie zastępuje globalnego właściciela misji i wykonania LPCL w ai_platform. Własny rejestr rozmów 0!n oraz natywny wątek SaaS mają osobne identyfikatory; relacja `BOUND_TO` łączy je po odczycie. To nie jest wpis do historycznej bazy canonical Model Chat poprzednika.

Graf zachowuje artefakt wejściowy, `INPUT_TO`, pytanie w rozmowie, kopertę `WRAPS`, zewnętrzny wątek, odpowiedź `ANSWERS` i kopertę `RESPONDS_TO`. Ta sama treść może być jednym artefaktem z relacjami do wielu wywołań. Treść modelu nie przejmuje roli komendy, uprawnienia ani receiptu wykonania.

Nowy transport nazywa się `CHATGPT_NATIVE_UI_READBACK`. Odpowiedź jest odczytywana bezpośrednio z interfejsu natywnej rozmowy i sprawdzana po jej ponownym otwarciu. Nie wymaga, aby model wykonał SentinelX get/complete. Kanał poprzednika `CHATGPT_SENTINELX_MCP` zachowuje osobną historię i odrębne warunki. Zakładki poprzednika zostały jawnie nazwane w Pokładzie; do podstawowych nowych pytań używaj Brokera 0!n.

## Artefakty, role i równoległość

Otwarcie brokera z zakładki Pokładu może przekazać zaznaczenie Studio jako referencję źródłową i tekstowy snapshot zapisanego artefaktu. Broker odczytuje wskazaną rewizję; zmiana rewizji zatrzymuje automatyczne wypełnienie kontekstu. Przed wysłaniem widzisz JSON artefaktów i plan. Można też wprowadzić własną listę obiektów `id`, `content`, `media_type`.

R10 przesyła treść artefaktów tekstowych w kontekście wiadomości: text/plain, text/markdown i application/json. Maksymalnie 16 artefaktów, 64 kB na treść pojedynczego artefaktu i 120 kB całego skompilowanego promptu. Przekroczenie limitu daje błąd planu; treść nie jest po cichu obcinana. Binarne uploady i potwierdzanie ich przyjęcia przez natywny uploader SaaS pozostają osobnym obszarem rozwoju. Lokalna ścieżka nie jest traktowana jak wysłany plik.

Rola **Dron logiczny** wybiera prompt analityczny i zachowuje jego digest. Rola **Doradca LPCL** wymaga źródłowego kontekstu dialektu, parsera i możliwości; przy brakach ma je wskazać. Otrzymany tekst nie uruchamia LPCL. Rejestracja i wykonanie pozostają w dotychczasowym właścicielu procesu i wymagają właściwego dopuszczenia operatora.

Trasa LOCAL korzysta z dotychczasowego `runtime.model.invoke` i jego konfiguracji. Trasa WORKER korzysta z istniejącego planera komunikacji i zarejestrowanego `communication-workers.json`; nie uruchamia dowolnej komendy ani kontenera na podstawie tekstu modelu. Worker wymaga jawnego `worker_ref`, capability i argumentów. Test integracyjny wykonał rzeczywisty worker HTTP oraz zapisał jego receipt w nowym grafie. Materializacja floty Docker nie jest efektem tej aktualizacji.

SaaS używa jednej serializowanej sesji przeglądarkowej. LOCAL i skonfigurowane workery mogą pracować niezależnie w osobnych wątkach obsługi. Równoległość nie oznacza współdzielenia jednego edytora przez kilka jednoczesnych wysyłek.

## Stany, odzyskiwanie i diagnostyka

`PLANNED` oznacza niewysłany plan. `QUEUED` oznacza własną kolejkę 0!n. `CLAIMED` oznacza przygotowanie UI. `SUBMIT_INTENT` jest zapisywane przed pojedynczym kliknięciem. `REPLY_OBSERVED` oznacza odpowiedź wymagającą jeszcze ponownego otwarcia i porównania. `DELIVERED` oznacza zakończony obieg nowego transportu. UI rozróżnia te etapy i nie nazywa samego przyjęcia pytania odpowiedzią modelu.

`SEND_UNKNOWN` i `RECOVERY_REQUIRED` blokują automatyczne ponowienie. Przy odzyskiwaniu wskazujesz ID zapisanej próby i istniejący URL. Przeglądarka wykonuje wyłącznie odczyt, sprawdza znacznik, treść i odpowiedź oraz ponownie otwiera ten sam adres. Nie klika wtedy wysyłania. Jeżeli nie znałeś jeszcze natywnego URL w chwili przerwania, znajdź właściwy wątek na koncie i podaj go jawnie; sama aktywna karta nie staje się bindingiem.

Baza to `workspace\holomosaic\broker.sqlite3`; rejestr wejściowych planów i graf nie jest czyszczony po odświeżeniu. Log startu przeglądarki znajduje się w `workspace\holomosaic\browser.log`. Plik `browser-runtime.json` jest prywatną konfiguracją komunikacji procesu; nie publikuj go ani nie załączaj do raportu. Sesja przeglądarkowa i jej poświadczenia pozostają w magazynie przeglądarki. Studio normalnie zamyka własny proces browsera przy zakończeniu; po twardym przerwaniu konieczne może być zamknięcie pozostałego okna przed nowym startem.

Odczyt jest wersjonowanym adapterem UI, nie oficjalnym API dostawcy i nie kryptograficznym poświadczeniem serwera. W aktualnym interfejsie źródłem są search-unit message IDs oraz treść wiadomości. Zmiana DOM powoduje zatrzymanie uzgodnienia zamiast zgadywania wyniku. Historyczne założenie o samym `data-message-author-role` okazało się niezgodne z rzeczywistą sesją i zostało zastąpione adapterem opartym na zaobserwowanych znacznikach. Hash promptu dotyczy tekstu kompozytora UTF-8; nie jest hashem całego prywatnego żądania HTTP.

## Odbiór i wycofanie

Na MOON wykonano rzeczywiste tworzenie wątków, odpowiedź `0N_NATIVE_SAAS_OK.`, kontynuację z artefaktem JSON i odpowiedziami `0N_ARTIFACT_OK` oraz `0N_FINAL_OK`. Wszystkie próby zachowały licznik wysyłek równy 1; dwie podczas dopracowania odczytu domknięto przez readback, a dwie przeszły samodzielnie od nowego wykonania do DELIVERED. Dokładne źródła i ograniczenia prób są w raporcie R10. Testy pracowały na osobnym rejestrze testowym i pod sesją właściciela; projektu produkcyjnego Windows nie aktualizowano automatycznie.

Kod nowego podsystemu jest podłączony do rzeczywistego HTTP i UI Studio; osobno sprawdzono jego trasy, rozdzielenie tokenu operatora i tokenu browsera, graf oraz worker HTTP. Nie utożsamia się tego z obserwacją kliknięć operatora na produkcyjnej instalacji po zastosowaniu ZIP.

Instalator wypisuje katalog kopii. Wycofanie kodu tej konkretnej aktualizacji:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R10.ps1" -RollbackBackup "C:\Users\OPERATOR\PycharmProjects\0!n\.lion-upgrade-backups\<czas>" -Apply
```

Zamknij Studio i jego broker także przed wycofaniem. Rollback odmawia nadpisania późniejszych lokalnych zmian. Baza rozmów, profil SaaS i rzeczywiście utworzone wątki pozostają zachowane; wycofanie kodu nie usuwa rozmów z konta.
