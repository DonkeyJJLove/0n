# R16.7.6 — poprawka PORT_EXTRA podczas odbioru kontekstu

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

## Co naprawiono

W zgłoszonej misji odpowiedź na pierwszą część zawierała prawidłowy part_digest oraz dodatkowo part_index, part_count, data_digest, status RECEIVED_UNVERIFIED i efekty NONE. R16.7.5 odrzucał całość jako PORT_EXTRA: output. Pełny zamknięty schemat ACK był ponadto zastępowany skrótem w projekcji kanonicznej, mimo że instrukcja odpowiedzi nie opisywała go w całości.

Nowe misje zachowują pełny schemat ACK w promptach LPCL 1.2, mają dosłowny przykład dwupolowego JSON i odrębny parser zgodności. Parser przyjmuje kanoniczne dwa pola albo jawnie dozwolone odbite metadane po porównaniu numeru części, liczby części i obu hashów. RECEIVED_UNVERIFIED nie oznacza weryfikacji przez model. Efekty muszą pozostać NONE. Nieznane pola, powtórzone klucze, inne typy, inne hashe i deklaracje VERIFIED/APPROVE nadal zatrzymują przetwarzanie przed kolejnym pakietem lub workerem.

Dodatkowo wielkość nowych pakietów uwzględnia kodowanie cudzysłowów i ukośników w LPCL i JSON. Treść składa się z powrotem bez utraty znaków. Limity aplikacji i transportu pozostają obowiązujące. Diagnostyka misji zawiera ostatnią odpowiedź ACK, jej hash oraz sprawdzone metadane; szczegóły można rozwinąć w UI.

## Instalacja

Paczka jest przeznaczona do zweryfikowanej instalacji R16.7.5. Zachowuje workspace, historię, istniejącą sesję i profil transportu. Nie ponawia ani nie usuwa wcześniejszych misji. Stare, przypięte programy zachowują swój kontrakt; poprawka dotyczy nowo przygotowanych misji.

Zatrzymaj Studio przyciskiem Stop w PyCharm i zamknij natywny broker, jeśli działa. Rozpakuj poza projektem. W katalogu zawierającym APPLY_R16_7_6.py wykonaj:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_7_6.py -Apply
```

Bez -Apply instalator pokaże tylko plan. Nie nadpisuje nieznanych zmian, zapisuje kopię aktualizowanych plików i nie zamyka procesów siłą.

Uruchom Studio normalnym sposobem, odśwież UI przez Ctrl+F5 i przygotuj nowe zadanie z tym samym celem. Możesz użyć „Nowy opis rozwoju”. Nie wznawiaj starego odrzuconego programu. Wersja serwera: 16.7.6-rc1.

## Zakres weryfikacji

WYNIK_TESTOW.json opisuje testy dokładnej zapisanej odpowiedzi, potwierdzeń w obu etapach SaaS, workerów LOCAL, recenzji, zapisu, zamkniętych kontraktów, rzeczywistego kompozytora promptów i instalatora. Providerzy w testach procesu są kontrolowani. Nie deklarujemy nowego przebiegu na rzeczywistym koncie SaaS; instalator nie wysyła do niego zapytań.

Na hoście testowym antywirus zablokował historyczny plik testowy automatic_context_r16_7_5.html. Nie dołączamy go do tej poprawki. Ten jeden scenariusz interfejsu ma w raporcie stan BLOCKED_BY_ANTIMALWARE; kontrolowane testy procesu i pozostały test Electron są rozliczone osobno. Ustawienia ochrony nie były zmieniane.
