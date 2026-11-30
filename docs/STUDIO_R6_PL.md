# Studio R6 — odczyt, artefaktyzacja i pętla ewolucji

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

R6 dodaje wykonywalny rdzeń artefaktyzacji i zakładkę **Fabryka** na pokładzie sterowania. Projekt 3D nadal używa formatu `lion.polyhedral.studio/v2`. Dotychczasowe projekty, katalogi, połączenia Mission Control, LPCL i modele zachowują swoje role.

## Aktualizacja w obecnym projekcie PyCharm

Zatrzymaj `run_studio.py`. Rozpakuj nową paczkę obok projektu, przejdź do jej katalogu `LION_POLYHEDRAL_ARTIFACT_R1` i wykonaj:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\APPLY_R6.ps1" -Apply
```

Skrypt używa interpretera dotychczasowego projektu, sprawdza integralność oraz lokalne konflikty i tworzy kopię zmienianych plików. Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. Parametr `-Target` pozwala wskazać inny projekt. Zachowane są m.in. `.git`, `.idea`, `.venv`, `uv.lock`, `workspace` i `results`. Brak zapisów w planie oznacza, że zarządzane pliki już odpowiadają wydaniu. Polecenie nie zmienia trwale polityki PowerShell.

Uruchom ponownie `run_studio.py` w PyCharm, następnie odśwież stronę przez **Ctrl+F5**. Otwórz pokład sterowania i **Fabryka**. Nie są potrzebne dodatkowe zależności pip.

## Pierwszy odczyt i obserwacja zmiany

1. W Fabryce wybierz **Przykład źródła**, następnie **Odczytaj obiekt**. Profil wiąże `/amount` z parametrem liczbowym w sekundach i portem wyjściowym. Otrzymasz odczyt, artefakt z 14 ścianami i potwierdzenie niezależnego brokera.
2. Zmień `amount` z `4` na `6`, pozostawiając tę samą tożsamość, i ponów odczyt. ID artefaktu pozostanie takie samo. Zmieni się digest treści i ID odczytu, a delta pokaże zmianę.
3. Wybierz **Przykład odbiorcy** i odczytaj go. Jawne `null` oznacza zaobserwowaną pustą wartość. Brak pola, błędny typ, `0` i `false` mają odrębne znaczenia.
4. **Odśwież dziennik** i **Wczytaj głowę i historię** pozwalają wrócić do odczytów po ponownym uruchomieniu Studio. Głowa to ostatnia przyjęta interpretacja w tym workspace; nie jest automatycznym dowodem aktualności zewnętrznego pliku.

Obiekt w polu wejściowym musi być poprawnym JSON. Adapter dokumentu przyjmuje tekst JSON lub `{ "text": "...", "media_type": "text/plain" }`. Adapter katalogu wymaga jawnego rekordu z `id`, `name` i `kind`. Nowe typy obiektów można obsłużyć przez zaufany adapter Python rejestrowany w kodzie hosta; dane JSON nie rejestrują funkcji ani importów. Własności dowolnej instancji Python nie są automatycznie wykonywane podczas odczytu.

Profil ma osobne `id`, `version`, `geometry`, `face_bindings`, `parameter_bindings` i `ports`. Puste pole profilu wybiera gramatykę 14 ról bez dopowiadania parametrów. Kontekst przechowuje deklaracje źródeł, rodzica i osi 9D. Podanie ścieżki w kontekście nie uruchamia odczytu tego pliku. Wektor źródeł samoopisu powstaje przez osobny rzeczywisty odczyt.

## Relacje i proces

Przejdź do części **Projekcja i proces**. Zbuduj projekcję dwóch odczytów, wybierz port źródłowy i docelowy oraz jawny kontrakt, a następnie dodaj relację i ponownie zbuduj projekcję. Kreator tworzy relację `dataflow`, binding parametrów, warunek i piny rewizji.

**Kompiluj proces** sprawdza zadeklarowany przepływ, kontrakty, typy, jednostki, granice rodziców, aktualność rewizji, bramki oraz konkurencyjne zapisy. Wynik READY jest planem analizy danych. Nie uruchamia automatycznie providera ani workerów. Relacja opisowa, np. import czy podobieństwo, nie staje się przepływem wykonawczym.

Sprzężenie zwrotne wymaga jawnych limitów w polu `feedback_bounds`, np. `{ "relacja-ab": 3, "relacja-ba": 3 }`. UNKNOWN i nieograniczony cykl blokują harmonogram. Same położenie, obrót lub rozmiar bryły nie ustalają kontraktu ani kolejności wykonania.

**Otwórz projekcję w 3D z powrotem** zmienia perspektywę i zachowuje powrót do poprzedniego modelu. **Dodaj / aktualizuj w bieżącym modelu** wprowadza odczytane artefakty do obecnego projektu z cofaniem. Zachowuje istniejące położenia; obce ręczne artefakty o kolidującym ID wymagają rozstrzygnięcia. Zapis projektu pozostaje osobną czynnością.

## Studio odczytuje własny kod

W części **Samoopis rzeczywistego kodu Studio** pozostaw pusty katalog, aby wskazać uruchomiony projekt źródłowy, i wybierz **Odczytaj budowę Studio**. Możesz też jawnie wskazać katalog PyCharm. Tryb filesystem odczytuje bieżące pliki; tryb Git wybrany commit/ref bez zmiany checkoutu. Wyniki mają oddzielne piny źródłowe.

Deskryptor `configs/self-model.json` deklaruje system, warstwy, adaptery i punkty wejścia. Odczyt sprawdza ich pokrycie w źródłach. `run_studio.py` oraz `server.main` są elementami composition root. Importy i wywołania AST pozostają statycznymi kandydatami, z zakresem linii i hashami. Ich obecność nie dowodzi połączenia runtime.

Scena ma domyślnie limit 300 artefaktów; pełne pokrycie i pominięcia są raportowane osobno. Brak obiektu w częściowym odczycie nie dowodzi jego usunięcia. Pełne odczyty elementów sceny zachowuje dziennik i można je rozwiązać po `reading_id`. Zainstalowany wheel bez wskazanego katalogu źródeł zwraca `SOURCE_ROOT_NOT_CONFIGURED` zamiast modelować zależności site-packages jako projekt użytkownika.

## Skończona pętla ewolucji

W części **Ewolucja** wczytaj bieżący model jako bazę. Możesz podać jawny projekt kandydata lub ograniczony algorytm istniejącego formatu `lion.model-algorithm/v1`. Zachowaj kryteria walidacji i kontraktów oraz ustaw liczbę generacji. API dopuszcza maksymalnie 16 generacji; interfejs zaczyna od niewielkiego budżetu.

`evolve` ocenia wszystkie generacje wobec pierwotnej bazy i przypiętego digestu kryteriów. Zachowuje kontrprzykłady, kandydata i plan. Domyślny tryb `provided` kończy pierwszy plan stanem `AWAITING_READBACK`. Tryb `simulated` wymaga jawnego wyboru i oznacza odczyt syntetyczny. Dostarczony projekt readback również nie jest sam w sobie atestacją runtime. Rozbieżność lub UNKNOWN zatrzymują dalszą pętlę.

Zastosowanie wybranego kandydata zmienia model 3D z możliwością cofnięcia. Jeżeli baza zmieniła się od rozpoczęcia eksperymentu, interfejs odmawia nałożenia wyniku. R6 nie wykonuje automatycznego refaktoru repozytorium. Osobny provider kodu nadal otrzymuje konkretny plan plików, preimage, digest, generację, symulację i readback w swojej granicy odpowiedzialności.

## Kod i trwałość

| Element | Odpowiedzialność |
|---|---|
| `artifact_core/` | Czysty odczyt, profil, niezmienna obserwacja i projekcja v2 |
| `artifact_service.py` | Zastosowania oraz SQLite dziennika odczytów |
| `self_reading.py` | Odczyt źródeł i własnej konstrukcji bez importowania badanego kodu |
| `artifact_evolution.py` | Delta, kompilacja procesu, kandydaci, falsyfikacja i readback |
| `routing_broker.py` | Niezależny routing providerów i potwierdzenia |
| `core_api.py` | Adresy wewnętrznego CLI generowane z kontraktów portów |
| `control_plane.py`, `server.py`, `web/` | Adaptery HTTP i interfejs użytkownika |

`workspace/readings.sqlite3` deduplikuje pełne odczyty po `reading_id`, zachowuje zdarzenia odczytu i głowę po `identity_ref`. Pin poprzednika umożliwia porównanie i warunkowe przyjęcie; nieaktualna próba pozostaje zapisana, lecz nie przesuwa głowy. Niezgodny pin treści również blokuje projekcję. Próby UNSUPPORTED zachowuje odrębny dziennik routingu. `routing.sqlite3` przechowuje request, wynik i hashlinked receipt także dla operacji analitycznych.

Ten sam mechanizm jest dostępny przez `run_core.py invoke` i samodzielny `run_broker.py`. Przykład w PowerShell, z katalogu projektu:

```powershell
'{"operation":"artifact.observe","arguments":{"identity_ref":"urn:example:decision","value":{"accepted":false,"score":0}}}' | python .\run_core.py invoke
'{"operation":"studio.self.read","arguments":{"source_mode":"filesystem","max_files":2000}}' | python .\run_core.py invoke
```

Providery R6 to `artifact.observe`, `artifact.project`, `artifact.reconcile`, `artifact.process.compile`, `artifact.evolve`, `artifact.readings`, `artifact.reading`, `artifact.history` i `studio.self.read`. Efekt wykonawczy tych operacji pozostaje NONE. Pełne założenia i wykonywalne przykłady: [ARTIFACTIZATION_AND_EVOLUTION_R6_PL.md](ARTIFACTIZATION_AND_EVOLUTION_R6_PL.md). Techniczny podział projektu i etapy Git: [SELF_MODEL_AND_MIGRATION_R6_PL.md](SELF_MODEL_AND_MIGRATION_R6_PL.md).
