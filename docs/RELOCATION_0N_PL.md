# 0!n — lokalizacja projektu

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Korzeń projektu: `C:\Users\OPERATOR\PycharmProjects\0!n`. Start: `run_studio.py`.

Materiały z katalogu Documents/LION/0!n zachowano w `docs/legacy-lion/` z oryginalnymi nazwami i bajtami. Bieżące instrukcje pozostają w `docs/`.

Nazwa projektu to 0!n. `lion.polyhedral.studio`, `polyhedral`, `studio:*` i `local:LION_POLYHEDRAL_ARTIFACT_R1` pozostają stabilnymi identyfikatorami. Zmiana etykiety nie tworzy nowych artefaktów. Pakiety Python zachowują poprawne nazwy importów; `0!n` nie jest identyfikatorem modułu Python.

Bazy zachowują wcześniejsze rewizje. Zmiany nazw i lokalizatorów w bieżących modelach powstają jako nowe rewizje przez Store.save i CatalogStore.save. Historyczne skróty, indeks Git, stare raporty, archiwa i RAG pozostają zachowane. Przeniesiony lokalizator nie potwierdza aktualności wcześniejszego odczytu.

W PyCharm otwórz nowy korzeń i wybierz interpreter `.venv/Scripts/python.exe`. Rejestr SDK PyCharm poza projektem może nadal wskazywać dawny katalog. Używaj run_studio.py lub START_0N.ps1. Jawnie rozpoznane launchery Python są zachowane jako .exe.pre-relocation; przenośne pliki .cmd wywołują ten sam punkt wejścia.

Plany i bindingi brokera oraz ich historia nie są przepisywane. Przed kolejnym efektem wymagają ponownego sprawdzenia ścieżek, źródeł i dopuszczenia. Przed rollbackiem zamknij aplikację i PyCharm. Rollback odmówi działania po zmianach w nowym projekcie; nie usuwa wtedy pracy użytkownika.
