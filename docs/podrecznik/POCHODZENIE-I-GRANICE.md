# Pochodzenie kodu i granice integracji

Rozwój `0!n` obejmuje własny kod Studio, kopie wybranych modułów innych projektów oraz połączenia z osobno uruchamianymi usługami. Do odtworzenia wydania potrzebne są różne dane dla każdego z tych przypadków. Własny kod identyfikuje commit Studio. Skopiowany moduł ma ponadto źródłowy commit, ścieżkę i zakres adaptacji. Usługa działająca poza procesem Studio ma własny profil, proces oraz sprawdzenie gotowości.

## Kod z przypisanym źródłem

| Składnik | Źródło i wersja | Co przekazano z kodem |
| --- | --- | --- |
| LPCL i sterownik faz | `DonkeyJJLove/ai_platform`, commit `d367e47cf4f72e450cc212908b2cdfed14ceb805` | Sześć modułów, zapis zmian importów kompilatora, identyfikatory Git i SHA-256. [Manifest](../../src/lion_studio/data/lpcl_compiler_provenance.json) · [Apache License 2.0](../../src/lion_studio/data/LPCL_VENDOR_LICENSE.txt) |
| Kontrakty semantyczne problemu | Ten sam commit `ai_platform` | Cztery moduły dotyczące intencji, planu zapytania, koperty kontekstu i struktury semantycznej. [Manifest](../../src/lion_studio/data/problem_semantics_origin.json) · [Apache License 2.0](../../src/lion_studio/data/LPCL_VENDOR_LICENSE.txt) |
| Lokalna księga rozmów R24 | `ai_platform`, bazowy `d367e47…` oraz wydanie panelu `3aaaf2e97a71193cab604d0b033e9a2f46d931cb` | Pliki domeny, schematu, kontraktów i jawnie opisane adaptacje funkcji zapisu oraz importów. [Źródła poszczególnych plików](../../src/lion_studio/r24_ledger/SOURCE.json) · [Apache License 2.0](../../src/lion_studio/r24_ledger/LICENSE.txt) |
| HMK | `DonkeyJJLove/chunk-chunk`, commit `b8327059360b675d01d091d70ef3eaef17ed1972` | Moduł semantyki procesu, protokół YAML, ścieżki oryginalne i skróty plików. [Manifest](../../src/lion_studio/data/HMK_VENDOR_ORIGIN.json) · [MIT](../../src/lion_studio/data/HMK_VENDOR_LICENSE.txt) |
| Acorn | Parser JavaScript 8.18.0 projektu `acornjs/acorn` | Dystrybucja CommonJS, jej SHA-256, informacja o pochodzeniu oraz tekst licencji. [Manifest](../../src/lion_studio/_vendor/acorn/PROVENANCE.json) · [MIT](../../src/lion_studio/_vendor/acorn/LICENSE) |

W momencie opracowania przewodnika w korzeniu projektu nie było pliku `LICENSE`, a metadane `pyproject.toml` nie wskazywały wspólnej licencji dla całego Studio. Informacje w tabeli opisują wskazane komponenty. Przy aktualizacji komponentu zachowaj jego tekst licencyjny i oznaczenia autorstwa, zapisz nowy commit i sprawdź skróty faktycznie przeniesionych plików. Test LPCL odtwarza dodatkowo tożsamość źródłową po uwzględnieniu lokalnej zmiany importów. [Metadane dystrybucji](../../pyproject.toml) · [Test pochodzenia LPCL](../../tests/test_studio_lpcl.py)

## Kopia kodu, deklaracja i uruchomiona funkcja

Księga R24 może lokalnie utrwalić wiadomość i zdarzenie `PERSISTED`. Odczyt po ponownym otwarciu bazy sprawdza trwałość. Weryfikacja wysyłki do modelu wymaga ponadto odpowiedzi dostawcy i jej powiązania z właściwą rozmową. Deskryptory federacji w `data/federation_sources.json` opisują pochodzenie i role komponentów. Informację, czy konkretny proces działa w danej instalacji, daje bieżący odczyt wykonawcy. [Księga R24](../../src/lion_studio/r24_ledger/cli.py) · [Deskryptory federacji](../../src/lion_studio/data/federation_sources.json)

Kompilator LPCL i adapter Help mają źródła w Studio. Profil środowiska referencyjnego nadal wykorzystuje bramkę ze wskazanego wydania panelu oraz oddzielne usługi Mission Control, ingress i transportu MCP. Weryfikator zewnętrznego wydania sprawdza korzeń Git, commit, drzewo i śledzone pliki. Sama obecność wybranych modułów w checkoutcie `0!n` nie spełnia pełnego warunku przełączenia tej bramki. Po zmianie właściciela funkcji trzeba odtworzyć jej wejście, wynik i obserwację po stronie konsumenta. [Weryfikacja źródeł runtime](../../src/lion_studio/runtime_bootstrap.py)

## META-SBOM

META-SBOM pozostaje projektowaną warstwą zabezpieczeń. Bieżący rejestr Studio sprawdza tożsamość i oczekiwaną rewizję artefaktu, zapisuje dokument oraz jego historię w transakcji SQLite. Jest to konkretne miejsce przyszłej kontroli publikacji. Osobny mandat musiałby identyfikować dozwolony zasób, wersję i treść. Rejestr powinien sprawdzić mandat względem składanej wersji w tej samej transakcji, która dokonuje zapisu. Dla innych efektów, takich jak wysyłka wiadomości, właściwa kontrola należy do wykonawcy danej operacji. [Rejestr artefaktów](../../src/lion_studio/artifact_registry.py)

Próba odbiorcza takiej integracji powinna wykazać trzy różne skutki. Zgodna publikacja tworzy jedną dozwoloną wersję. Powtórzenie tej samej autoryzowanej operacji wskazuje tę wersję. Zmiana zasobu lub treści po zatwierdzeniu prowadzi do odmowy i nie tworzy nowej wersji. Wynik odczytuje się przez niezależne połączenie z bazą. Dotychczasowe testy rejestru obejmują rewizje i konflikt pisarzy. Pełnej ochrony META-SBOM w Studio jeszcze nie zweryfikowano. [Testy rejestru](../../tests/test_studio_artifact_registry.py)
