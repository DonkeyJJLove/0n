# 0!n R11 — urządzenia wewnętrzne i komunikacja

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R11 wprowadza wspólny backend komunikacyjny i dwa wejścia do niego w istniejącej aplikacji: **Backend / komunikacja** (okno z zakładkami, jak Baza Artefaktów) oraz **Pokład sterowania → Broker 0!n** (chat). `/broker.html` pozostaje alternatywnym klientem tego samego API i tych samych sesji. Praca nie wymaga otwierania osobnej strony.

## Instalacja pełnego wydania

Zatrzymaj dotychczasowy `run_studio.py` i jego proces brokera. Rozpakuj ZIP w Downloads, poza katalogiem projektu. W PowerShell uruchom z rozpakowanego katalogu `LION_POLYHEDRAL_ARTIFACT_R1`:

```powershell
.\APPLY_R11.ps1 -Apply
```

Domyślny cel: `C:\Users\OPERATOR\PycharmProjects\0!n`. Dla innej lokalizacji dodaj `-Target 'pełna ścieżka'`. Instalator wymaga użytkownika OPERATOR, sprawdza manifest, zachowuje workspace i pliki użytkownika, wykonuje kopię zmienianego kodu i zatrzymuje się przy nieznanych zmianach lokalnych. Nie nadpisuj takich konfliktów ręcznie. Bez `-Apply` otrzymasz plan zmian. Cofnięcie zarządzanego kodu: `-RollbackBackup 'ścieżka kopii wskazana przez instalator' -Apply`; dane i skutki komunikacji są odrębną historią.

Uruchom zwykły `run_studio.py`, odśwież stronę `Ctrl+F5`. Nie jest potrzebna nowa usługa ani nowy port. Dotychczasowy transport SaaS R10 uruchamia się w tle podczas standardowego startu Studio. Przycisk **Sesja SaaS / logowanie** pokazuje jego przeglądarkę, kiedy potrzebne jest zalogowanie lub sprawdzenie sesji.

## Co konfiguruje operator

| Element | Funkcja |
|---|---|
| Urządzenie | Wybór transportu SaaS, LOCAL, zarejestrowanego workera lub deterministycznego mappera JSON |
| Kontrakt | Typy i ograniczenia wejścia oraz wyjścia |
| Zmienna | Typowana wartość, niezmienna rewizja i pochodzenie wyniku |
| Bind | Urządzenie + kontrakt + zakres + prompt + materiały + zmienne + uczestnicy + mosty HMK |
| Funkcja | Konkretna rewizja bindu, wartości domyślne i dostępność w Pokładzie |
| Sesja | Zamrożony kontekst, konkretne rewizje funkcji i bindu, oddzielna tożsamość rozmowy |
| Wywołanie | Plan, dane wejściowe, adresat, stan transportu, odpowiedź i wynik walidacji |

Uruchomienie aplikacji tworzy gotowe połączenie **Rozmowa z projektem LION**, korzystające z natywnego projektu SaaS LION znanego R10. Można je wybrać w Pokładzie i rozmawiać ogólnie, bez przypisywania misji.

**Bindy → Nowy** tworzy konfigurację. Następnie **Utwórz funkcję w Pokładzie → Utwórz → Otwórz w Pokładzie**. W chacie **Podgląd** przygotowuje prompt i manifest kontekstu; **Wyślij** wykonuje dokładnie przygotowane wywołanie. Sam zapis konfiguracji, otwarcie okna i odświeżanie stanu nie wysyłają pytań.

Zmiana bindu nie przepina istniejących funkcji ani sesji. Formularz pokazuje zapisaną rewizję oraz przycisk **Powiąż aktualną rewizję**, jeśli istnieje nowsza. Zapisz funkcję po takim wyborze. Nowa sesja użyje jej konfiguracji; **Następca według wybranej funkcji** zamraża poprzednią sesję i tworzy nową rozmowę, z nową epoką powiązania. Historyczna sesja pozostaje czytelna.

## Misja i kompletne poddrzewo

W bindzie ustaw zakres **Misja**, ID misji i źródło kontekstu. Dostępne są zapisany projekt Studio, pełny katalog architektury i pełne poddrzewo Bazy Artefaktów. **Użyj zaznaczenia w Studio** rozpoznaje źródło projekcji i wskazany korzeń. Najpierw zapisz zmiany sceny.

Backend pobiera wszystkie potomne węzły korzenia, relacje wewnętrzne i osobny wykaz relacji przekraczających granicę. Nie używa stronicowanego wycinka widoku 3D. Snapshot przechowuje pełne rekordy węzłów; zapisuje również ich hierarchię jako dzieci przestrzeni operacyjnej w Bazie Artefaktów. Kontekst nie jest obcinany. Zbyt duży zakres kończy się komunikatem z prośbą o wybór mniejszego, ale kompletnego poddrzewa.

Dla katalogu i projektu kontrolowana jest rewizja całego źródła. Dla Bazy Artefaktów bind zapisuje dodatkowo digest całego poddrzewa i jego relacji: zmiana potomka jest wykrywana również wtedy, gdy rewizja korzenia nie wzrosła. **Odczytaj nowy snapshot poddrzewa** pozwala jawnie przyjąć zmieniony zakres, po czym należy zapisać bind i funkcję.

W **Uczestnicy / drony logiczne** dodaj identyfikator `drone:...`, nazwę i rolę. Chat pozwala kierować kolejne wiadomości do wskazanego drona w tej samej rozmowie misji. Rola drona jest częścią kontekstu dla modelu. Nie uruchamia samodzielnie równoległego procesu. Opcjonalny `worker_function` wskazuje osobną, konkretną rewizję funkcji zarejestrowanego workera. Po poprawnym wyniku drona przycisk **Przekaż do workera drona** przygotowuje takie połączenie. Operator ustala mapowanie danych i wykonuje krok.

## Dane deterministyczne ↔ modele

Prompt obsługuje podstawienia `{{input.message}}`, `{{variables.budzet}}`, `{{target.id}}`. Zmienne są przypięte rewizją i digestem. Wartości oraz kontrakt odpowiedzi trafiają do kontekstu jako jawny JSON. RAG w tej wersji oznacza wskazane przez operatora materiały tekstowe, przechowywane razem z bindem. Można wgrać `.txt`, `.md`, `.json` lub `.csv`. Nie ma automatycznego wyszukiwania wektorowego ani binarnych uploadów plików do ChatGPT: materiały są serializowane w treści promptu, z manifestem i hashami transportu R10.

Kontrakty obsługują `object`, `array`, `string`, `number`, `integer`, `boolean`, `null`, `properties`, `required`, `additionalProperties`, `items`, `enum`, zakresy liczb, długości i limity tablic. Nie wykonują kodu ani zewnętrznych `$ref`. Odpowiedź dla portu JSON musi być poprawnym JSON-em (dopuszczony pojedynczy blok fenced JSON). Niezgodna odpowiedź jest zachowana jako `OUTPUT_INVALID` i nie może zostać użyta jako sprawdzony wynik.

**Połącz wynik z funkcją** otwiera nową sesję i formularz mapowania portów. Przykład: `{"value":"/output/result"}`. **Zapisz wynik jako zmienną** zapisuje typowany wynik wraz z ID wywołania i digestem. Mapper JSON działa lokalnie, np. `{"wynik":"/input/value","limit":"/variables/budzet"}`. Są to wskaźniki JSON Pointer; nie ma `eval`, skryptów ani ukrytego wykonywania poleceń.

## Historia i granice

Konfiguracja oraz historia znajdują się w `workspace/communication/devices.sqlite3`; transport zachowuje `workspace/holomosaic/broker.sqlite3`. Poprzednie rozmowy R10 pozostają dostępne w historii transportu. Nie są automatycznie przypisywane do nowych misji ani ponownie wysyłane.

Rewizje konfiguracji, przestrzenie, drony, sesje, wywołania i wyniki są publikowane do Bazy Artefaktów przez trwałą kolejkę. Awaria projekcji nie powtarza wysyłki. Zakładka **Przestrzenie i historia → Synchronizuj Bazę Artefaktów** pokazuje pozostałe wpisy i błędy, przetwarza do 100 wpisów na krok. Chat pokazuje po 50 wywołań ze stronicowaniem, lista ostatnich sesji do 200; wszystkie rekordy pozostają w bazie i są dostępne po ID przez API.

Limity: do 2000 węzłów i 95 kB serializacji poddrzewa, 8 materiałów tekstowych po 32 kB, 32 zmienne i 64 uczestników bindu. Łączny prompt podlega także limitowi R10; przekroczenie zatrzymuje planowanie, bez cichego skracania.

SaaS wymaga działającej sesji właściciela i dostępnego projektu. Samo lokalne utworzenie sesji nie oznacza jeszcze powstania wątku na SaaS. Powiązanie jest potwierdzane dopiero po wysyłce i ponownym odczycie natywnej rozmowy. Stan niepewny wymaga odczytu istniejącego wątku; nie uruchamia automatycznej ponownej wysyłki.

R11 składa lokalne urządzenia i kontrakty z istniejącymi adapterami LION. Nie instaluje usług peerów federacji, nie nadaje uprawnień do wykonywania misji i nie udaje uruchomionej autonomicznej floty. Źródła, odpowiedzialności i zakres walidacji: `R11_FEDERATION.md` oraz `../reports/r11/`.
