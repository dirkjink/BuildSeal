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
