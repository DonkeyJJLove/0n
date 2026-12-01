# Jak czytać dokumentację Studio

| Pytanie | Gdzie szukać |
| --- | --- |
| Jak uruchomić moją kopię i otworzyć projekt? | [Pierwsze uruchomienie](podrecznik/START.md) i [podręcznik operatora](podrecznik/OBSLUGA.md). |
| Który moduł odpowiada za daną operację? | [Architektura Studio](podrecznik/architektura.md) wskazuje implementacje, a [API i dane](podrecznik/api-i-dane.md) prowadzi od trasy do właściciela zapisu. |
| Co model AI może odczytać i powiązać ze źródłem? | [Model dokumentacji](model/README.md) opisuje operacje dostępne w Studio. [Mapa powiązań](model/architecture.index.json) wskazuje wersjonowane dokumenty, pliki i symbole. |
| Co sprawdzić przed opublikowaniem zmiany? | [Rozwój i testy](podrecznik/ROZWOJ-I-TESTY.md) obejmuje inwentarz Git, testy i budowanie dystrybucji. [Decyzja operatora](podrecznik/META-SBOM.md) opisuje dopuszczenie konkretnego planu zapisu. |
| Co rzeczywiście wydarzyło się na stanowisku? | [Nadzór i raporty](podrecznik/NADZOR.md) oraz [diagnostyka](podrecznik/UTRZYMANIE.md) wskazują lokalne dzienniki, identyfikatory i świadectwa. |

Instrukcje i raporty oznaczone numerem wydania, m.in. `R14_INSTALL_PL.md`, opisują stan z tego wydania. Zachowują ścieżki używane przez dawne paczki aktualizacyjne. Przy odtwarzaniu wydania zacznij od jego rewizji Git i instrukcji z tej samej paczki. Bieżące procedury opisuje [podręcznik](podrecznik/ROZWOJ-I-TESTY.md). [Pochodzenie komponentów](podrecznik/POCHODZENIE-I-GRANICE.md) wskazuje właścicieli, licencje i przypięte źródła z innych projektów.
