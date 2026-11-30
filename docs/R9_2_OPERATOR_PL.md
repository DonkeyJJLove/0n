# R9.2 — naprawa wejścia SaaS do gatewaya

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

W trzech zbadanych żądaniach SaaS gateway zwrócił HTTP 400 przed przekazaniem wiadomości do kanonicznej rozmowy. Wskazówka wyboru transportu była polem JSON, którego ścisły kontrakt endpointu `/chat` nie dopuszczał. R9.2 przenosi wybór transportu do jawnego nagłówka. Treść wiadomości zachowuje kontrakt właściciela rozmów. Sam wybór SaaS w interfejsie nie wystarczał do ominięcia tego błędu.

## Aktualizacja

Zatrzymaj Studio w PyCharm i zamknij osobne okno **LION Broker** przez jego menu **LION → Zakończ** albo X. Rozpakuj `LION_POLYHEDRAL_STUDIO_R9_2.zip` obok projektu. W katalogu rozpakowanego wydania uruchom:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9_2.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9_2.ps1" -Apply
```

Cel pozostaje `C:\Users\OPERATOR\PycharmProjects\0!n`. Zwykły plan niczego nie zatrzymuje ani nie zmienia w projekcie. Apply sprawdza SID użytkownika OPERATOR na MOON, aktywne Studio, hashe, konflikty kodu, przypiętą kopię przeglądarki, jej połączenie z backendem i nowy profil runtime. Wszystkie te plany muszą przejść przed zatrzymaniem gatewaya i zapisem kodu.

Stary gateway może działać także po zatrzymaniu Studio. Dlatego Apply może zatrzymać wyłącznie gateway przypisany do tego projektu: sprawdza właściciela, dokładny interpreter `.venv`, skrypt `tools/runtime_gateway.py`, pełne argumenty, znane bajty skryptu i czas utworzenia procesu. W tym środowisku uv interpreter `.venv` przekazuje wykonanie do bezpośredniego dziecka bazowego Pythona. Instalator rozpoznaje wyłącznie ten konkretny łańcuch, na podstawie `pyvenv.cfg`, dokładnych hashy obu interpreterów, właściciela i przypiętego celu powiązania katalogowego uv. Dziecko musi mieć właściwego rodzica, zgodne argumenty i czas utworzenia. Nie obejmuje to dowolnych potomków Python.

Przed zakończeniem instalator sprawdza proces i powiązanie ponownie oraz używa jednego uchwytu systemowego, aby ponownie wykorzystany PID nie wskazał innego procesu. Dla bazowego Pythona osobno wiąże ścieżkę uruchomienia przez alias uv i kanoniczną ścieżkę obrazu zwracaną przez Windows. Najpierw zatrzymuje dokładne dziecko; naturalne zakończenie jego redirectora jest dopuszczalne. Numer portu służy wyłącznie do wykrycia konfliktu. Obcy proces na 8780 powoduje przerwanie; instalator nie kończy go na podstawie portu, nazwy Python lub nazwy Electron.

Jeśli gateway ma już wymagany adapter R9.2 i kod nie wymaga zmian, ponowny Apply pozostawia go uruchomionego. W innym wypadku zatrzymany, zweryfikowany gateway nie jest automatycznie wznawiany przez instalator. W razie późniejszego błędu komunikat wyjaśnia ten stan i wskazuje logi. Nie ignoruj częściowego wyniku i nie uruchamiaj starego procesu ręcznie w trakcie aktualizacji.

Apply zachowuje dokładne kopie zarządzanych plików i weryfikuje zapis. Profil `runtime-services.moon-r9_2.json` wymaga nowej rewizji adaptera. Znane, niezmodyfikowane konfiguracje R9 i R8.2 mogą zostać przeniesione z zachowaniem kopii. Własna konfiguracja zatrzymuje migrację. Narzędzia i przypięcia źródłowe brokera przeglądarkowego pozostają z R9. Przygotowanie `workspace/browser_bridge.json` pozostaje idempotentne i nie nadpisuje własnego pliku.

Po pomyślnym Apply uruchom dotychczasowy `run_studio.py` w PyCharm i odśwież stronę przez **Ctrl+F5**. Nowy gateway uruchamia się w ramach startu Studio jako właściciel profilu. W **Usługi** sprawdź jego stan. Zwykły HTTP 200 starego procesu nie spełnia nowego kontraktu zdrowia; wymagana jest rewizja `CANONICAL_HTTP_HEADER_V2` i nagłówek `X-LION-Studio-SaaS-Transport`.

## Wysłanie wiadomości

W **Pokład Sterowania → Modele → Odbiorca wiadomości** wybierz **ChatGPT SaaS przez broker**. Wpisz wiadomość, wybierz **1 · Przygotuj plan SaaS**, sprawdź treść i odbiorcę, a następnie **2 · Wyślij ten plan do SaaS**. **Odczytaj stan SaaS** odczytuje tę samą próbę. Jeżeli potrzebne jest logowanie, użyj **Sesja / przeglądarka** i zaloguj się samodzielnie w swoim oknie brokera.

Dla rozpoznanego odrzucenia przed wysłaniem panel pokazuje **Pytanie nie zostało wysłane do SaaS**, etap, kod błędu i źródłowy dowód. Identyfikator próby, źródłowy dziennik runtime i pierwotny błąd pozostają zachowane. Broker może uzgodnić stan własnej gałęzi do `REJECTED_BEFORE_SUBMISSION` na podstawie dokładnego dowodu odrzucenia. **Przenieś zadanie do nowego szkicu** kopiuje dokładne pytanie i język, bez tworzenia planu ani wysłania. Po poprawnej instalacji przygotuj i wykonaj nowy plan zwykłymi przyciskami. Szkic nie przejmuje starej, opcjonalnej rozmowy ani kontekstu. Stara próba pozostaje do odczytu.

Walidacyjne HTTP 400 nie jest odpowiedzią SaaS. Panel przestaje automatycznie odpytywać rozpoznany stan końcowy; ręczny odczyt pozostaje dostępny. Nie kopiuj ani nie wznawiaj w ciemno żądania o niepewnym dostarczeniu: udostępnienie nowego szkicu wynika z dowodu odrzucenia przed wysłaniem, a nie z samego braku tekstu. Broker rozdziela stan przyjęcia, transportu i odpowiedzi.

Wybór **Model skonfigurowany w gatewayu (/api/chat; nie wybiera SaaS)** nadal uruchamia historyczny adapter modelu z konfiguracji gatewaya. Wypowiedź modelu o własnej nazwie nie potwierdza dostawcy lub kanału. Dokładne identyfikatory i metadane mają osobny zakres dowodowy.

## Zakres potwierdzenia

Usunięcie błędu walidacji oznacza naprawę wejścia żądania do właściwej ścieżki. Nie dowodzi zakończenia logowania, poprawnego związania rozmowy ani otrzymania zewnętrznej odpowiedzi. Rzeczywistą odpowiedź SaaS trzeba potwierdzić dla dokładnego żądania w transkrypcji i jego pochodzeniu. Liczba testów regresji również nie jest liczbą odpowiedzi SaaS.

Rollback instalatora przywraca zarządzany kod; nie przywraca automatycznie profilu runtime, bazy i już dostarczonych wiadomości. Kopia profilu oraz log zatrzymania gatewaya pozostają osobnymi śladami. Architekturę naprawy opisuje [R9.2 — komunikacja](R9_2_COMMUNICATION_PL.md); pełną obsługę wyboru odbiorcy — [instrukcja R9.1](R9_1_OPERATOR_PL.md).
