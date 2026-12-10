"""BuildSeal metadata and integrity for ELF, Mach-O and PE, executed on the host.

The verifier never executes the inspected binary.
SHA-256 needs only Python's standard library. Ed25519 and IMA use cryptography.
"""
import argparse
import errno
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import tempfile

# -I excludes the current working directory. Only add the trusted module directory.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import binary_formats
import native_sign

PARTS = {"EMBEDDED": ("embedded",), "DETACHED": ("detached",),
         "BOTH": ("embedded", "detached")}
NAMES = ("fingerprint", "signature")
SIZE = {"fingerprint": 64, "signature": 128}  # lowercase hexadecimal
ALGO = {"fingerprint": "SHA256", "signature": "ED25519"}
IMA_PARTS = {"DETACHED": ("detached",), "XATTR": ("xattr",), "BOTH": ("detached", "xattr")}
IMA_ATTR = "security.ima"
# Linux EVM_IMA_XATTR_DIGSIG + signature_v2_hdr, SHA-256 (linux/hash_info.h).
IMA_HEADER = struct.Struct(">BBB4sH")


def setting(name):
    """Environment variable for BuildSeal with legacy ELF compatibility."""
    return os.environ.get("BUILDSEAL_" + name, os.environ.get("ELF_" + name))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), "Doppelter JSON-Schlüssel in den Build-Metadaten.")
    return value


def package_note(data):
    """Locate the GNU ld FDO note in the ELF section table, never by text search."""
    require(data[:4] == b"\x7fELF" and len(data) >= 52, "Keine vollständige ELF-Datei.")
    bits, order = data[4:6]
    require(bits in (1, 2) and order in (1, 2), "Unbekanntes ELF-Format.")
    endian = "<" if order == 1 else ">"
    header = struct.Struct(endian + ("HHIIIIIHHHHHH" if bits == 1 else "HHIQQQIHHHHHH"))
    section = struct.Struct(endian + ("IIIIIIIIII" if bits == 1 else "IIQQQQIIQQ"))
    values = header.unpack_from(data, 16)
    table = values[5]
    stride, count, names_id = values[-3:]
    require(table and stride == section.size, "ELF-Sektionstabelle fehlt oder ist ungültig.")
    first = section.unpack_from(data, table)
    if not count:
        count = first[5]
    if names_id == 0xffff:
        names_id = first[6]
    require(0 < names_id < count and table + count * stride <= len(data),
            "Ungültige ELF-Sektionsindizes.")
    names = section.unpack_from(data, table + names_id * stride)
    start, length = names[4:6]
    require(names[1] == 3 and start + length <= len(data), "Ungültige ELF-Namenstabelle.")
    notes = []
    for index in range(1, count):
        entry = section.unpack_from(data, table + index * stride)
        if data.startswith(b".note.package\0", start + entry[0], start + length):
            require(entry[1] == 7, "Falscher Typ für .note.package.")
            notes.append(entry[4:6])
    require(len(notes) == 1, "Genau eine .note.package erforderlich.")
    off, size = notes[0]
    require(size >= 16 and off + size <= len(data), "Beschädigte .note.package.")
    owner_size, desc_size, note_type, owner = struct.unpack_from(endian + "III4s", data, off)
    require((owner_size, note_type, owner) == (4, 0xcafe1a7e, b"FDO\0")
            and desc_size > 0 and (desc_size + 3) // 4 * 4 == size - 16,
            "Ungültiger FDO-Header.")
    payload = data[off + 16:off + size]
    require(payload[desc_size-1] == 0 and not any(payload[desc_size:]),
            "Ungültiges Ende der ELF-Note.")
    return off + 16, payload.rstrip(b"\0")


def layout(fingerprint, signature, key_id, ima=None, native=None):
    result = {"format": 1}
    if native:
        require(native in ("CODESIGN", "AUTHENTICODE"), "Unbekannte native Signatur.")
        result["native"] = native
    if ima:
        require(ima in IMA_PARTS, "Ungültiger IMA-Modus.")
        result["ima"] = {"algorithm": "RSA_SHA256", "mode": ima, "version": 2}
    for name, mode in zip(NAMES, (fingerprint, signature)):
        if not mode:
            continue
        require(mode in PARTS, "Ungültiger Modus für " + name)
        item = {"algorithm": ALGO[name], "mode": mode}
        if "embedded" in PARTS[mode]:
            item["hex"] = "0" * SIZE[name]
        if name == "signature":
            item["keyId"] = key_id
        result[name] = item
    return result


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def metadata(data):
    if data.startswith(b"\x7fELF"):
        offset, payload = package_note(data)
        return None, [offset], payload
    container = binary_formats.parse(data)
    return container, container.offsets, container.payload


class Image:
    """The canonical last JSON member fixes the sizes and positions of both slots."""
    def __init__(self, stream):
        # Keep /proc/PID/exe intact. Resolving it could select a newer deployment.
        self.data = stream.read()
        self.container, offsets, payload = metadata(self.data)
        self.kind = self.container.kind if self.container else "ELF"
        meta = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object)
        require(isinstance(meta, dict), "Kein JSON-Objekt in den Build-Metadaten.")
        # Only the canonical final member selects the signature domain. Never
        # fall back to another domain after a failed signature check.
        legacy_name = "elfIntegrity" if self.kind == "ELF" else "buildIntegrity"
        member_name = next(reversed(meta), None)
        require(member_name in ("buildSeal", legacy_name), "Kein BuildSeal-Integritätsblock im Binary.")
        scheme = "BuildSeal" if member_name == "buildSeal" else "BuildInfo"
        self.domain = f"{self.kind}-{scheme}-Ed25519-v1\0".encode("ascii")
        self.info = meta.pop(member_name)
        self.metadata = meta
        require(isinstance(self.info, dict), "Keine Integritätsangaben im Binary.")
        modes = []
        for name in NAMES:
            item = self.info.get(name, {})
            require(isinstance(item, dict), "Ungültiges Feld " + name)
            modes.append(item.get("mode"))
        key_id = self.info.get("signature", {}).get("keyId", "")
        ima = self.info.get("ima", {})
        require(isinstance(ima, dict), "Ungültiger IMA-Block.")
        native = self.info.get("native")
        require(not ima or self.kind == "ELF", "IMA setzt ELF voraus.")
        require(not native or (native, self.kind) in (("CODESIGN", "MACHO"), ("AUTHENTICODE", "PE")),
                "Native Signatur passt nicht zum Binärformat.")
        require(isinstance(key_id, str) and (any(modes) or ima or native), "Ungültiger Integritätsblock.")
        expected = layout(*modes, key_id, ima.get("mode"), native)
        for name in NAMES:
            if "hex" in expected.get(name, {}):
                value = self.info[name].get("hex", "")
                require(isinstance(value, str) and re.fullmatch("[0-9a-f]{%d}" % SIZE[name], value),
                        "Fehlerhaftes Hex-Feld für " + name)
                expected[name]["hex"] = value
        # No offsets, lengths or exclusion ranges are accepted from the caller.
        suffix = ('"' + member_name + '":' + compact(expected) + '}').encode("utf-8")
        require(payload.endswith(suffix), "Beschädigter oder unbekannter Integritätsblock.")
        self.slots = {}
        for name in NAMES:
            if "hex" in expected.get(name, {}):
                member = suffix.index(('"' + name + '":{').encode("ascii"))
                pos = suffix.index(b'"hex":"', member) + len(b'"hex":"')
                starts = [offset + len(payload) - len(suffix) + pos for offset in offsets]
                self.slots[name] = [slice(begin, begin+SIZE[name]) for begin in starts]

    def protected_bytes(self, data):
        if self.kind == "PE":
            return self.container.canonical(data, authenticode=self.info.get("native") == "AUTHENTICODE")
        return self.container.canonical(data) if self.container else bytes(data)

    def normalized(self, *names):
        data = bytearray(self.data)
        for name in names:
            for slot in self.slots.get(name, ()):
                data[slot] = b"0" * SIZE[name]
        return self.protected_bytes(data)

    def signing_input(self):
        # Domain separation prevents reuse as a detached whole-file signature.
        return self.domain + self.normalized("signature", "fingerprint")

    def fill(self, name, value):
        require(len(value) == SIZE[name], "Unerwartete Länge für " + name)
        data = bytearray(self.data)
        for slot in self.slots[name]:
            data[slot] = value.encode("ascii")
        self.data = bytes(data)


def private_pem(path, password_var):
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    password_file = setting(password_var)
    pem = Path(path).read_bytes()
    password = None
    if password_file and b"ENCRYPTED PRIVATE KEY" in pem:
        password = Path(password_file).read_bytes().rstrip(b"\r\n")
    try:
        return serialization.load_pem_private_key(pem, password=password)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise ValueError(f"Privater PEM-Schlüssel oder BUILDSEAL_{password_var} ungültig.") from exc


def ed_key(path, private=False):
    try:
        from cryptography.exceptions import UnsupportedAlgorithm
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    except ImportError as exc:
        raise ValueError("Für Ed25519 wird das Python-Paket cryptography benötigt.") from exc
    if not private:
        try:
            key = serialization.load_pem_public_key(Path(path).read_bytes())
        except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
            raise ValueError("Ungültiger öffentlicher PEM-Schlüssel.") from exc
        require(isinstance(key, Ed25519PublicKey), "Kein öffentlicher Ed25519-Schlüssel.")
        return key
    key = private_pem(path, "SIGNING_PASSWORD_FILE")
    require(isinstance(key, Ed25519PrivateKey), "Kein privater Ed25519-Schlüssel.")
    return key


def public_bytes(key):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return key.public_bytes(Encoding.Raw, PublicFormat.Raw)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ImaCertificate:
    """Pinned X.509 public key for a Linux IMA v2 file-content signature."""

    def __init__(self, path):
        require(path, "IMA_CERTIFICATE fehlt.")
        try:
            from cryptography import x509
            from cryptography.exceptions import UnsupportedAlgorithm
            from cryptography.hazmat.primitives.asymmetric import rsa
        except ImportError as exc:
            raise ValueError("Für IMA wird das Python-Paket cryptography benötigt.") from exc
        raw = Path(path).read_bytes()
        try:
            cert = (x509.load_pem_x509_certificate(raw) if raw.startswith(b"-----BEGIN")
                    else x509.load_der_x509_certificate(raw))
            self.key = cert.public_key()
            skid = cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
        except x509.ExtensionNotFound as exc:
            raise ValueError("Subject Key Identifier im IMA-Zertifikat fehlt.") from exc
        except (ValueError, UnsupportedAlgorithm) as exc:
            raise ValueError("Ungültiges IMA-Zertifikat. Erwartet wird X.509 in DER oder PEM.") from exc
        require(isinstance(self.key, rsa.RSAPublicKey) and self.key.key_size >= 2048,
                "IMA benötigt ein RSA-Zertifikat mit mindestens 2048 Bit.")
        require(len(skid) >= 4, "Subject Key Identifier zu kurz.")
        try:
            usage = cert.extensions.get_extension_for_class(x509.KeyUsage).value
            require(usage.digital_signature, "Das IMA-Zertifikat erlaubt keine digitalen Signaturen.")
        except x509.ExtensionNotFound:
            pass
        self.key_id = skid[-4:]
        size = (self.key.key_size + 7) // 8
        self.header = IMA_HEADER.pack(0x03, 2, 4, self.key_id, size)
        self.size = len(self.header) + size

    def sign(self, path, data):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
        require(path, "IMA PRIVATE_KEY fehlt.")
        key = private_pem(path, "IMA_PASSWORD_FILE")
        require(isinstance(key, rsa.RSAPrivateKey)
                and key.public_key().public_numbers() == self.key.public_numbers(),
                "Privater RSA-Schlüssel und IMA-Zertifikat passen nicht zusammen.")
        return self.header + key.sign(data, padding.PKCS1v15(), hashes.SHA256())

    def valid(self, signature, data):
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        if len(signature) != self.size or not signature.startswith(self.header):
            return False
        try:
            self.key.verify(signature[IMA_HEADER.size:], data, padding.PKCS1v15(), hashes.SHA256())
        except InvalidSignature:
            return False
        return True


def set_ima(stream, signature):
    # No fallback to user.ima or detached output on permission or filesystem errors.
    try:
        os.setxattr(stream.fileno(), IMA_ATTR, signature)
        require(os.getxattr(stream.fileno(), IMA_ATTR) == signature, "security.ima weicht ab.")
    except OSError as exc:
        raise ValueError(f"security.ima konnte nicht gesetzt oder gelesen werden ({exc}). "
                         "Rechte und Dateisystem prüfen oder mit MODE DETACHED bauen.") from exc


def ima_sidecar(args):
    return Path(args.ima_file or str(args.binary) + ".ima")


def apply_ima(args):
    # Verify and write on the very same inode. Never use a private key at deployment.
    cert = ImaCertificate(args.ima_certificate)
    signature = ima_sidecar(args).read_bytes()
    fd = os.open(args.binary, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "Reguläre Zieldatei erforderlich.")
        require(cert.valid(signature, stream.read()), "Ungültige IMA-Signatur. Attribut bleibt unverändert.")
        set_ima(stream, signature)
    print("IMA-Signatur geprüft und security.ima gesetzt.")


def write_atomic(path, content, mode, ima=None):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".buildseal-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            if os.name != "nt":
                os.fchmod(stream.fileno(), mode)
        if ima is not None:
            # Close the last writer before setting the attribute.
            with open(tmp, "rb") as stream:
                set_ima(stream, ima)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sidecar_base(path):
    # Keep detached evidence out of the code signature's sealed resources.
    if (path.parent.name == "MacOS" and path.parent.parent.name == "Contents"
            and path.parents[2].suffix == ".app"):
        return path.parents[2]
    return path


def seal(args):
    path = args.binary
    require(not path.is_symlink() and path.is_file(), "Nur reguläre Linker-Ausgaben sind zulässig.")
    with path.open("rb") as stream:
        image = Image(stream)
    # Only fill the expected linker placeholders. The policy comes from CMake.
    expected = layout(args.fingerprint, args.signature, args.key_id, args.ima, args.native)
    require(image.info == expected, "Linker-Ausgabe weicht vom erwarteten leeren Layout ab.")
    mode = stat.S_IMODE(path.stat().st_mode) & 0o777
    if args.signature:
        require(args.private_key, "PRIVATE_KEY fehlt.")
        key = ed_key(args.private_key, private=True)
        if args.public_key:
            pub = ed_key(args.public_key)
            require(public_bytes(pub) == public_bytes(key.public_key()),
                    "Öffentlicher und privater Schlüssel passen nicht zusammen.")
    # Both slots still contain ASCII '0'. The fingerprint subsequently covers
    # the signature as well, so damage to it is detectable even without a key.
    if "signature" in image.slots:
        image.fill("signature", key.sign(image.signing_input()).hex())
    if "fingerprint" in image.slots:
        image.fill("fingerprint", sha(image.normalized("fingerprint")))

    # A native signer changes the file. Check that it preserved the protected
    # content and all slots before generating full-file signatures and hashes.
    if image.container and (args.native or image.slots):
        before = image.protected_bytes(image.data)
        if image.slots:
            content = image.data if args.native else image.container.refresh(image.data)
            write_atomic(path, content, mode)
        if args.native:
            native_sign.sign(args)
        with path.open("rb") as stream:
            image = Image(stream)
        require(image.container and before == image.protected_bytes(image.data),
                "Signierung hat geschützte Programmdaten geändert.")

    base = sidecar_base(path)
    outputs = {}
    if args.signature in ("DETACHED", "BOTH"):
        outputs[".sig"] = key.sign(image.data)
    if args.fingerprint in ("DETACHED", "BOTH"):
        filename = path.relative_to(base.parent).as_posix()
        require(not any(c in filename for c in "\\\r\n"), "Dateiname für sha256sum nicht geeignet.")
        outputs[".sha256"] = (sha(image.data) + "  " + filename + "\n").encode()
    # IMA covers every byte of the finished ELF, without prefixes or exclusions.
    xattr = None
    if args.ima:
        cert = ImaCertificate(args.ima_certificate)
        signature = cert.sign(args.ima_private_key, image.data)
        require(cert.valid(signature, image.data), "Erzeugte IMA-Signatur ist ungültig.")
        if "detached" in IMA_PARTS[args.ima]:
            outputs[".ima"] = signature
        if "xattr" in IMA_PARTS[args.ima]:
            xattr = signature
    # Sidecars refer to the exact final bytes, including both filled slots.
    for filename in (args.private_key, args.public_key, args.ima_private_key, args.ima_certificate,
                     args.win_key, args.win_cert, args.win_ca, native_sign.windows_password_file(),
                     setting("SIGNING_PASSWORD_FILE"), setting("IMA_PASSWORD_FILE")):
        if filename:
            for extension in outputs:
                dest = Path(str(base) + extension)
                require(not dest.exists() or not dest.samefile(filename),
                        "Eine Begleitdatei würde eine Schlüsseldatei überschreiben.")
    if (image.slots and not image.container) or xattr is not None:
        write_atomic(path, image.data, mode, xattr)
    for extension, content in outputs.items():
        write_atomic(Path(str(base) + extension), content, 0o644)


def check_part(mode, requirement):
    if not requirement or requirement == "AUTO":
        return PARTS[mode]
    return PARTS[requirement]


def check_ima(args, stream, image, requirement, cert_path):
    policy = image.info.get("ima")
    if not policy:
        return {"status": "MISSING"}
    if args.action == "verify" and not requirement:
        return dict(policy, status="NOT_REQUESTED")
    if not cert_path:
        return dict(policy, status="NOT_VERIFIED", reason="IMA_CERTIFICATE_REQUIRED")
    cert = ImaCertificate(cert_path)
    report = dict(policy, keyId=cert.key_id.hex(), status="VALID")
    # A detached build can be deployed to security.ima, so an explicit request
    # selects the current storage location independently of the build mode.
    mode = policy["mode"] if requirement in (None, "AUTO") else requirement
    report["checkedMode"] = mode
    for part in IMA_PARTS[mode]:
        try:
            value = (os.getxattr(stream.fileno(), IMA_ATTR) if part == "xattr"
                     else ima_sidecar(args).read_bytes())
            status = "VALID" if cert.valid(value, image.data) else "INVALID"
        except OSError as exc:
            if exc.errno not in (errno.ENOENT, errno.ENODATA):
                raise
            status = "MISSING"
        report[part] = {"status": status}
        if status != "VALID":
            report["status"] = status
    return report


def verify(args, stream):
    image = Image(stream)
    digest = sha(image.data)
    result = {"metadata": image.metadata, "fileSha256": digest, "binaryFormat": image.kind}
    pub_path = args.public_key or setting("PUBLIC_KEY")
    cert_path = args.ima_certificate or setting("IMA_CERTIFICATE")
    required = {"fingerprint": args.fingerprint, "signature": args.signature, "ima": args.ima}
    # A verification without an explicit selection checks all configured parts.
    # Supplying a public key always requires a signature in this default mode.
    automatic = not (any(required.values()) or args.expected_sha256 or args.native)
    if args.action == "verify" and automatic:
        for name in NAMES:
            if name in image.info or (name == "signature" and pub_path):
                required[name] = "AUTO"
        if "ima" in image.info or cert_path:
            required["ima"] = "AUTO"
    if args.action == "verify" and args.public_key and not required["signature"]:
        required["signature"] = "AUTO"
    if args.action == "verify" and args.ima_certificate and not required["ima"]:
        required["ima"] = "AUTO"
    for name in required:
        if getattr(args, name + "_file"):
            require(required[name] in ("DETACHED", "BOTH"),
                    "Externe Referenz benötigt DETACHED oder BOTH.")
    if args.expected_sha256 is not None:
        require(args.expected_sha256, "Leere SHA-256-Referenz.")
    failed = False
    if args.expected_sha256:
        reference = args.expected_sha256.lower()
        require(re.fullmatch("[0-9a-f]{64}", reference), "EXPECTED_SHA256 braucht 64 Hex-Zeichen.")
        failed = not hmac.compare_digest(reference, digest)
        result["reference"] = "MISMATCH" if failed else "MATCH"

    embedded_ok = True
    computed = None
    if "fingerprint" in image.slots:
        computed = sha(image.normalized("fingerprint"))
        embedded_ok = hmac.compare_digest(computed, image.info["fingerprint"]["hex"])

    for name in NAMES:
        policy = image.info.get(name)
        if not policy:
            if required[name]:
                result[name] = {"status": "MISSING"}
                failed = True
            continue
        if args.action == "verify" and not required[name]:
            result[name] = {"status": "NOT_REQUESTED"}
            continue
        mode = policy["mode"]
        report = {k: v for k, v in policy.items() if k != "hex"}
        result[name] = report
        is_sig = name == "signature"
        success = "VALID" if is_sig else "MATCH"
        public = ed_key(pub_path) if is_sig and pub_path else None
        statuses = []
        for part in check_part(mode, required[name]):
            details = {}
            is_embed = part == "embedded"
            if part not in PARTS[mode]:
                status = "MISSING"
            elif is_sig and public is None:
                status = "NOT_VERIFIED"
                details["reason"] = "PUBLIC_KEY_REQUIRED"
            else:
                try:
                    if is_sig:
                        from cryptography.exceptions import InvalidSignature
                        if is_embed:
                            sig = bytes.fromhex(policy["hex"])
                            data = image.signing_input()
                        else:
                            sig = Path(args.signature_file or str(sidecar_base(args.binary)) + ".sig").read_bytes()
                            data = image.data
                        try:
                            public.verify(sig, data)
                            # Neither slot may be tampered with. The recomputed
                            # fingerprint must match before reporting VALID.
                            status = "VALID" if embedded_ok else "INVALID"
                        except (InvalidSignature, ValueError):
                            status = "INVALID"
                    else:
                        if is_embed:
                            stored, calculated = policy["hex"], computed
                        else:
                            sidecar = Path(args.fingerprint_file or str(sidecar_base(args.binary)) + ".sha256")
                            value = sidecar.read_bytes()
                            match = re.fullmatch(rb"([a-fA-F0-9]{64})(?: [ *][^\r\n]+)?\r?\n?", value)
                            require(match, "Fehlerhaftes Format der SHA-256-Datei.")
                            stored, calculated = match[1].decode().lower(), digest
                        details.update(stored=stored, calculated=calculated)
                        status = "MATCH" if hmac.compare_digest(stored, calculated) else "MISMATCH"
                except FileNotFoundError:
                    status = "MISSING"
            report[part] = dict(details, status=status)
            statuses.append(status)
        report["status"] = next((s for s in statuses if s != success), success)
        if required[name] and report["status"] != success:
            failed = True

    if "ima" in image.info or required["ima"]:
        result["ima"] = check_ima(args, stream, image, required["ima"], cert_path)
        if required["ima"] and result["ima"]["status"] != "VALID":
            failed = True
    native = image.info.get("native")
    requested_native = args.native or (native if automatic and args.action == "verify" else None)
    if requested_native:
        require(native == requested_native, "Erwartete native Signatur fehlt.")
        native_sign.verify(args, native)
        result["native"] = {"type": native, "status": "VALID"}
    elif native:
        result["native"] = {"type": native, "status": "NOT_REQUESTED"}
    if args.action == "verify":
        require(any(required.values()) or args.expected_sha256 or requested_native, "Keine Prüfung angefordert.")
        result["result"] = "FAILED" if failed else "PASSED"
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    if sys.argv[1:2] == ["apply-ima"]:
        parser.add_argument("action", choices=("apply-ima",))
        parser.add_argument("--binary", type=Path, required=True)
        parser.add_argument("--ima-certificate", required=True)
        parser.add_argument("--ima-file")
        apply_ima(parser.parse_args())
        return 0
    parser.add_argument("--ima", choices=(*IMA_PARTS, "AUTO"))
    parser.add_argument("--ima-file")
    parser.add_argument("--ima-private-key")
    parser.add_argument("--ima-certificate")
    native_sign.options(parser)
    parser.add_argument("action", choices=("layout", "seal", "inspect", "verify", "read"))
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--key-id", default="")
    parser.add_argument("--private-key")
    parser.add_argument("--public-key")
    parser.add_argument("--expected-sha256")
    for name in NAMES:
        parser.add_argument("--" + name, choices=(*PARTS, "AUTO"))
        parser.add_argument("--" + name + "-file")
    args = parser.parse_args()
    if args.action == "layout":
        if args.signature:
            try:
                import cryptography.hazmat.primitives.asymmetric.ed25519  # dependency check
            except ImportError as exc:
                raise ValueError("Für Ed25519 fehlt das Python-Paket cryptography.") from exc
        if args.ima:
            ImaCertificate(args.ima_certificate)
        print(compact(layout(args.fingerprint, args.signature, args.key_id, args.ima, args.native)))
        return 0
    require(args.binary, "--binary fehlt.")
    if args.action == "read":
        payload = metadata(args.binary.read_bytes())[2]
        value = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object)
        require(isinstance(value, dict), "Ungültige Build-Metadaten.")
        sys.stdout.buffer.write(payload)
        return 0
    if args.action == "seal":
        seal(args)
        return 0
    with args.binary.open("rb") as stream:
        return verify(args, stream)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, struct.error, ImportError, RecursionError) as exc:
        print("Build-Integritätsprüfung: " + str(exc), file=sys.stderr)
        sys.exit(2)
