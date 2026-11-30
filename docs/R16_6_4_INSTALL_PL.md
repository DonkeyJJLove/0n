# R16.6.4 — zgodność mostu HTTP z protokołem lookup

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Poprawka jest przeznaczona dla zweryfikowanej instalacji R16.6.3 na MOON, odczytanej w tym zadaniu. Instalator porównuje dokładny manifest i wszystkie zarządzane pliki; zachowuje własne zmiany przy konflikcie.

## Instalacja

Zatrzymaj `run_studio.py` w PyCharm. Rozpakuj ZIP poza projektem, np. w Downloads. W katalogu zawierającym `APPLY_R16_6_4.py` wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_6_4.py -Apply
```

Uruchom Studio i odśwież interfejs przez Ctrl+F5. Pierwszy start przygotuje nową, sprawdzoną kopię brokera i rozpozna dokładną poprzednią konfigurację. Zachowa poprzednią kopię. Istniejący profil sesji ChatGPT pozostaje ten sam.

Przy zapisanej misji „Dodaj statystyki po wykonaniu programu” wybierz „Wznów tę misję”. W odczytanym stanie nie miała jeszcze transportu ani przyjętej próby wysłania. Instalacja sama nie wznawia misji i nie wysyła do SaaS.

Bez `-Apply` instalator wykonuje plan bez zapisu. Nie zatrzymuje procesów. Nie uruchamiaj pliku `.py` przez `powershell -File`.

## Przyczyna i poprawka

R16.6.3 wprowadził `EXACT_REQUEST_TURN_RESOLUTION_V2`, ale aktywny endpoint HTTP nadal deklarował wpisane na sztywno V1. Odczyt z działającej aplikacji potwierdził `BROWSER_BRIDGE_TURN_RESOLUTION_REVISION_MISMATCH`. Backend blokował start przed utworzeniem rozmowy.

Endpoint pobiera teraz wersję bezpośrednio z modułu wyszukiwania tur. Serwer HTTP sprawdza zgodność deklaracji głównego procesu przed utworzeniem listenera. Szczegółowa przyczyna blokady trafia do komunikatu misji, zamiast kończyć się na ogólnym „transport nie jest gotowy”.

Test regresji uruchamia rzeczywisty producent HTTP Node i rzeczywisty adapter Pythona. Odtwarza awarię ze starych bajtów HTTP, sprawdza poprawkę, odczyt sesji, odmowę przed wysłaniem i zatrzymanie startu przy rozbieżności wersji. Ten kontrakt sprawdzono również na Windows z zainstalowanym adapterem Pythona 3.13.13, w izolowanym porcie testowym.

## Zakres potwierdzenia

Test wspólnego kontraktu i testy regresji nie są natywną odpowiedzią ChatGPT. W tej próbie nie utworzono wątku SaaS i nie zmieniono kodu projektu. Pełny przebieg rzeczywisty wątek → odpowiedź SaaS → lokalny worker → zapis wymaga sprawdzenia po aktualizacji i wznowieniu zapisanej misji.
