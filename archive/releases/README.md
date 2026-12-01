# Historyczne wydania Studio

W [manifests](manifests/) znajdują się oryginalne manifesty, wymagania i pokwitowania dawnych wersji. Ścieżki zapisane w tych plikach odnoszą się do układu odpowiadającej im paczki. Na przykład `MANIFEST.json` opisuje 2544 pozycje historycznej dystrybucji. Pełny wykaz plików bieżącego commita generuje [narzędzie inwentaryzacji](../../tools/repository_inventory.py).

Katalog [installers](installers/) przechowuje skrypty `APPLY_R*` dla określonych wydań. W dawnym ZIP-ie instalator, manifest i ładunek muszą znajdować się pod ścieżkami przewidzianymi przez to wydanie. Do odtworzenia wybierz jego instrukcję, generator i zgodne wejście. Do instalacji obecnej wersji służy [podręcznik](../../docs/podrecznik/START.md).

Przy porządkowaniu repozytorium przeniesiono 69 plików manifestów i 15 instalatorów. Każdy zachował bajty pliku z głównego katalogu w commicie `f73b4cf42400e6f23c37db29f38387202dc08d11`. Używany przez diagnostykę [CHECKPOINT.json](../../CHECKPOINT.json) znajduje się w katalogu głównym. Zasady przygotowania następnego wydania opisuje [Rozwój i testowanie](../../docs/podrecznik/ROZWOJ-I-TESTY.md).
