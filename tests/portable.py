"""Build and inspect a fresh PE or Mach-O without executing it, including cross-builds."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile


def run(*cmd, fail=False):
    proc = subprocess.run([str(x) for x in cmd], capture_output=True, encoding="utf-8", errors="replace")
    if (proc.returncode != 0) != fail:
        raise RuntimeError(f"{cmd} returned {proc.returncode}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def test_keys(root, windows):
    from cryptography.hazmat.primitives import hashes, serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
    from cryptography import x509
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

    pem = ser.Encoding.PEM
    key = ed25519.Ed25519PrivateKey.generate()
    (root/"ed.pem").write_bytes(key.private_bytes(pem, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
    pub = key.public_key()
    (root/"ed.pub").write_bytes(pub.public_bytes(pem, ser.PublicFormat.SubjectPublicKeyInfo))
    flags = ["-DSIGNATURE_MODE=BOTH", f"-DSIGNING_KEY={root/'ed.pem'}", f"-DPUBLIC_KEY={root/'ed.pub'}"]
    if windows:
        rsa_key = rsa.generate_private_key(65537, 2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BuildInfo test only")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (x509.CertificateBuilder().issuer_name(name).subject_name(name)
                .public_key(rsa_key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=1))
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]), False)
                .sign(rsa_key, hashes.SHA256()))
        (root/"win.key").write_bytes(rsa_key.private_bytes(pem, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
        (root/"win.crt").write_bytes(cert.public_bytes(pem))
        flags.extend([f"-DWINDOWS_CERTIFICATE_THUMBPRINT={cert.fingerprint(hashes.SHA1()).hex()}",
                      f"-DWINDOWS_CA_FILE={root/'win.crt'}", f"-DWINDOWS_CERTIFICATE={root/'win.crt'}",
                      f"-DWINDOWS_PRIVATE_KEY={root/'win.key'}"])
    return flags, pub


def test(root, args):
    src, out = root/"source", root/"build files"
    project = Path(__file__).resolve().parents[1]
    shutil.copytree(project/"cmake", src/"cmake")
    for name in ("CMakeLists.txt", "main.cpp"):
        shutil.copyfile(project/name, src/name)
    win = args.system == "Windows"
    configure = [args.cmake, "-S", src, "-B", out, "-G", args.generator, "-DCMAKE_BUILD_TYPE=Release",
                 "-DBUILD_TESTING=OFF", "-DFINGERPRINT_MODE=BOTH", f"-DPython3_EXECUTABLE={sys.executable}"]
    for flag, value in (("-A", args.platform), ("-T", args.toolset)):
        if value:
            configure.extend([flag, value])
    if args.toolchain:
        configure.append(f"-DCMAKE_TOOLCHAIN_FILE={args.toolchain}")
    elif args.cxx and not args.generator.startswith(("Visual Studio", "Xcode")):
        configure.append(f"-DCMAKE_CXX_COMPILER={args.cxx}")
    if args.make and ("Makefiles" in args.generator or "Ninja" in args.generator):
        configure.append(f"-DCMAKE_MAKE_PROGRAM={args.make}")
    if args.crypto:
        flags, pub = test_keys(root, args.native and win)
        configure.extend(flags)
    if args.bundle:
        configure.append("-DBUILD_APP_BUNDLE=ON")
    if args.native:
        configure.append("-DNATIVE_SIGNATURE=ON")
        if not win:
            configure.append("-DMACOS_IDENTITY=-")

    build = [args.cmake, "--build", out, "--config", "Release", "--target"]
    run(*configure)
    run(*build, "MyApplication")
    binary, = (p for p in out.rglob("MyApplication.exe" if win else "MyApplication") if p.is_file())
    base = binary.parents[2] if args.bundle else binary
    script = [args.cmake, f"-DBINARY={binary}", f"-DBUILDINFO_PYTHON={sys.executable}"]
    read = ["-P", src/"cmake/ReadBuildInfo.cmake"]
    verify = ["-P", src/"cmake/VerifyBuildInfo.cmake"]
    info = json.loads(run(*script, *read))
    assert info["version"] == "1.2.3" and info["build"] == 1 and info["compression"] is True
    assert info["product"] == "MyProduct" and run(*script, "-DFIELD=build", *read) == "1"
    run(*build, "MyApplication_show_build_info")
    run(*build, "MyApplication_show_integrity")
    original = binary.read_bytes()
    if win:
        assert original.startswith(b"MZ")
        fixed = original.index(bytes.fromhex("bd04effe"))
        assert struct.unpack_from("<4I", original, fixed+8) == (0x10002, 0x30001, 0x10002, 0x30000)
        assert "1.2.3.1".encode("utf-16le") in original
    elif args.bundle:
        plist = plistlib.loads((base/"Contents/Info.plist").read_bytes())
        assert plist["CFBundleShortVersionString"] == "1.2.3" and plist["CFBundleVersion"] == "1"
        assert plist["CFBundleIdentifier"] == "org.example.MyApplication"
    else:
        assert b"__info_plist" in original and b"<key>CFBundleVersion</key>" in original
    sha = Path(str(base)+".sha256")
    digest = hashlib.sha256(original).hexdigest()
    assert sha.read_text(encoding="utf-8") == digest + "  " + binary.relative_to(base.parent).as_posix() + "\n"
    run(*build, "MyApplication_verify_fingerprint")
    if args.crypto:
        pub.verify(Path(str(base)+".sig").read_bytes(), original)
        run(*build, "MyApplication_verify_signature")
    if args.native:
        assert info["buildIntegrity"]["native"] == ("AUTHENTICODE" if win else "CODESIGN")
        run(*build, "MyApplication_verify_native")
        if win:
            run(*script, "-DNATIVE_SIGNATURE=AUTHENTICODE", f"-DCA_FILE={root/'win.crt'}",
                "-DCERTIFICATE_THUMBPRINT="+"0"*40, *verify, fail=True)
    run(*build, "MyApplication_verify")
    run(*build, "MyApplication")
    assert binary.read_bytes() == original and run(*script, "-DFIELD=build", *read) == "1"
    if args.bundle and args.generator in ("Ninja", "Unix Makefiles"):
        # A configure rewrites Info.plist from its template. It must retain the
        # previously published version and must not break an existing seal.
        run(*configure)
        assert plistlib.loads((base/"Contents/Info.plist").read_bytes()) == plist
        run(*build, "MyApplication_verify")
        assert binary.read_bytes() == original
    tampered = original.replace(b"MyProduct", b"BadProduc")
    assert tampered != original
    binary.write_bytes(tampered)
    run(*script, "-DFINGERPRINT_MODE=EMBEDDED", *verify, fail=True)
    if args.crypto:
        run(*script, "-DSIGNATURE_MODE=EMBEDDED", f"-DPUBLIC_KEY={root/'ed.pub'}", *verify, fail=True)
    if args.native:
        run(*build, "MyApplication_verify_native", fail=True)
    run(*build, "MyApplication_verify", fail=True)
    assert binary.read_bytes() == tampered
    if win and not args.native:
        # Adding an apparent certificate table to an unsigned PE must not
        # create an unprotected area in the embedded signature.
        extended = bytearray(original)
        extended.extend(bytes(-len(extended) % 8))
        opt = struct.unpack_from("<I", extended, 60)[0] + 24
        dirs = opt + (96 if struct.unpack_from("<H", extended, opt)[0] == 0x10b else 112)
        struct.pack_into("<II", extended, dirs+32, len(extended), 16)
        extended.extend(struct.pack("<IHH", 16, 0x200, 2) + bytes(8))
        binary.write_bytes(extended)
        run(*script, "-DFINGERPRINT_MODE=EMBEDDED", *verify, fail=True)
    binary.write_bytes(original)
    sha.unlink()
    run(*build, "MyApplication_verify", fail=True)
    assert not sha.exists()
    run(*configure, "-DCOUNT_EVERY_BUILD=ON")
    for number in (2, 3):
        run(*build, "MyApplication")
        run(*build, "MyApplication_verify")
        assert run(*script, "-DFIELD=build", *read) == str(number)

    # Reconfigure the same signed target. Verify both the JSON and the native
    # version presentation so hidden fields cannot survive in a second place.
    for info, count, number in (("ON", "OFF", 3), ("OFF", "ON", 4), ("OFF", "OFF", 4)):
        run(*configure, f"-DENABLE_BUILD_INFO={info}", f"-DENABLE_BUILD_COUNTER={count}")
        run(*build, "MyApplication")
        run(*build, "MyApplication_verify")
        doc = json.loads(run(*script, *read))
        integrity = doc.pop("buildIntegrity")
        assert integrity["fingerprint"]["mode"] == "BOTH"
        assert ("native" in integrity) == args.native
        assert ("signature" in integrity) == args.crypto
        if count == "ON":
            assert doc.pop("build") == number
        else:
            assert "build" not in doc
        raw = binary.read_bytes()
        if info == "OFF":
            assert not doc and b"MyProduct" not in raw
        else:
            assert doc["version"] == "1.2.3" and doc["product"] == "MyProduct"
        assert (out/"elf-info/MyApplication/Release/counter.txt").read_text().strip() == str(number)
        if win:
            fixed = raw.find(bytes.fromhex("bd04effe"))
            if info == count == "OFF":
                assert fixed == -1
            else:
                assert fixed >= 0
                expected = (0x10002, 0x30000) if info == "ON" else (0, number)
                assert struct.unpack_from("<2I", raw, fixed+8) == expected
                assert ("ProductName".encode("utf-16le") in raw) == (info == "ON")
        elif args.bundle:
            plist = plistlib.loads((base/"Contents/Info.plist").read_bytes())
            assert plist["CFBundleIdentifier"] == "org.example.MyApplication"
            assert (plist.get("CFBundleShortVersionString") or "") == ("1.2.3" if info == "ON" else "")
            assert (plist.get("CFBundleVersion") or "") == (str(number) if count == "ON" else "")
        else:
            assert (b"__info_plist" in raw) == (info == "ON" or count == "ON")
            assert (b"<key>CFBundleShortVersionString</key>" in raw) == (info == "ON")
            assert (b"<key>CFBundleVersion</key>" in raw) == (count == "ON")
        assert sha.read_text(encoding="utf-8").startswith(hashlib.sha256(raw).hexdigest()+"  ")
        if args.crypto:
            pub.verify(Path(str(base)+".sig").read_bytes(), raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("cmake", "generator", "platform", "toolset", "system", "make", "toolchain", "cxx"):
        parser.add_argument("--"+arg)
    for arg in ("crypto", "bundle", "native"):
        parser.add_argument("--"+arg, action="store_true")
    with tempfile.TemporaryDirectory(prefix="buildinfo-") as temp:
        test(Path(temp), parser.parse_args())
