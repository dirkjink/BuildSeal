# BuildSeal – Fingerprints und Signaturen für Linux, macOS und Windows

Du kannst Version, Fingerprint und Signatur einer ELF-, Mach-O- oder PE-Datei prüfen, ohne das Programm zu starten. Für SHA-256 brauchst du keinen Schlüssel. Für Ed25519 brauchst du einen öffentlichen Schlüssel, dessen Herkunft du unabhängig vom Binary überprüft hast.

**Für den Betrieb** eignet sich ein eingebetteter Fingerprint zum Erkennen unbeabsichtigter Änderungen. Um genau ein freigegebenes Binary zu identifizieren, vergleiche den vollständigen SHA-256-Wert mit einem vertrauenswürdigen, getrennt gespeicherten Sollwert. Eine geprüfte Signatur bindet das Binary an den verwendeten Schlüssel. Auch ältere Releases können gültige Signaturen besitzen.

Für die optionale Signaturprüfung beim Programmstart durch den Kernel siehe [Linux IMA](#linux-ima). Dort findest du auch die Befehle zur Prüfung der IMA-Signatur mit OpenSSL oder `evmctl`.

Direkt zu [Linux mit OpenSSL](#mit-linux-bordmitteln-und-openssl-prüfen), [macOS](#macos), [Windows](#windows), [Prüfzielen](#prüfziele) und [Dateiformat](#was-wird-gehasht-und-signiert).

## Gemeinsame Prüfung

Die Beispiele verwenden `BuildSeal.cmake` und `target_build_seal()`. Beim Konfigurieren des Beispielprojekts aktiviert `-DBUILDSEAL_NATIVE_SIGNATURE=ON` den passenden Signierer. Im eigenständigen Prüfskript wählst du mit `-DBUILDSEAL_NATIVE_SIGNATURE=IMA`, `CODESIGN` oder `AUTHENTICODE` das erwartete Verfahren. Die bisherigen Kurzformen wie `-DBINARY` und `-DFIELD` gelten weiterhin.

Die Datei lässt sich auf einem Prüfhost auch ohne den zugehörigen Build-Ordner lesen. Verwende für `BUILDSEAL_BINARY` das Programm selbst. Bei einer macOS-App ist das die Datei unter `Contents/MacOS/`. Die CMake-Skripte erkennen das Format anhand der Datei. Für ELF verwendet das Leseskript GNU `readelf`. PE und Mach-O liest der mitgelieferte Python-Helfer.

```sh
cmake -DBUILDSEAL_BINARY=build/MyApplication -P cmake/ReadBuildSeal.cmake
cmake -DBUILDSEAL_BINARY=build/MyApplication -DBUILDSEAL_FINGERPRINT_MODE=BOTH -P cmake/VerifyBuildSeal.cmake
```

Ersetze den Beispielpfad durch den Pfad zur zu prüfenden Datei. `-DBUILDSEAL_FIELD=version` oder `-DBUILDSEAL_FIELD=build` liefert nur das einzelne Feld. Soll zusätzlich Ed25519 geprüft werden, ergänze vor `-P` die Optionen `-DBUILDSEAL_SIGNATURE_MODE=BOTH -DBUILDSEAL_PUBLIC_KEY=/pfad/release-public.pem`. Jeder gesetzte Modus muss zum erwarteten Release passen. Eine reine Prüfung des Fingerprints belegt keine Herausgeberidentität.

**Für CI und Installation** sollten die erwarteten Verfahren, Identitäten, öffentlichen Schlüssel oder Sollwerte aus einer vertrauenswürdigen Konfiguration kommen. Bei einer konkreten Auswahl prüft das Skript die angeforderten Verfahren. Für die Gesamtprüfung im konfigurierten Build-Verzeichnis verwende `cmake --build build --config Release --target MyApplication_verify`. Das Ergebnis ist nur bei Exitcode 0 erfolgreich.

| Nachweis | Was du für eine aussagekräftige Prüfung brauchst |
| --- | --- |
| Eingebettetes SHA-256-Feld | Das Lesemodul und die Datei. Wer die Datei ersetzen kann, könnte auch den eingebetteten Wert neu berechnen. |
| Externer SHA-256-Wert | Einen separat abgesicherten Sollwert. Eine frei austauschbare `.sha256` neben der Datei genügt dafür nicht. |
| Ed25519 | Einen unabhängig bezogenen öffentlichen Schlüssel. Die Begleitdatei `.sig` enthält eine rohe 64-Byte-Signatur über alle finalen Programmbytes. |
| Native Signatur | Das passende Prüfwerkzeug und die erwartete Identität bzw. das zugelassene Zertifikat. Die lokale Ausführungsrichtlinie entscheidet zusätzlich über den Start. |

Der Build ändert keine Kernel-, Gatekeeper- oder Windows-Richtlinien und installiert keine vertrauenswürdigen Schlüssel. Für die automatische Durchsetzung gelten die Einstellungen des Zielsystems.

## CI-Build ohne Build-Daten

`BUILDSEAL_ENABLE_BUILD_INFO` steuert die ausgewählten Metadaten und eigene `CUSTOM`-Felder. `BUILDSEAL_ENABLE_BUILD_COUNTER` steuert die Build-Nummer einschließlich `EVERY_BUILD`. Beide sind standardmäßig eingeschaltet. Die Signatur- und Fingerprint-Konfiguration gilt unabhängig davon.

Im folgenden Bash-Beispiel enthalten `BUILDSEAL_SIGNING_KEY` und `BUILDSEAL_PUBLIC_KEY` die Dateipfade des privaten und des vertrauenswürdigen öffentlichen Ed25519-Schlüssels im PEM-Format. Verwende für die nativen Signaturen zusätzlich die plattformspezifischen Optionen aus den folgenden Abschnitten.

```bash
cmake -S . -B build-ci -DCMAKE_BUILD_TYPE=Release \
    -DBUILDSEAL_ENABLE_BUILD_INFO=OFF -DBUILDSEAL_ENABLE_BUILD_COUNTER=OFF \
    -DBUILDSEAL_FINGERPRINT_MODE=BOTH -DBUILDSEAL_SIGNATURE_MODE=BOTH \
    -DBUILDSEAL_SIGNING_KEY="${BUILDSEAL_SIGNING_KEY:?}" -DBUILDSEAL_PUBLIC_KEY="${BUILDSEAL_PUBLIC_KEY:?}" &&
cmake --build build-ci --config Release &&
cmake --build build-ci --config Release --target MyApplication_verify
```

Bei erfolgreicher Prüfung zeigt das Ergebnis ein leeres `metadata`-Objekt, `MATCH` für den Fingerprint, `VALID` für Ed25519 und `PASSED` für das Gesamtergebnis. Das eingebettete JSON enthält weiterhin auf allen drei Plattformen `buildSeal`. Dazu gehören Verfahren, Modus, gegebenenfalls Schlüsselkennung und die eingebetteten Prüfwerte. Das gilt auch für die Prüfung der nativen Signatur, sofern sie konfiguriert wurde.

`MyApplication_show_build_seal` zeigt dann nur den Integritätsblock. Einzelabfragen wie `-DBUILDSEAL_FIELD=version` schlagen bei einem fehlenden Feld fehl. Wenn du auch alle Integritätsverfahren abschaltest, erzeugt das Modul keine eigenen Metadaten und keine Anzeige- oder Prüfziele.

## macOS

### Lokal mit Ad-hoc-Signatur testen

Mit den Xcode Command Line Tools, CMake und Python ab 3.9 kannst du ohne Entwicklerzertifikat ein lokales App-Bundle prüfen. Der folgende Test überträgt nichts an Apple. Die Identität `-` dient nur zum Testen der technischen Integrität.

```sh
cmake -S . -B build-mac -DCMAKE_BUILD_TYPE=Release \
    -DBUILDSEAL_BUILD_APP_BUNDLE=ON -DBUILDSEAL_FINGERPRINT_MODE=BOTH \
    -DBUILDSEAL_NATIVE_SIGNATURE=ON -DBUILDSEAL_MACOS_IDENTITY=- -DBUILDSEAL_MACOS_HARDENED_RUNTIME=ON
cmake --build build-mac --config Release
cmake --build build-mac --config Release --target MyApplication_verify
```

Bei Ninja oder Unix Makefiles liegen die folgenden Dateien direkt in `build-mac`. Bei einem Generator mit mehreren Konfigurationen, etwa Xcode, füge `Release/` in den Pfad ein.

```sh
app=build-mac/MyApplication.app
bin="$app/Contents/MacOS/MyApplication"
plutil -p "$app/Contents/Info.plist"
codesign --display --verbose=4 "$app"
codesign --verify --strict --all-architectures --verbose=2 "$app"
shasum -a 256 "$bin"
(cd build-mac && shasum -a 256 -c MyApplication.app.sha256)
cmake -DBUILDSEAL_BINARY="$bin" -DBUILDSEAL_NATIVE_SIGNATURE=CODESIGN -DBUILDSEAL_IDENTITY=- \
    -DBUILDSEAL_MACOSX_BUNDLE=ON -DBUILDSEAL_HARDENED_RUNTIME=ON -DBUILDSEAL_FINGERPRINT_MODE=BOTH \
    -P cmake/VerifyBuildSeal.cmake
```

`codesign --display` zeigt Eigenschaften an. `codesign --verify` prüft die Signatur. Bei `-DBUILDSEAL_MACOSX_BUNDLE=ON` prüft der Helfer das ganze Bundle. `MyApplication.app.sha256` und `MyApplication.app.sig` liegen neben dem Bundle. Beide beziehen sich ausschließlich auf das ausführbare Mach-O. Die App-Signatur schützt zusätzlich die versiegelten Bundle-Ressourcen. Bei einer Befehlszeilenanwendung entfallen `BUILDSEAL_BUILD_APP_BUNDLE` und `BUILDSEAL_MACOSX_BUNDLE`. Prüfe dann direkt die Datei `build-mac/MyApplication`.

### Developer ID und optionale Notarisierung

Für einen Release wählst du eine verfügbare Identität mit `security find-identity -v -p codesigning` aus. Setze `BUILDSEAL_MACOS_IDENTITY` auf den vollständigen Zertifikatsnamen oder dessen 40-stellige hexadezimale Kennung. Der Schlüssel muss im Schlüsselbund des Build-Benutzers verfügbar sein. Für eine Prüfung außerhalb des Build-Verzeichnisses setze `-DBUILDSEAL_IDENTITY="$BUILDSEAL_MACOS_IDENTITY"`. Bei einem Namen prüft das Modul den Apple-Vertrauensanker und den Zertifikatsnamen, bei einer Kennung das konkrete Blattzertifikat.

```sh
cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release \
    -DBUILDSEAL_BUILD_APP_BUNDLE=ON -DBUILDSEAL_NATIVE_SIGNATURE=ON \
    -DBUILDSEAL_MACOS_IDENTITY="$BUILDSEAL_MACOS_IDENTITY" -DBUILDSEAL_MACOS_HARDENED_RUNTIME=ON \
    -DBUILDSEAL_FINGERPRINT_MODE=BOTH
cmake --build build-release --config Release
cmake --build build-release --config Release --target MyApplication_verify_native
```

`BUILDSEAL_MACOS_ENTITLEMENTS` kann auf eine eigene Plist verweisen. Eingebettete Frameworks und Hilfsprogramme müssen vor dem äußeren Bundle passend signiert sein. Das Modul signiert das angegebene Target und schaltet eine konkurrierende automatische Xcode-Signatur bei aktivierten Integritätsfunktionen für dieses Target ab.

**Die Notarisierung ist ausgeschaltet.** Erst mit `-DBUILDSEAL_MACOS_NOTARIZE=ON -DBUILDSEAL_MACOS_KEYCHAIN_PROFILE=mein-notary-profil` beim Konfigurieren des Release-Builds übermittelt der Build ein ZIP per `xcrun notarytool submit` an Apple. Lege das Profil zuvor mit `xcrun notarytool store-credentials mein-notary-profil` im Schlüsselbund an. Alternativ kann der Profilname aus `BUILDSEAL_NOTARY_PROFILE` kommen. Die Notarisierung setzt Developer ID und Hardened Runtime voraus. Der Build wartet auf `Accepted`. Bei einem App-Bundle heftet er anschließend das Ticket mit `stapler` an und validiert es. Für ein einzelnes Mach-O entfällt das Anheften. Der Signiervorgang mit Entwicklerzertifikat fordert auch ohne Notarisierung einen Zeitstempel an.

Für ein solches veröffentlichtes Bundle kannst du den Ticketstatus und die lokale Bewertung getrennt abfragen.

```sh
xcrun stapler validate build-release/MyApplication.app
spctl --assess --type execute --verbose=4 build-release/MyApplication.app
```

## Windows

### SignTool und Zertifikatsspeicher

Verwende eine Developer PowerShell mit dem Windows SDK oder gib `-DBUILDSEAL_SIGNTOOL=C:/Pfad/signtool.exe` an. Das Code-Signing-Zertifikat samt privatem Schlüssel muss im persönlichen Zertifikatsspeicher des Build-Benutzers verfügbar sein. In diesem Beispiel enthält `$env:BUILDSEAL_WINDOWS_CERTIFICATE_THUMBPRINT` seinen 40-stelligen Hex-Fingerabdruck ohne Leerzeichen. Dieser SHA-1-Wert dient der Zertifikatsauswahl. Der Dateidigest wird mit SHA-256 berechnet.

```powershell
$thumb = $env:BUILDSEAL_WINDOWS_CERTIFICATE_THUMBPRINT
cmake -S . -B build-win -DCMAKE_BUILD_TYPE=Release -DBUILDSEAL_NATIVE_SIGNATURE=ON `
    "-DBUILDSEAL_WINDOWS_CERTIFICATE_THUMBPRINT=$thumb" -DBUILDSEAL_FINGERPRINT_MODE=BOTH
cmake --build build-win --config Release
cmake --build build-win --config Release --target MyApplication_verify
```

Für einen RFC-3161-Zeitstempel ergänze `"-DBUILDSEAL_WINDOWS_TIMESTAMP_URL=$env:BUILDSEAL_WINDOWS_TIMESTAMP_URL"` mit der URL des gewählten Dienstes beim Konfigurieren. Ohne URL kontaktiert das Modul keinen Zeitstempeldienst. Ein Fehler beim angeforderten Zeitstempeln oder bei der anschließenden Signaturprüfung lässt den Build fehlschlagen.

### Eine EXE ohne Programmstart prüfen

Die Pfade gelten für Visual Studio mit der Konfiguration Release. Bei Ninja mit einer Konfiguration liegt die Datei direkt unter `build-win`.

```powershell
$exe = 'build-win\Release\MyApplication.exe'
(Get-Item -LiteralPath $exe).VersionInfo | Select-Object FileVersion, ProductVersion
Get-FileHash -LiteralPath $exe -Algorithm SHA256
$sig = Get-AuthenticodeSignature -LiteralPath $exe
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Thumbprint -ne $thumb) {
    throw 'Unerwartete oder ungültige Signatur'
}
signtool verify /pa /v $exe
if ($LASTEXITCODE -ne 0) { throw 'SignTool-Prüfung fehlgeschlagen' }
cmake "-DBUILDSEAL_BINARY=$exe" -DBUILDSEAL_NATIVE_SIGNATURE=AUTHENTICODE `
    "-DBUILDSEAL_CERTIFICATE_THUMBPRINT=$thumb" -DBUILDSEAL_FINGERPRINT_MODE=BOTH `
    -P cmake/VerifyBuildSeal.cmake
if ($LASTEXITCODE -ne 0) { throw 'Integritätsprüfung fehlgeschlagen' }
```

`Get-FileHash` zeigt den vollständigen Dateihash. Vergleiche ihn mit einem vertrauenswürdigen Sollwert. Das Ziel `MyApplication_verify_native` prüft unter Windows mit SignTool und vergleicht über PowerShell das Signaturzertifikat mit dem konfigurierten Fingerabdruck. Eine gültige Authenticode-Signatur allein garantiert keine systemweite Startsperre für unsignierte Programme.

### Authenticode beim Cross-Build

Für einen Windows-Build mit `osslsigncode` übergib zusätzlich `BUILDSEAL_WINDOWS_CERTIFICATE` mit dem PEM-Zertifikat einschließlich benötigter Zwischenzertifikate, `BUILDSEAL_WINDOWS_PRIVATE_KEY` mit dem privaten PEM-Schlüssel und `BUILDSEAL_WINDOWS_CA_FILE` mit den vertrauenswürdigen CA-Zertifikaten. Setze bei einem verschlüsselten Schlüssel die Umgebungsvariable `BUILDSEAL_WIN_PASSWORD_FILE` auf den Pfad zur geschützten Passwortdatei. Die drei CMake-Argumente heißen im Abschnitt `WINDOWS` der Modul-API `CERTIFICATE`, `PRIVATE_KEY` und `CA_FILE`. Diese Variante verwendet eine explizite Vertrauenskette und prüft ebenfalls das Blattzertifikat.

```sh
cmake -DBUILDSEAL_BINARY=build-win/MyApplication.exe -DBUILDSEAL_NATIVE_SIGNATURE=AUTHENTICODE \
    -DBUILDSEAL_CERTIFICATE_THUMBPRINT="$BUILDSEAL_WINDOWS_CERTIFICATE_THUMBPRINT" \
    -DBUILDSEAL_CA_FILE="$BUILDSEAL_WINDOWS_CA_FILE" -P cmake/VerifyBuildSeal.cmake
```

Diese Prüfung verwendet die angegebene CA-Datei. Prüfe für die Auslieferung zusätzlich auf einem Windows-System mit der dort gültigen Vertrauensrichtlinie.

## Mit Linux-Bordmitteln und OpenSSL prüfen

Die folgenden Befehle laufen in Bash ohne CMake und Python. Du brauchst weder den Quellcode noch den privaten Schlüssel. Wechsle in das Verzeichnis, in dem `MyApplication` und gegebenenfalls die beiden Begleitdateien liegen. Für das Beispielprojekt ist das `build-signed/`.

| Was willst du prüfen? | Benötigte Werkzeuge und Eingaben |
| --- | --- |
| Version, Build-Nummer und konfigurierte Verfahren anzeigen | `readelf` aus GNU Binutils |
| Vollständige Datei mit einem freigegebenen Stand vergleichen | `sha256sum` aus GNU Coreutils und ein vertrauenswürdiger SHA-256-Sollwert |
| Externe Ed25519-Signatur prüfen | OpenSSL ab 3.0, `MyApplication.sig` und ein vertrauenswürdiger öffentlicher Ed25519-Schlüssel im PEM-Format |
| Eingebettete Werte prüfen | [Bash-Skript aus dem Anhang](#bash-skript-für-eingebettete-nachweise), GNU Coreutils, `awk` und GNU `readelf`. Für die Signatur brauchst du zusätzlich OpenSSL ab 3.0 und den öffentlichen Schlüssel |

**Welche Prüfungen sind erforderlich?** Das legst du anhand der Release-Vorgaben fest. `EMBEDDED` verlangt den Wert im ELF, `DETACHED` die Begleitdatei und `BOTH` beides. Das gilt für Fingerprint und Signatur jeweils getrennt. Eine fehlende erwartete Datei oder ein fehlendes Feld ist ein Fehler. Für die Automatisierung zählt der Exitcode des gesamten Prüfschritts. Nur `0` bedeutet Erfolg.

### Version und Build anzeigen

```bash
readelf -nW ./MyApplication
```

Suche unter `.note.package` nach `Packaging Metadata`. Dort stehen die ausgewählten Felder wie `version` und `build` sowie bei aktivierter Integritätsfunktion `buildSeal`. Darin findest du `algorithm`, `mode`, gegebenenfalls `hex` und bei Signaturen `keyId`. Das Auslesen allein bestätigt weder Integrität noch Herkunft. Auch die GNU `Build ID` ist kein Ersatz für die Prüfung.

### SHA-256 ohne öffentlichen Schlüssel prüfen

Mit dem ersten Befehl kannst du den SHA-256-Wert der **vollständigen Datei** anzeigen. Der zweite vergleicht ihn mit der vom Build erzeugten `.sha256`-Datei für `DETACHED` oder `BOTH`.

```bash
openssl dgst -sha256 ./MyApplication
sha256sum --check --strict MyApplication.sha256
```

Bei Erfolg meldet `sha256sum` für `MyApplication` ein `OK`. Die Prüfsummendatei enthält auch den Dateinamen. Dieser wird relativ zum aktuellen Arbeitsverzeichnis aufgelöst. Verwende nur eine vertrauenswürdige Referenz. Wer Binary und Begleitdatei gemeinsam austauschen kann, kann auch einen passenden Hash liefern.

Liegt der freigegebene Wert separat vor, etwa aus einem geschützten Release-Verzeichnis, setze `RELEASE_SHA256` auf die 64 Hex-Zeichen. Damit kannst du auch ein Binary ohne Begleitdateien prüfen.

```bash
[[ ${RELEASE_SHA256-} =~ ^[0-9a-fA-F]{64}$ ]] &&
    printf '%s  ./MyApplication\n' "$RELEASE_SHA256" | sha256sum --check --strict -
```

**Der eingebettete Fingerprint hat eine andere Berechnungsgrundlage.** Beim Hashen wird sein eigenes Textfeld mit 64 Zeichen `0` gefüllt. Die Ausgabe von `openssl dgst` weicht daher selbst bei einer intakten Datei von `fingerprint.hex` ab. Verwende dafür die eingebettete Prüfung weiter unten.

### Externe Ed25519-Signatur prüfen

Setze `pub` auf den Pfad zu einem unabhängig bezogenen, vertrauenswürdigen öffentlichen Ed25519-Schlüssel. Beim Test mit dem temporären Schlüsselpaar lautet die erste Zeile `pub="$keys/public.pem"`. Die Kennung `keyId` hilft bei der Auswahl des Schlüssels.

```bash
pub=/etc/myapplication/release-public.pem
openssl pkeyutl -verify -rawin -pubin -inkey "$pub" \
    -in ./MyApplication -sigfile ./MyApplication.sig
```

OpenSSL meldet bei Erfolg `Signature Verified Successfully`. Die externe `.sig` enthält bereits die 64 binären Signaturbytes. Mit `-rawin` erhält Ed25519 die vollständige Datei als Nachricht. Verwende weder einen vorab berechneten Hash noch `-digest`. Eine gültige Signatur kann auch zu einem älteren Release gehören.

### Eingebettete Nachweise prüfen

Speichere den [Bash-Code aus dem Anhang](#bash-skript-für-eingebettete-nachweise) als `check-embedded.sh` oder verwende die [Skriptkopie im Projekt](check-embedded.sh). Die folgenden Aufrufe sind Alternativen. Verwende jeweils den Pfad zu deiner vertrauenswürdigen Skriptkopie. Im Beispielverzeichnis `build-signed/` lautet er `../check-embedded.sh`.

```bash
# Nur den eingebetteten Fingerprint prüfen, ganz ohne Schlüssel
bash check-embedded.sh fingerprint ./MyApplication

# Eingebettete Signatur verlangen und einen vorhandenen eingebetteten Fingerprint mitprüfen
bash check-embedded.sh signature ./MyApplication "$pub"

# Sowohl einen eingebetteten Fingerprint als auch eine eingebettete Signatur verlangen
bash check-embedded.sh all ./MyApplication "$pub"
```

`all` prüft ausschließlich die beiden eingebetteten Werte. Eine [IMA-Signatur](#linux-ima) wird separat geprüft. Für eine Projektkonfiguration mit `FINGERPRINT MODE BOTH` und `SIGNATURE MODE EMBEDDED` ohne IMA ergibt sich die vollständige Prüfung in zwei Schritten.

```bash
sha256sum --check --strict MyApplication.sha256 &&
    bash check-embedded.sh all ./MyApplication "$pub"
```

Ist auch `SIGNATURE MODE BOTH` eingestellt, muss zusätzlich der OpenSSL-Befehl für `MyApplication.sig` erfolgreich sein. Ein eingebetteter Fingerprint allein erkennt versehentliche Änderungen. Bei gezielter Manipulation kann ein Angreifer diesen Wert neu berechnen.

### Die Datei eines laufenden Prozesses prüfen

Ersetze `12345` durch die PID. Öffne `/proc/<PID>/exe` direkt. Nach einem Update kann der ursprüngliche Dateiname bereits auf eine andere Version zeigen. Mit ausreichenden Leserechten lässt sich die vom Prozess verwendete Datei sogar dann noch prüfen, wenn `readlink` den Zusatz `(deleted)` anzeigt.

```bash
pid=12345
readelf -nW "/proc/$pid/exe"
bash check-embedded.sh fingerprint "/proc/$pid/exe"
```

Für **Fingerprint und Ed25519 im Modus `BOTH`** prüft der folgende Block alle vier Nachweise an derselben Kopie. Setze `release` auf das vertrauenswürdige Verzeichnis mit den Begleitdateien des erwarteten Builds und `pub` wie oben. Der Block übernimmt nur den Sollwert aus der Prüfsummendatei. So prüft er die Kopie aus `/proc`, selbst wenn das Release-Verzeichnis ein gleichnamiges Programm enthält.

```bash
pid=12345
release=/srv/releases/1.2.3
(
    set -euo pipefail
    umask 077
    tmp=$(mktemp -d)
    trap 'rm -rf -- "$tmp"' EXIT
    cat "/proc/$pid/exe" > "$tmp/elf"

    read -r expected _ < "$release/MyApplication.sha256"
    [[ $expected =~ ^[0-9a-fA-F]{64}$ ]] || { echo 'Ungültiger SHA-256-Sollwert' >&2; exit 1; }
    printf '%s  %s\n' "$expected" "$tmp/elf" | sha256sum --check --strict -
    openssl pkeyutl -verify -rawin -pubin -inkey "$pub" \
        -in "$tmp/elf" -sigfile "$release/MyApplication.sig"
    bash check-embedded.sh all "$tmp/elf" "$pub"
)
```

Geprüft wird die ausführbare Datei. Der aktuelle Arbeitsspeicher des Prozesses und nachgeladene Bibliotheken sind davon ausgenommen.

## Linux IMA

Linux kann beim Programmstart die **vollständige ELF-Datei** gegen eine Signatur im erweiterten Dateiattribut `security.ima` prüfen. Dafür braucht das Zielsystem einen Kernel mit IMA-Appraisal, einen für IMA zugelassenen öffentlichen Schlüssel und eine passende, durchgesetzte Richtlinie. Das CMake-Modul erzeugt die Nachweise. Es ändert weder die Boot-Konfiguration noch Schlüsselringe oder Richtlinien.

### Konfiguration pro Target

```cmake
target_build_seal(MyApplication
    INCLUDE VERSION BUILD_NUMBER BUILD_DATE
    FINGERPRINT MODE BOTH
    SIGNATURE MODE EMBEDDED
        PRIVATE_KEY "$ENV{BUILDSEAL_SIGNING_KEY}"
        KEY_ID "release-2026"
    IMA MODE DETACHED
        ALGORITHM RSA_SHA256
        PRIVATE_KEY "$ENV{BUILDSEAL_IMA_PRIVATE_KEY}"
        CERTIFICATE "$ENV{BUILDSEAL_IMA_CERTIFICATE}"
)
```

Jeder der drei Blöcke ist optional. Du kannst auch nur `IMA PRIVATE_KEY "…" CERTIFICATE "…"` angeben. Ohne `IMA` bleibt die Funktion ausgeschaltet. Die Option `BUILDSEAL_IMA_MODE` des Beispielprojekts steht standardmäßig auf `OFF`.

| `IMA MODE` | Ergebnis beim Build | Verhalten von `MyApplication_verify_ima` |
| --- | --- | --- |
| `DETACHED` | `MyApplication.ima` neben dem Binary. Standard bei angegebenem IMA-Block, geeignet für CI ohne besondere Rechte | Prüft die Begleitdatei |
| `XATTR` | `security.ima` direkt an der fertig gebauten Datei | Liest und prüft das Dateiattribut |
| `BOTH` | Begleitdatei und Attribut mit denselben Signaturbytes | Verlangt beide Nachweise |

`XATTR` und `BOTH` erfordern ein geeignetes Dateisystem und die Berechtigung zum Setzen von `security.ima`. Fehlt eine Voraussetzung, bricht der Build ab. Ein `user.ima`-Attribut wird vom Modul weder geschrieben noch als Ersatz akzeptiert. Der Kernel sucht bei dieser Art der Prüfung ausschließlich im Attribut `security.ima`. **Die Datei `MyApplication.ima` allein bewirkt keine Startsperre.**

### Schlüssel und Signaturformat

- Verwende für IMA einen eigenen privaten RSA-Schlüssel im PEM-Format mit mindestens 2048 Bit sowie ein dazugehöriges X.509-Zertifikat in DER oder PEM mit `Subject Key Identifier` (SKID). Falls `Key Usage` gesetzt ist, muss `digitalSignature` erlaubt sein. Bei verschlüsseltem PKCS#8 verweist `BUILDSEAL_IMA_PASSWORD_FILE` auf die geschützte Passphrase-Datei.
- Der Build prüft die Zuordnung des Schlüssels zum Zertifikat. Beim Prüfen zählt der öffentliche Schlüssel im vorgegebenen Zertifikat. Das Modul prüft keine Zertifikatskette, Sperrlisten oder Gültigkeitszeiträume. Beschaffe das Zertifikat unabhängig vom zu prüfenden Binary. Die Vertrauensentscheidung des Kernels hängt vom Zielsystem ab.
- IMA verwendet hier **Linux IMA v2 mit RSA PKCS#1 v1.5 und SHA-256**. Signiert werden alle endgültigen Dateibytes einschließlich der bereits eingesetzten Ed25519-Signatur und des Fingerprints. Das Setzen des Attributs verändert diese Bytes nicht. Der Wert in `MyApplication.ima` ist bereits das komplette binäre Attribut. Die Ed25519-Datei `MyApplication.sig` bleibt davon getrennt.
- In der ELF-Note steht unter `buildSeal.ima`, welches Verfahren und welcher Ausgabemodus beim Build gewählt wurden. Der erste Teil der Begleitdatei enthält den neun Byte langen Linux-Header. Er beginnt mit `03 02 04` für Signatur, Version und SHA-256. Darauf folgen die letzten vier Bytes des SKID, zwei Bytes Signaturlänge in Big Endian und die RSA-Signatur. Die vier Byte lange Kennung dient der Schlüsselauswahl.

### Beispiel ohne Root-Rechte

Die folgenden Befehle laufen im Projektverzeichnis. Für den Build und die Prüfung über CMake genügen zusätzlich zur Toolchain Python ab 3.9 und `cryptography`. OpenSSL 3 erzeugt hier einen kurzlebigen, unverschlüsselten Testschlüssel. Verwende dieses Schlüsselpaar ausschließlich für den Test.

```bash
umask 077
ima_keys=$(mktemp -d)
openssl req -newkey rsa:3072 -x509 -sha256 -noenc -days 1 \
    -subj '/CN=IMA Test/' \
    -addext 'basicConstraints=critical,CA:FALSE' \
    -addext 'keyUsage=critical,digitalSignature' \
    -addext 'subjectKeyIdentifier=hash' \
    -keyout "$ima_keys/ima.pem" -outform DER -out "$ima_keys/ima.der"

cmake -S . -B build-ima -DCMAKE_BUILD_TYPE=Release \
    -DBUILDSEAL_IMA_MODE=DETACHED \
    -DBUILDSEAL_IMA_PRIVATE_KEY="$ima_keys/ima.pem" \
    -DBUILDSEAL_IMA_CERTIFICATE="$ima_keys/ima.der"
cmake --build build-ima
cmake --build build-ima --target MyApplication_verify_ima
cmake --build build-ima --target MyApplication_verify
```

`MyApplication_verify_ima` prüft nur IMA. `MyApplication_verify` verlangt zusätzlich alle anderen konfigurierten Nachweise. `MyApplication_show_integrity` zeigt den Modus, die Schlüsselkennung und das Ergebnis pro Speicherort. Prüfen und Anzeigen signieren das Binary nie erneut. Lösche die temporären Testschlüssel nach Abschluss aller Beispiele.

### Auslieferung und Installation

1. Schließe Änderungen wie `strip`, RPATH-Anpassungen oder Patches vor der Signierung ab. Auch `cmake --install` kann die Dateibytes verändern. Kontrolliere den tatsächlich installierten Stand.
2. Liefere für `DETACHED` das Binary und seine `.ima`-Datei aus. Halte das vertrauenswürdige Zertifikat auf dem Zielsystem getrennt bereit. Der private Schlüssel bleibt auf dem Build-Rechner. Beim Kopieren oder Entpacken kann ein zuvor gesetztes Attribut verloren gehen.
3. Übertrage die Signatur auf die fertig installierte Datei in einem geschützten Verzeichnis. Aktiviere die neue Version erst nach erfolgreicher Prüfung. Führe dafür das folgende Skript aus einem vertrauenswürdigen Projektverzeichnis mit den notwendigen Rechten aus.

```bash
app=/opt/myapp/MyApplication
cert=/etc/myapp/ima.der

cmake -DBUILDSEAL_BINARY="$app" -DBUILDSEAL_IMA_CERTIFICATE="$cert" \
    -DBUILDSEAL_IMA_FILE="$app.ima" -P cmake/ApplyImaSignature.cmake &&
cmake -DBUILDSEAL_BINARY="$app" -DBUILDSEAL_IMA_CERTIFICATE="$cert" \
    -DBUILDSEAL_IMA_MODE=XATTR -P cmake/VerifyBuildSeal.cmake
```

`ApplyImaSignature.cmake` prüft die Begleitdatei **vor dem Schreiben**, setzt das Attribut am selben geöffneten Binary und liest es zur Kontrolle zurück. Das Ziel muss eine reguläre Datei sein. Ein symbolischer Link als Ziel wird abgewiesen. Ohne `BUILDSEAL_IMA_FILE` gilt `<BUILDSEAL_BINARY>.ima`. Die Prüfung von `security.ima` erfolgt mit `BUILDSEAL_IMA_MODE=XATTR`, selbst wenn beim Build `DETACHED` gewählt wurde. Ohne expliziten Modus richtet sich die Prüfung nach dem Build. Für einen laufenden Prozess kannst du `-DBUILDSEAL_BINARY=/proc/12345/exe` und `-DBUILDSEAL_IMA_MODE=XATTR` verwenden. Die unabhängige Prüfung akzeptiert das Zertifikat auch über `BUILDSEAL_IMA_CERTIFICATE`.

In der JSON-Ausgabe steht `mode` für den Modus beim Build und `checkedMode` für den tatsächlich geprüften Speicherort. Nach einer Installation mit `DETACHED` und anschließender Attributprüfung sind hier also unterschiedliche Werte zu erwarten.

### Ohne CMake und Python prüfen

Für die separate `.ima`-Datei genügen Bash, GNU Coreutils und OpenSSL 3. Das Beispiel verwendet ein RSA-Zertifikat im DER-Format. Die ersten neun Bytes gehören zum Linux-Header. Nur die nachfolgenden Bytes sind die RSA-Signatur.

```bash
app=build-ima/MyApplication
cert="$ima_keys/ima.der"
(
    set -euo pipefail
    umask 077
    tmp=$(mktemp -d)
    trap 'rm -rf -- "$tmp"' EXIT
    openssl x509 -inform DER -in "$cert" -pubkey -noout > "$tmp/public.pem"
    skid=$(openssl x509 -inform DER -in "$cert" -noout -ext subjectKeyIdentifier |
        tail -n 1 | tr -d '[:space:]:')
    [[ $skid =~ ^[[:xdigit:]]{8,}$ ]] || exit 1
    header=$(od -An -tx1 -N9 "$app.ima" | tr -d '[:space:]')
    tail -c +10 "$app.ima" > "$tmp/rsa.sig"
    id=${skid: -8}
    modulus=$(openssl rsa -pubin -in "$tmp/public.pem" -noout -modulus)
    modulus=${modulus#*=}
    bytes=$(( (${#modulus} + 1) / 2 ))
    [[ $bytes -ge 256 && $(stat -c %s "$tmp/rsa.sig") == "$bytes" ]] || exit 1
    expected=$(printf '030204%s%04x' "${id,,}" "$bytes")
    [[ $header == "$expected" ]] || { echo 'Ungültiger IMA-Header' >&2; exit 1; }
    openssl dgst -sha256 -verify "$tmp/public.pem" -signature "$tmp/rsa.sig" "$app"
)
```

Bei Erfolg meldet OpenSSL `Verified OK`. Für das bereits gesetzte Attribut ist `evmctl` aus `ima-evm-utils` der kürzeste Weg. Das folgende Beispiel verwendet einen DER-Zertifikatspfad ohne Leerzeichen, da `evmctl` 1.5 Leerzeichen als Trenner in seiner Schlüsselliste behandelt.

```bash
evmctl ima_verify --key /etc/myapp/ima.der /opt/myapp/MyApplication
```

Falls auf dem Zielrechner nur `evmctl` verfügbar ist, kannst du damit auch die zuvor erfolgreich geprüfte Begleitdatei in das Attribut übertragen. Arbeite in einem geschützten Installationsverzeichnis und stelle sicher, dass Binary und Signatur zwischen Prüfung und Übernahme unverändert bleiben.

```bash
app=/opt/myapp/MyApplication
test -s "$app.ima" &&
    evmctl ima_setxattr --sigfile "$app.ima" "$app" &&
    evmctl ima_verify --key /etc/myapp/ima.der "$app"
```

`ima_setxattr` überträgt die Signatur ohne eigene kryptografische Prüfung. Der letzte Befehl prüft das gesetzte Attribut. Ob der Kernel es beim Start verlangt, ist eine eigene Frage.

### Start durch den Kernel absichern

Eine IMA-Appraisal-Regel für die Ausführung lautet beispielsweise `appraise func=BPRM_CHECK appraise_type=imasig`. Bei erzwungener Prüfung verweigert der Kernel den Start einer von der Regel erfassten Datei, wenn die Signatur fehlt, ungültig ist oder der passende Schlüssel nicht zugelassen ist. Die Regel erfasst ohne weitere Einschränkung auch andere Programme. Bei einer unvorbereiteten systemweiten Aktivierung können wichtige Dienste oder der Systemstart ausfallen. Plane Zertifikatsverteilung, Schlüsselring, Ausnahmen und Richtlinie passend zur Distribution und teste sie zuerst in einer isolierten Umgebung. Eine Prüfung beim Programmstart deckt nachgeladene Bibliotheken nicht automatisch ab.

Im Integrationstest mit Debian Linux 6.12.117 (x86-64) in einer isolierten VM wurde die Signatur des Beispielprogramms über den Installationshelfer in `security.ima` abgelegt. Mit dem Testschlüssel im IMA-Schlüsselring und aktiver Ausführungsregel startete das Original. Der Kernel verweigerte sowohl einer Kopie ohne Attribut als auch einer Kopie mit einem zusätzlich angehängten Byte und der ursprünglichen Signatur den Start (`EACCES`).

## Konfiguration im eigenen Projekt

Den gesamten Ordner `cmake/` übernehmen. Der folgende Aufruf setzt ein bestehendes C++-Target `MyApplication` und eine Projektversion voraus.

```cmake
include(cmake/BuildSeal.cmake)

target_build_seal(MyApplication
    INCLUDE
        VERSION BUILD_NUMBER BUILD_DATE
        GIT_COMMIT GIT_DIRTY COMPILER ARCHITECTURE
    CUSTOM
        product "MyProduct"
        edition "Community"
    FINGERPRINT
        ALGORITHM SHA256
        MODE BOTH
    SIGNATURE
        ALGORITHM ED25519
        MODE EMBEDDED
        PRIVATE_KEY "$ENV{BUILDSEAL_SIGNING_KEY}"
        KEY_ID "release-key-2026"
)
```

Die Blöcke `FINGERPRINT` und `SIGNATURE` sind optional und kombinierbar mit `EVERY_BUILD` sowie [Linux IMA](#linux-ima). Ohne einen der beiden Blöcke wird die entsprechende Funktion ausgelassen. Innerhalb eines Blocks ist `EMBEDDED` der Standard. Unterstützt werden `SHA256` und `ED25519`. Andere Algorithmen werden abgewiesen.

| Modus | FINGERPRINT | SIGNATURE |
| --- | --- | --- |
| `EMBEDDED` | 64 Hex-Zeichen im Binary | 128 Hex-Zeichen im Binary |
| `DETACHED` | `MyApplication.sha256` für die fertige Datei | `MyApplication.sig` als rohe 64-Byte-Signatur der fertigen Datei |
| `BOTH` | Beide Fingerprints | Beide Signaturen |

`PRIVATE_KEY` erwartet einen **Dateipfad** zu einem privaten Ed25519-Schlüssel im PEM-Format. Bei verschlüsseltem PKCS#8-PEM erwartet der Build die Umgebungsvariable `BUILDSEAL_SIGNING_PASSWORD_FILE` mit dem Pfad zur geschützten Passphrase-Datei. Abschließende Zeilenumbrüche werden entfernt. Lege weder Schlüsselmaterial noch Passphrasen in der CMake-Konfiguration oder im Repository ab.

Optional kannst du im Block `SIGNATURE` zusätzlich `PUBLIC_KEY "/pfad/release-public.pem"` setzen. Der Build prüft dann, ob die Schlüssel zusammenpassen, und die Prüfziele verwenden diesen Schlüssel. Alternativ kannst du beim Prüfen `BUILDSEAL_PUBLIC_KEY` als Umgebungsvariable setzen. `KEY_ID` ist eine frei wählbare Kennung zur Zuordnung. Sie verleiht einem Schlüssel kein Vertrauen. Das Modul bettet weder das private noch das öffentliche Schlüsselmaterial ein.

### Voraussetzungen für den Build und die CMake-Prüfziele

- CMake ab 3.20 und eine C++-Toolchain. Linux verwendet einen Linker mit `--package-metadata` wie GNU ld ab 2.39. Die zusätzlichen Voraussetzungen für macOS und Windows stehen in den jeweiligen Abschnitten.
- Für die Integritätsfunktionen beim Build und bei der Prüfung über CMake wird Python ab 3.9 benötigt. Für SHA-256 genügt die Standardbibliothek.
- Für Ed25519 und IMA benötigst du zusätzlich das Python-Paket `cryptography` mit Ed25519-Unterstützung. Ein Installationsbeispiel für Debian und Ubuntu ist `sudo apt install python3-cryptography`. Prüfe die tatsächlich gewählte Installation mit `python3 -I -c "from cryptography.hazmat.primitives.asymmetric import ed25519"`.
- Zum normalen Auslesen der ELF-Note genügt `readelf -n`. Die Anwendung selbst erhält keine neue Laufzeitabhängigkeit.

Das Modul führt den Helfer mit `python3 -I` aus. Bei mehreren Python-Installationen kannst du den Interpreter im Projekt mit `-DPython3_EXECUTABLE=/pfad/python3` festlegen. Das eigenständige CMake-Prüfskript akzeptiert `-DBUILDSEAL_PYTHON=/pfad/python3`.

## Beispiel mit einem temporären Schlüsselpaar

Dieser Test benötigt zusätzlich OpenSSL 3. Die folgenden Befehle erzeugen einen unverschlüsselten Wegwerfschlüssel in einem neuen privaten Verzeichnis. Verwende ihn ausschließlich für diesen Test. Für ein Release sollte nur eine vertrauenswürdige Build-Umgebung auf den privaten Schlüssel zugreifen können.

```sh
umask 077
keys=$(mktemp -d)
openssl genpkey -algorithm ED25519 -out "$keys/private.pem"
openssl pkey -in "$keys/private.pem" -pubout -out "$keys/public.pem"

cmake -S . -B build-signed -DCMAKE_BUILD_TYPE=Release \
    -DBUILDSEAL_FINGERPRINT_MODE=BOTH -DBUILDSEAL_SIGNATURE_MODE=BOTH \
    -DBUILDSEAL_SIGNING_KEY="$keys/private.pem" -DBUILDSEAL_PUBLIC_KEY="$keys/public.pem" \
    -DBUILDSEAL_KEY_ID=demo-2026
cmake --build build-signed
cmake --build build-signed --target MyApplication_show_integrity
cmake --build build-signed --target MyApplication_verify
```

Die Schalter `BUILDSEAL_FINGERPRINT_MODE`, `BUILDSEAL_SIGNATURE_MODE` und `BUILDSEAL_IMA_MODE` sind Einstellungen des Beispielprojekts. Dort stehen alle drei zunächst auf `OFF`. Sie werden beim Konfigurieren in die Blöcke des Funktionsaufrufs übersetzt. Für das Beispiel oben im eigenen Projekt genügt `-DBUILDSEAL_FINGERPRINT_MODE=BOTH -DBUILDSEAL_SIGNATURE_MODE=EMBEDDED` im mitgelieferten Demo-Projekt.

### Prüfziele

| Ziel | Bedeutung |
| --- | --- |
| `MyApplication_show_build_seal` | Eingebettetes JSON mit `buildSeal` anzeigen |
| `MyApplication_show_integrity` | Lesbare JSON-Diagnose mit berechneten Werten. Fehlender öffentlicher Schlüssel ergibt `NOT_VERIFIED`. Für CI eines der strikten Prüfziele verwenden. |
| `MyApplication_verify_fingerprint` | Alle konfigurierten Fingerprints prüfen, unabhängig vom öffentlichen Schlüssel |
| `MyApplication_verify_signature` | Alle konfigurierten Ed25519-Nachweise prüfen. Ohne vertrauenswürdigen öffentlichen Schlüssel schlägt das Ziel fehl. |
| `MyApplication_verify_ima` | IMA-Signatur mit dem angegebenen X.509-Zertifikat am gewählten Speicherort prüfen |
| `MyApplication_verify_native` | IMA, Apple-Codesignatur oder Authenticode einschließlich der konfigurierten Identität prüfen |
| `MyApplication_verify` | Alle konfigurierten Prüfungen verlangen. Bei `BOTH` müssen beide Bestandteile gültig sein. |

Für die Einzelprüfungen wird das jeweilige Target nur bei aktivierter Funktion erzeugt. Alle Prüfziele lesen den vorhandenen Stand. Sie bauen das Programm nicht neu, signieren es nicht nach und erhöhen den Zähler nicht. Fehlt eine Datei, ist ein Wert ungültig oder fehlt ein erforderlicher Schlüssel, liefern die strikten Ziele einen Fehlercode. Bei Ninja Multi-Config für den Build und die Ziele zusätzlich `--config Release` angeben.

Für den vollständigen Dateihash kannst du auch `cmake -E sha256sum build-signed/MyApplication` verwenden. Wenn du die Testschlüssel nicht mehr benötigst, lösche die beiden erzeugten PEM-Dateien. Für einen späteren Build mit neuen Schlüsseln musst du die Pfade neu konfigurieren.

## Einzelne Datei oder laufenden Prozess mit CMake prüfen

Dafür brauchst du weder den ursprünglichen Build-Ordner noch den privaten Schlüssel. Verwende eine vertrauenswürdige Kopie der Prüfroutine. Ohne weitere Auswahl überprüft das Skript alle im Format angegebenen Verfahren. Gib für eine verbindliche Release-Prüfung die erwarteten Verfahren ausdrücklich vor, damit die Eingabedatei die Prüfanforderung nicht abschwächen kann.

```sh
# Nur den eingebetteten Fingerprint prüfen
cmake -DBUILDSEAL_BINARY=build-signed/MyApplication -DBUILDSEAL_FINGERPRINT_MODE=EMBEDDED \
    -P cmake/VerifyBuildSeal.cmake

# PID 12345 durch die tatsächliche PID ersetzen
cmake -DBUILDSEAL_BINARY=/proc/12345/exe -DBUILDSEAL_SIGNATURE_MODE=EMBEDDED \
    -DBUILDSEAL_PUBLIC_KEY="$keys/public.pem" -P cmake/VerifyBuildSeal.cmake

# Die konkrete freigegebene Datei anhand eines unabhängigen Sollwerts prüfen
cmake -DBUILDSEAL_BINARY=build-signed/MyApplication -DBUILDSEAL_EXPECTED_SHA256="$RELEASE_SHA256" \
    -P cmake/VerifyBuildSeal.cmake

# Alle vier Nachweise des Demo-Builds für einen laufenden Prozess prüfen
cmake -DBUILDSEAL_BINARY=/proc/12345/exe \
    -DBUILDSEAL_FINGERPRINT_MODE=BOTH -DBUILDSEAL_SIGNATURE_MODE=BOTH \
    -DBUILDSEAL_FINGERPRINT_FILE=build-signed/MyApplication.sha256 \
    -DBUILDSEAL_SIGNATURE_FILE=build-signed/MyApplication.sig \
    -DBUILDSEAL_PUBLIC_KEY="$keys/public.pem" -P cmake/VerifyBuildSeal.cmake
```

`RELEASE_SHA256` muss aus einer unabhängigen vertrauenswürdigen Quelle kommen und alle 64 Hex-Zeichen enthalten. `BUILDSEAL_EXPECTED_SHA256` allein prüft den Hash der vollständigen Datei. Du kannst es mit den übrigen Optionen kombinieren. Mit `BUILDSEAL_PUBLIC_KEY` ist eine Ed25519-Signatur zwingend erforderlich, mit `BUILDSEAL_IMA_CERTIFICATE` eine IMA-Signatur. Das Prüfergebnis sollte im automatisierten Betrieb über den Exitcode ausgewertet werden. `NOT_REQUESTED` bedeutet, dass eine Teilprüfung bewusst ausgelassen wurde.

Über `/proc/<PID>/exe` wird die tatsächlich vom Prozess verwendete ausführbare Datei gelesen, soweit die Zugriffsrechte reichen. Nach einem Deployment müssen externe Nachweise zum **laufenden** Build passen. Speicherveränderungen, geladene Bibliotheken und die Berechtigung zum Programmstart werden durch die Prüfung nicht abgedeckt.

## Was wird gehasht und signiert?

`target_build_seal()` verwendet den JSON-Schlüssel `buildSeal`. Das Prüfsystem liest auch die bisherigen Schlüssel `elfIntegrity` auf Linux und `buildIntegrity` auf macOS und Windows. Bei diesen Altformaten bleibt das Ed25519-Präfix mit `BuildInfo` erhalten. Der letzte, fest formatierte Integritätsblock bestimmt die Variante. Nach einer fehlgeschlagenen Signaturprüfung wird keine andere Variante ausprobiert.

Die externe Ed25519-Signatur über die vollständigen Dateibytes bleibt unabhängig von diesen Präfixen. Für eine Umstellung empfiehlt es sich, zuerst die neuen Prüfer und danach neue Programme auszuliefern.

### ELF

Die ELF-Note `.note.package` folgt dem UAPI-Format. Das darin enthaltene Objekt `buildSeal` ist eine projektspezifische Erweiterung mit `format = 1`. Darin stehen Verfahren, Modus, gegebenenfalls Schlüsselkennung und die eingebetteten Werte. Das Modul reserviert feste Textfelder bereits beim Linken. Beim Füllen verändern sich weder Dateilänge noch ELF-Offsets.

1. Die eingebettete Ed25519-Signatur verwendet das ASCII-Präfix `ELF-BuildSeal-Ed25519-v1` mit einem abschließenden Nullbyte, gefolgt von der vollständigen Datei. Die eingebetteten Hex-Felder für Fingerprint und Signatur sind dafür mit dem ASCII-Zeichen `0` gefüllt. Das Präfix trennt dieses Format von der externen Signatur.
2. Der eingebettete Fingerprint ist SHA-256 über die Datei einschließlich der bereits eingesetzten Signatur. Nur das eigene Hex-Feld wird durch 64 Zeichen `0` (jeweils `0x30`) ersetzt. Ein beschädigtes Signaturfeld fällt so auch ohne öffentlichen Schlüssel auf. Die Signaturprüfung verlangt zusätzlich einen korrekten eingebetteten Fingerprint, falls vorhanden.
3. Die externe Prüfsumme und die externe Ed25519-Signatur beziehen sich direkt auf alle finalen Dateibytes. Deshalb kann sich der eingebettete SHA-256-Wert vom externen unterscheiden. In der Ausgabe von `MyApplication_show_integrity` entspricht `fileSha256` dem Ergebnis von `sha256sum`.

Die externen Nachweise lassen sich direkt mit den Standardbefehlen prüfen. Das eingebettete Verfahren ist projektspezifisch und wurde funktional getestet. Es hat kein unabhängiges Sicherheits-Audit durchlaufen. Die Python-Hilfsroutine und die Ed25519-Prüfung mit OpenSSL lesen jeweils die gesamte Nachricht in den Speicher.

### PE und Mach-O

Windows und macOS verwenden den JSON-Schlüssel `buildSeal`. Das Modul füllt zuerst die vordefinierten Hex-Felder, dann signiert das native Werkzeug. Anschließend vergleicht das Modul die geschützten Bytes vor und nach dem Signieren. Bei Abweichungen bricht der Build ab. Erst danach entstehen die externen Nachweise über die vollständige fertige Datei.

Für die eingebetteten Werte verwendet das Modul auf beiden Plattformen dieselbe Reihenfolge wie unter Linux. Das Präfix für Ed25519 lautet `PE-BuildSeal-Ed25519-v1` bzw. `MACHO-BuildSeal-Ed25519-v1` mit abschließendem Nullbyte. Die folgenden formatbedingten Ausnahmen verhindern, dass sich die eingebetteten und die nativen Signaturen gegenseitig verändern.

- **PE**. Das Modul setzt die PE-Prüfsumme in der Prüfdarstellung auf null. Nur bei konfiguriertem Authenticode setzt es zusätzlich den Verzeichniseintrag der Zertifikatstabelle auf null, schließt die angehängte Zertifikatstabelle aus und füllt bis zur nächsten 8-Byte-Grenze mit Nullbytes auf. Es prüft die Grenzen der Tabelle und die Ressource 47001.
- **Mach-O**. Die Prüfdarstellung beginnt mit den vier Formatbytes. Pro Architektur folgen die Länge als vorzeichenlose 64-Bit-Zahl in Big Endian und der Inhalt bis zum nativen Signaturblock. Bei vorhandener Signatur werden die Größe in `LC_CODE_SIGNATURE` und die beiden Größenfelder `vmsize` und `filesize` von `__LINKEDIT` auf null gesetzt. Bei Universal Binaries müssen alle Architekturen dasselbe JSON enthalten. Der äußere Index und die Ausrichtungslücken können sich durch eine Signatur ändern.
- **Folge für die Prüfung**. Die eingebetteten Werte erfassen die native Signatur selbst nicht. Prüfe sie zusätzlich mit `MyApplication_verify_native` oder verwende das gemeinsame Ziel `MyApplication_verify`. Zum exakten Bytevergleich einschließlich aller Signaturdaten eignen sich die externe Ed25519-Signatur oder der vollständige, separat abgesicherte SHA-256-Wert.

## Reihenfolge im Release-Build

Das Modul füllt die reservierten Bereiche in einem `POST_BUILD`-Schritt. Alle anderen Änderungen am Binary müssen vorher abgeschlossen sein. Für ein von Symbolen befreites ELF-Binary kannst du vor dem Modulaufruf `target_link_options(MyApplication PRIVATE "LINKER:-s")` setzen. Nachträgliches `strip`, Änderungen am RPATH oder nachträgliche Patches ändern die geschützten Bytes. Kontrolliere deshalb auch das tatsächlich ausgelieferte Binary.

Die externen Dateien `.sha256`, `.sig` und `.ima` liegen je nach Konfiguration neben dem Binary oder dem App-Bundle und müssen bei Bedarf separat mit ausgeliefert werden. Ein Wechsel des Modus entfernt beim nächsten Linken unveränderte, vom Modul erzeugte Begleitdateien. Bei fehlenden Nachweisen schlägt die Prüfung fehl. Zum bewussten Neuerzeugen aus den Quellen eignet sich `cmake --build build-signed --clean-first`. Das private Schlüsselmaterial muss dafür verfügbar sein.

## Tests

```sh
cmake -S . -B build-tests -DBUILDSEAL_INTEGRITY_TESTS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build-tests --config Release
ctest --test-dir build-tests -C Release --output-on-failure -j 4
```

Auf macOS und Windows bauen die Tests isolierte Beispielprojekte und prüfen Version, Zähler, Integrität, geänderte Binärdaten und fehlende Nachweise. Mit `BUILDSEAL_INTEGRITY_TESTS` kommt ein temporärer Ed25519-Schlüssel hinzu. Auf einem Mac wird auch die Ad-hoc-Signatur eines App-Bundles getestet. Mit `osslsigncode` und den erweiterten Tests wird ein Windows-Programm mit einem selbst erzeugten Testzertifikat signiert. Die Tests installieren kein Zertifikat und starten keine Notarisierung.

Die erweiterten Linux-Tests benötigen `cryptography`, OpenSSL 3 und `sha256sum`. Sie erzeugen temporäre Schlüssel und prüfen sämtliche Moduskombinationen, beschädigte oder fehlende Nachweise, verschlüsselte Schlüssel, Schlüsselwechsel, manipulierte Dateien und die PID-Abfrage. Nur der PID-Test startet ein kurzlebiges, eigens kompiliertes Testprogramm.

Die IMA-Tests kontrollieren zusätzlich Header, Zertifikatswechsel, verschlüsselte Schlüssel, falsche Signaturen und das Zusammenspiel aller drei Verfahren. Für die unprivilegierten Attributtests verwendet ausschließlich eine temporäre Kopie des Helfers `user.ima`. Wenn `evmctl` verfügbar ist, vergleicht ein weiterer Test die erzeugten Bytes mit denen von `evmctl ima_sign` und prüft sie mit `ima_verify` (getestet mit Version 1.5). Die Tests verändern keine IMA-Richtlinien. Der oben beschriebene Kernel-Test wurde separat durchgeführt.

## Bash-Skript für eingebettete Nachweise

Der folgende Code ist vollständig und lässt sich als `check-embedded.sh` speichern. Er ist auf die kompakte `.note.package` dieses Moduls mit `buildSeal.format = 1` zugeschnitten. Verwende eine vertrauenswürdige Kopie des Skripts. Es benötigt weder `jq` noch `xxd`. Getestet wurde es mit Bash 5.2, GNU Binutils 2.44, GNU Coreutils 9.7 und OpenSSL 3.5.10 unter Linux auf x86-64.

Das Skript ermittelt den Datei-Offset der ELF-Note mit `readelf -SW`. Durch `LC_ALL=C` zählen auch bei Umlauten die Bytes. Es ändert nur die reservierten Hex-Felder einer privaten Arbeitskopie. Eine globale Textersetzung im Binary könnte andere Daten treffen.

Für SHA-256 bleibt die Signatur erhalten. Für Ed25519 wird zusätzlich das Signaturfeld mit dem Zeichen `0` (Byte `0x30`) gefüllt. Auf das Präfix folgt genau ein Nullbyte (`0x00`). OpenSSL erhält die zusammengesetzte Nachricht als reguläre Datei. Plane für diesen Schritt temporären Platz für ungefähr zwei Kopien des Binaries ein.

```bash
#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
umask 077
fail() { printf 'Fehler: %s\n' "$1" >&2; exit 1; }

case "${1-}:$#" in
    fingerprint:2|signature:3|all:3) ;;
    *) fail 'Aufruf: check-embedded.sh fingerprint ELF | {signature|all} ELF PUBLIC.pem' ;;
esac
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cat -- "$2" > "$tmp/elf"

# readelf -SW liefert nach dem Index Name, Typ, Adresse, Datei-Offset und Größe.
layout=$(readelf -SW "$tmp/elf" | awk '
    sub(/^[ \t]*\[[ \t]*[0-9]+\][ \t]+/, "") && $1 == ".note.package" {
        if ($2 != "NOTE") exit 1
        print $4, $5
        n++
    }
    END { if (n != 1) exit 1 }
') || fail '.note.package fehlt oder ist nicht eindeutig'
read -r off size <<< "$layout"
number='^0?[[:xdigit:]]{1,15}$'
[[ $off =~ $number && $size =~ $number ]] || fail 'Ungültige Sektionsdaten'
off=$((16#$off))
size=$((16#$size))
length=$(stat -c %s "$tmp/elf")
(( size >= 20 && off + size <= length )) || fail 'Ungültige Grenzen'
dd if="$tmp/elf" of="$tmp/note" iflag=skip_bytes,count_bytes \
    skip="$off" count="$size" status=none

# Die FDO-Note beginnt mit 12 Byte Header und dem Namen FDO plus Nullbyte.
case $(od -An -tx1 -N16 "$tmp/note" | tr -d '[:space:]') in
    04000000????????7e1afeca46444f00) order=little ;;
    00000004????????cafe1a7e46444f00) order=big ;;
    *) fail 'Ungültiger FDO-Header' ;;
esac
desc=$(od --endian="$order" -An -tu4 -j4 -N4 "$tmp/note")
IFS= read -r -d '' json < <(tail -c +17 "$tmp/note") || fail 'Abschluss der Note fehlt'
pad=$((size - 16 - ${#json}))
(( size == 16 + (desc + 3) / 4 * 4 && pad >= 1 && pad <= 4 && ${#json} < desc )) ||
    fail 'Ungültige Länge der Note'
[[ -z $(tail -c "$pad" "$tmp/note" | od -An -tx1 | tr -d '0[:space:]') ]] ||
    fail 'Ungültige Füllbytes'

# Der letzte Integritätsblock legt zugleich das Präfix für Ed25519 fest.
marker='"buildSeal":{"format":1,'
legacy='"elfIntegrity":{"format":1,'
fields=${json##*"$marker"}
old_fields=${json##*"$legacy"}
scheme=BuildSeal
if (( ${#old_fields} < ${#fields} )); then
    fields=$old_fields
    scheme=BuildInfo
fi
[[ $fields != "$json" ]] || fail 'BuildSeal-Integritätsblock im Format 1 fehlt'
base=$((off + 16 + ${#json} - ${#fields}))
rest=$fields
fp='' sig=''
# IMA liegt außerhalb der ELF-Datei. Ihre Modusangabe bleibt Teil der signierten Bytes.
ima='^"ima":\{"algorithm":"RSA_SHA256","mode":"(DETACHED|XATTR|BOTH)","version":2\},'
if [[ $rest =~ $ima ]]; then
    rest=${rest:${#BASH_REMATCH[0]}}
fi
# Die dritte Gruppe enthält die Hex-Zeichen. Bei DETACHED bleibt sie leer.
f='^"fingerprint":\{"algorithm":"SHA256","mode":"(DETACHED"|(EMBEDDED|BOTH)","hex":"([0-9a-f]{64})")\}'
s='^"signature":\{"algorithm":"ED25519","mode":"(DETACHED"|(EMBEDDED|BOTH)","hex":"([0-9a-f]{128})"),"keyId":"([^"\\]|\\.)*"\}\}\}$'
if [[ $rest =~ $f ]]; then
    fp=${BASH_REMATCH[3]}
    rest=${rest:${#BASH_REMATCH[0]}}
    [[ $rest == '}}' || $rest == ',"signature":'* ]] || fail 'Unerwartetes Feld'
    rest=${rest#,}
fi
if [[ $rest =~ $s ]]; then
    sig=${BASH_REMATCH[3]}
elif [[ $rest != '}}' ]]; then
    fail 'Ungültiger Integritätsblock'
fi

# Genau den Inhalt eines hex-Feldes durch Zeichen '0' (0x30) ersetzen.
zero_field() {
    local prefix='"hex":"' needle before pos
    needle=$prefix$1'"'
    before=${fields%%"$needle"*}
    [[ $before != "$fields" ]] || fail 'Hex-Feld nicht gefunden'
    pos=$((base + ${#before} + ${#prefix}))
    printf '%0*d' "${#1}" 0 | dd of="$tmp/elf" bs=1 seek="$pos" conv=notrunc status=none
}

if [[ -n $fp ]]; then
    zero_field "$fp"
    actual=$(sha256sum < "$tmp/elf")
    [[ ${actual%% *} == "$fp" ]] || fail 'Eingebetteter SHA-256-Wert weicht ab'
    printf 'Eingebetteter SHA-256-Wert stimmt überein.\n'
elif [[ $1 != signature ]]; then
    fail 'Eingebetteter Fingerprint fehlt'
fi

if [[ $1 != fingerprint ]]; then
    [[ -n $sig ]] || fail 'Eingebettete Signatur fehlt'
    zero_field "$sig"
    # Je zwei Hex-Zeichen ergeben ein Byte. Binärdaten direkt in Dateien schreiben.
    for ((i=0; i<128; i+=2)); do
        printf '%b' "\\x${sig:i:2}"
    done > "$tmp/sig"
    printf 'ELF-%s-Ed25519-v1\0' "$scheme" > "$tmp/input"
    cat "$tmp/elf" >> "$tmp/input"
    openssl pkeyutl -verify -rawin -pubin -inkey "$3" \
        -in "$tmp/input" -sigfile "$tmp/sig"
fi
```

Ein fehlender oder abweichender Fingerprint führt beim Aufruf `fingerprint` zum Abbruch. Beim Aufruf `signature` darf der Fingerprint fehlen, wenn das Release keinen eingebetteten Fingerprint vorsieht. Ist er vorhanden, wird er vor der Signatur geprüft. Bei `all` müssen beide vorhanden und gültig sein. Eine einzelne Erfolgsmeldung für den Fingerprint genügt in diesem Fall noch nicht.

## Referenzen

- [Apple zur Signatur von macOS-Software](https://developer.apple.com/documentation/xcode/creating-distribution-signed-code-for-the-mac)
- [Apple zur Notarisierung](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
- [Microsoft SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)
- [Microsoft zum Umfang von PE-Signaturen](https://learn.microsoft.com/en-us/windows/win32/secbp/understanding-pe-signatures)
- [Red Hat zu IMA-Signaturen, Schlüsselringen und Appraisal-Regeln](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/managing_monitoring_and_updating_the_kernel/extending-customizing-and-troubleshooting-kernel-integrity-subsystem_assembly_managing-kernel-command-line-parameters-with-uki)
- [Handbuch von evmctl](https://manpages.debian.org/trixie/ima-evm-utils/evmctl.1.en.html)
- [GNU readelf und die Anzeige der ELF-Sektionen](https://sourceware.org/binutils/docs/binutils/readelf.html)
- [Linux-Handbuch zu /proc/PID/exe](https://man7.org/linux/man-pages/man5/proc_pid_exe.5.html)
- [UAPI.8 und das Format der ELF-Note](https://uapi-group.org/specifications/specs/package_metadata_for_executable_files/)
- [Ed25519 in cryptography](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/)
- [OpenSSL pkeyutl](https://docs.openssl.org/3.0/man1/openssl-pkeyutl/)
- [NIST Secure Hash Standard](https://csrc.nist.gov/pubs/fips/180-4/upd1/final)
