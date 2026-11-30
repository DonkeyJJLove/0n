# R16.2 — poprawka sesji i połączenia brokera Node w tle

W przykładach historycznych `OPERATOR` oznacza konto właściciela instalacji. Przed użyciem polecenia wstaw właściwą nazwę konta i ścieżkę profilu.

Paczka aktualizuje **rozpoznaną instalację R16 albo R16.1**: łącznie 128 dokładnych wariantów manifestu z opublikowanych archiwów `LION_BACKGROUND_MISSIONS_R16.zip` i `LION_CANONICAL_NODE_FIX_R16_1.zip`. Można przejść bezpośrednio z R16 do R16.2. Nie trzeba wcześniej nakładać R16.1. Instalator nie zastępuje nieznanych zmian użytkownika.

Wersja poprawia przygotowanie lokalnego katalogu źródeł dla istniejącego `ai_platform`, rozdziela połączenie brokera Node w tle od jawnego logowania oraz porządkuje obserwację rozmowy. Lokalny test instalatora ani uruchomienie usługi nie potwierdzają wykonania pytania na koncie ChatGPT. Taki wynik wymaga rzeczywistej odpowiedzi, powiązanej z konkretnym wątkiem. Paczka nie stanowi poświadczenia bezpośredniego transportu HTTP do SaaS.

Rozpakuj ZIP w Downloads, **poza projektem**. Otwórz katalog `LION_BACKGROUND_SESSION_FIX_R16_2`, zawierający `APPLY_R16_2.py`. Zatrzymaj Studio w PyCharm oraz uruchomiony broker tego projektu. Nie trzeba zamykać wszystkich okien przeglądarki.

Plan bez zapisu:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_2.py
```

Zastosowanie poprawki:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_2.py -Apply
```

Domyślny cel to `C:\Users\OPERATOR\PycharmProjects\0!n`. `-Target 'pełna ścieżka'` wskazuje inny katalog. Plik `.py` wykonuje Python; nie uruchamiaj go przez `powershell.exe -File`. Konflikt plików albo aktywny proces projektu zatrzymuje instalację przed nadpisaniem.

Instalator zachowuje dane `workspace`, konfigurację połączenia, profil logowania, `.git`, `.venv`, wyniki i pozostałe własne pliki użytkownika. Kopia zmienianych plików i dziennik `restore.json` powstają w `.lion-upgrade-backups`. Samo `-Apply` nie uruchamia usług i nie wysyła pytania do SaaS.

Po instalacji uruchom aplikację:

```powershell
Set-Location -LiteralPath 'C:\Users\OPERATOR\PycharmProjects\0!n'
& '.\.venv\Scripts\python.exe' -B '.\run_studio.py'
```

Pozostaw terminal otwarty, otwórz `http://127.0.0.1:18765/` i odśwież przez **Ctrl+F5**. Konfigurację i rozróżnienie połączenia od logowania opisuje [R16_2_KOMUNIKACJA_PL.md](R16_2_KOMUNIKACJA_PL.md). Brak sesji, źródeł lub usługi powinien zostać pokazany jako konkretna przyczyna zatrzymania; lokalna kolejka nie dowodzi utworzenia wątku na koncie.

## Przywrócenie poprzedniego kodu

Po zatrzymaniu Studio użyj dokładnej ścieżki kopii podanej przez instalator:

```powershell
& 'C:\Users\OPERATOR\PycharmProjects\0!n\.venv\Scripts\python.exe' -B .\APPLY_R16_2.py -RollbackBackup 'ścieżka kopii podana przez instalator' -Apply
```

Bez `-Apply` polecenie tylko pokazuje plan. Późniejsze własne zmiany blokują ich automatyczne nadpisanie. Przywrócenie kodu zachowuje historię i dane workspace. Nie cofa wiadomości wysłanych wcześniej do zewnętrznego SaaS.
