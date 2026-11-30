# R9.1 — jawny odbiorca wiadomości

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Wybór gatewaya w R9 określał adapter, a nie odbiorcę SaaS. Dotychczasowy endpoint `/api/chat` korzysta z modelu skonfigurowanego w gatewayu. Nie wybiera ChatGPT w przeglądarce. R9.1 pozwala wskazać SaaS bez opuszczania zakładki **Modele**, a plan i wynik pokazują osobno odbiorcę oraz transport.

## Aktualizacja w PyCharm

Zatrzymaj Run Studio w PyCharm. Zamknij osobne okno **LION Broker** przez jego menu **LION → Zakończ** albo X. Rozpakuj kompletne `LION_POLYHEDRAL_STUDIO_R9_1.zip` obok projektu. W katalogu rozpakowanego wydania uruchom:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9_1.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R9_1.ps1" -Apply
```

Cel pozostaje `C:\Users\OPERATOR\PycharmProjects\0!n`. Instalator sprawdza dokładne bajty zarządzanych plików, konflikty, aktywny proces oraz rzeczywistego właściciela Windows na MOON. Zachowuje lokalny `workspace`, Git, interpreter PyCharm i pliki spoza manifestu. Zmienionego lokalnie kodu nie nadpisuje. Przy zmianach tworzy dokładną kopię i sprawdza zapis; ponowne zastosowanie tego samego wydania nie tworzy kolejnej kopii kodu.

R9.1 zachowuje narzędzia przeglądarki i profil `runtime-services.moon-r9.json` z R9. Nie potrzebuje nowej migracji profilu już prawidłowo przygotowanego dla R9. Etapy przygotowania są idempotentne. Dokładnie rozpoznane starsze konfiguracje mogą zostać uzgodnione mechanizmem R9 z zachowaniem kopii; profil własny lub zmieniony pozostaje konfliktem do odrębnego uzgodnienia. Apply nie uruchamia usług ani nie wysyła promptów.

Instalacja naprawia również brak `workspace/browser_bridge.json`: sama gotowa kopia przeglądarki z R9 nie dostarczała backendowi tego połączenia. Osobne narzędzie najpierw odczytuje plan, a po przygotowaniu przypiętej kopii tworzy wyłącznie brakujący plik konfiguracji. Pasujący istniejący plik pozostaje bez zmian; własna lub niezgodna konfiguracja zatrzymuje operację. Konfiguracja wskazuje lokalny most i plik poświadczenia; nie zawiera wartości tokenu i nie potwierdza zalogowania.

Następnie uruchom dotychczasowy `run_studio.py`, odśwież stronę przez **Ctrl+F5** i sprawdź wersję `9.1`. Zimny start istniejących usług WSL może zająć do 90 sekund. Ich stan jest widoczny w **Pokład Sterowania → Usługi**. Własna sesja i przypięcia środowiska nadal należą do użytkownika OPERATOR na MOON.

## Wiadomość do ChatGPT SaaS

W **Pokład Sterowania → Modele** znajdź **Odbiorca wiadomości** i wybierz **ChatGPT SaaS przez broker**. Wpisz wiadomość. Sam wybór i wpisanie tekstu nie wysyłają wiadomości.

Wybierz **1 · Przygotuj plan SaaS**. Obejrzyj odbiorcę, transport, dokładną treść oraz digest planu. Następnie wybierz **2 · Wyślij ten plan do SaaS**. Ta czynność uruchamia zapisany plan poprzez niezależny broker komunikacji; nie wywołuje lokalnego `/api/chat` w imieniu SaaS. Zmiana wiadomości lub odbiorcy wymaga nowego planu.

Wynik pokazuje identyfikatory żądania i gałęzi, stan transportu oraz właściwą odpowiedź. **Odczytaj stan SaaS** odczytuje istniejącą próbę bez ponownego wysyłania. Jeżeli broker jednoznacznie potwierdzi brak przyjętej próby transportu i dopuści kontynuację, dostępny będzie przycisk **Wykonaj transport tego żądania po sprawdzeniu sesji**. Nie tworzy on kopii pierwotnej wiadomości. Po próbie przyjętej lub niepewnej potrzebne jest uzgodnienie jej istniejącego stanu.

Jeżeli wymagana jest sesja, otwórz **Sesja / przeglądarka**, sprawdź most i użyj **Otwórz własną przeglądarkę · logowanie**. Zaloguj się samodzielnie w oknie LION Broker i wróć do istniejącej próby. Widoczny formularz ChatGPT jest obserwacją interfejsu, nie dowodem właściwego konta, kanonicznego związania rozmowy ani zakończonej inferencji. Pełna rozmowa i jej zdarzenia pozostają dostępne w **Rozmowy**; skrót **ChatGPT SaaS / trwała rozmowa LION** przenosi tam szkic i wybiera SAAS, bez wysłania.

## Trzy różne wybory

| Odbiorca w zakładce Modele | Znaczenie |
|---|---|
| Model lokalny — jawne ID i budżet | Bezpośrednie wywołanie skonfigurowanego lokalnego API modelu |
| Model skonfigurowany w gatewayu (/api/chat; nie wybiera SaaS) | Historyczny adapter gatewaya i model przypisany przez jego konfigurację |
| ChatGPT SaaS przez broker | Jawny plan komunikacji SAAS, kanoniczna rozmowa i ograniczony transport przez własną przeglądarkę |

Tekst odpowiedzi typu „jestem GPT-4” jest wypowiedzią modelu. Nie potwierdza dostawcy, nazwy modelu ani transportu. Tożsamość i przebieg należy odczytywać z metadanych żądania oraz jego źródeł. Stan HTTP 200, zdrowy gateway, `SAAS_QUEUED` i przyjęta próba transportu również nie oznaczają jeszcze otrzymania odpowiedzi SaaS.

## Zakres wydania

R9.1 poprawia wybór celu w Modele i czytelność pochodzenia odpowiedzi. Zachowuje Komunikację, role dronów, LPCL, workery i dotychczasowe rozmowy. Nie wznawia automatycznej obsługi całej kolejki SaaS. Wykonanie LPCL, uruchomienie kontenera i zmiana repozytorium nadal są odrębnymi operacjami.

Aktualny raport wydania rozlicza wykonane testy oraz luki. Rzeczywista odpowiedź SaaS wymaga osobnego potwierdzenia odpowiedzi dokładnego żądania. Historyczny wynik poprzedniej wersji, stan sesji lub odpowiedź lokalna nie zastępują tego dowodu. Rollback instalatora przywraca zarządzany kod; nie cofa dostarczonych wiadomości, bazy ani konfiguracji zewnętrznego runtime.

Szczegóły kontraktów: [komunikacja R9.1](R9_1_COMMUNICATION_PL.md). Pozostałe funkcje: [instrukcja R9](R9_OPERATOR_PL.md).
