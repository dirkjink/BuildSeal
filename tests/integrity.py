"""Integration tests with temporary keys. Never use a developer's signing key."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as ser


def run(*args, ok=True, cwd=None, extra=None):
    env = os.environ.copy()
    for name in ("SIGNING_KEY", "BUILDSEAL_SIGNING_KEY", "ELF_SIGNING_PASSWORD_FILE",
                 "ELF_PUBLIC_KEY", "ELF_IMA_PASSWORD_FILE", "ELF_IMA_CERTIFICATE", "BUILDSEAL_SIGNING_PASSWORD_FILE", "BUILDSEAL_PUBLIC_KEY",
                 "BUILDSEAL_IMA_PASSWORD_FILE", "BUILDSEAL_IMA_CERTIFICATE"):
        env.pop(name, None)
    env.update(LC_ALL="C", SOURCE_DATE_EPOCH="1700000000")
    env.update(extra or {})
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, env=env, cwd=cwd, timeout=60)
    if (proc.returncode == 0) != ok:
        raise AssertionError(f"{args} returned {proc.returncode}\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout


def generate_keys(folder, password=None):
    folder.mkdir(exist_ok=True)
    private, public = folder / "private key.pem", folder / "public key.pem"
    key = Ed25519PrivateKey.generate()
    encryption = ser.BestAvailableEncryption(password) if password else ser.NoEncryption()
    private.write_bytes(key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, encryption))
    public.write_bytes(key.public_key().public_bytes(ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo))
    return private, public


def ima_keys(folder, password_file=None, skid="hash"):
    folder.mkdir(exist_ok=True)
    key, cert = folder / "private ima.pem", folder / "test ima.der"
    opts = ("-passout", "file:" + str(password_file)) if password_file else ("-noenc",)
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", *opts, "-keyout", key,
        "-days", "1", "-subj", "/CN=IMA test", "-addext", "basicConstraints=critical,CA:FALSE",
        "-addext", "keyUsage=critical,digitalSignature", "-addext", "subjectKeyIdentifier=" + skid,
        "-outform", "DER", "-out", cert)
    return key, cert


class Project:
    def __init__(self, args, work):
        self.work = work
        self.repo = Path(__file__).resolve().parents[1]
        self.src = work / "example"
        self.src.mkdir()
        shutil.copytree(self.repo / "cmake", self.src / "cmake")
        for name in ("main.cpp", "CMakeLists.txt"):
            shutil.copy(self.repo / name, self.src / name)
        self.verify_script = self.src / "cmake/VerifyBuildSeal.cmake"
        self.cmake = args.cmake
        self.dir = work / "build folder"
        self.app = self.dir / ("Release" if "Multi-Config" in args.generator else "") / "MyApplication"
        self.fp = self.app.with_name("MyApplication.sha256")
        self.sig = self.app.with_name("MyApplication.sig")
        self.ima_file = self.app.with_name("MyApplication.ima")
        self.evmctl = args.evmctl
        self.priv, self.pub = generate_keys(work / "keys")
        self.setup = [args.cmake, "-S", self.src, "-B", self.dir, "-G", args.generator,
                      "-DCMAKE_CXX_COMPILER=" + args.cxx, "-DCMAKE_MAKE_PROGRAM=" + args.make,
                      "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=OFF",
                      "-DPython3_EXECUTABLE=" + sys.executable,
                      "-DCMAKE_EXE_LINKER_FLAGS=-Wl,-s"]

    def configure(self, fp, sig, *options, pub=True, ok=True):
        return run(*self.setup, "-DBUILDSEAL_FINGERPRINT_MODE=" + fp, "-DBUILDSEAL_SIGNATURE_MODE=" + sig,
                   "-DBUILDSEAL_SIGNING_KEY=" + str(self.priv),
                   "-DBUILDSEAL_PUBLIC_KEY=" + (str(self.pub) if pub else ""), *options, ok=ok)

    def build(self, suffix="", **kwargs):
        return run(self.cmake, "--build", self.dir, "--config", "Release",
                   "--target", "MyApplication" + suffix, **kwargs)

    def verify(self, binary=None, ok=True, **settings):
        result = run(self.cmake, "-DBUILDSEAL_BINARY=" + str(binary or self.app),
                     *(f"-DBUILDSEAL_{k}={v}" for k, v in settings.items()), "-P", self.verify_script, ok=ok)
        return json.loads(result) if result else {}

    def metadata(self):
        return json.loads(run(self.cmake, "-DBUILDSEAL_BINARY=" + str(self.app),
                              "-P", self.src / "cmake/ReadBuildSeal.cmake"))

    def compatibility(self):
        # Existing build directory and previous command-line options.
        old_counter = self.dir / "elf-info/MyApplication/Release/counter.txt"
        old_counter.parent.mkdir(parents=True)
        old_counter.write_text("41\n")
        run(*self.setup, "-DFINGERPRINT_MODE=BOTH", "-DSIGNATURE_MODE=BOTH",
            f"-DSIGNING_KEY={self.priv}", f"-DPUBLIC_KEY={self.pub}")
        self.build()
        assert self.metadata()["build"] == 42 and "buildSeal" in self.metadata()
        self.build("_show_build_info")
        self.build("_verify")
        run(*self.setup, "-DFINGERPRINT_MODE=DETACHED")
        self.build()
        assert self.metadata()["buildSeal"]["fingerprint"]["mode"] == "DETACHED"
        self.build("_verify")

        # Old entry points retain their previous JSON key and signature domain.
        # BuildSeal and the independent OpenSSL script must verify these files.
        fixture = self.src/"CMakeLists.txt"
        for module, function in (("BuildInfo", "target_build_info"),
                                 ("ElfBuildInfo", "target_elf_build_info")):
            fixture.write_text(f'''cmake_minimum_required(VERSION 3.20)
project(Previous VERSION 1.0 LANGUAGES CXX)
include(cmake/{module}.cmake)
add_executable(MyApplication main.cpp)
{function}(MyApplication INCLUDE VERSION BUILD_NUMBER
    CUSTOM message "first;second"
    FINGERPRINT MODE BOTH
    SIGNATURE MODE BOTH PRIVATE_KEY "${{SIGNING_KEY}}" PUBLIC_KEY "${{PUBLIC_KEY}}")
''')
            run(*self.setup)
            self.build()
            doc = self.metadata()
            assert "elfIntegrity" in doc and "buildSeal" not in doc
            assert doc["message"] == "first;second"
            self.build("_verify")
            self.verify(PUBLIC_KEY=self.pub, FINGERPRINT_MODE="BOTH", SIGNATURE_MODE="BOTH")
            run("bash", self.repo / "check-embedded.sh", "all", self.app, self.pub)
            run(self.cmake, f"-DBINARY={self.app}", f"-DPUBLIC_KEY={self.pub}",
                "-P", self.src/f"cmake/Verify{module}.cmake")
            assert json.loads(run(self.cmake, f"-DBINARY={self.app}",
                                  "-P", self.src/f"cmake/Read{module}.cmake")) == doc

    def combination(self, fp, sig):
        self.configure(fp, sig)
        self.build()
        binary = self.app.read_bytes()
        assert b"private key.pem" not in binary and b"PRIVATE KEY" not in binary
        self.build("_verify")
        self.build("_show_integrity")
        self.build()
        assert binary == self.app.read_bytes()
        assert self.fp.exists() == (fp in ("DETACHED", "BOTH"))
        assert self.sig.exists() == (sig in ("DETACHED", "BOTH"))
        meta = self.metadata()
        assert meta["build"] == 1
        spec = meta["buildSeal"]
        full = hashlib.sha256(binary).hexdigest()
        report = self.verify(**({"PUBLIC_KEY": self.pub} if sig != "OFF" else {}))
        assert report["result"] == "PASSED" and report["fileSha256"] == full
        if fp != "OFF":
            assert report["fingerprint"]["status"] == "MATCH"
            self.build("_verify_fingerprint")
            if self.fp.exists():
                run("sha256sum", "--check", self.fp.name, cwd=self.fp.parent)
                assert self.fp.read_text().split()[0] == full
            if fp in ("EMBEDDED", "BOTH"):
                stored = spec["fingerprint"]["hex"].encode()
                assert binary.count(stored) == 1
                assert hashlib.sha256(binary.replace(stored, b"0"*64)).hexdigest() == stored.decode()
        if sig != "OFF":
            assert report["signature"]["status"] == "VALID"
            self.build("_verify_signature")
            assert spec["signature"]["keyId"] == "release-key-2026"
            if self.sig.exists():
                run("openssl", "pkeyutl", "-verify", "-pubin", "-rawin", "-inkey", self.pub,
                    "-in", self.app, "-sigfile", self.sig)
            if sig in ("EMBEDDED", "BOTH"):
                stored = spec["signature"]["hex"].encode()
                normalized = binary.replace(stored, b"0"*128)
                if fp in ("EMBEDDED", "BOTH"):
                    normalized = normalized.replace(spec["fingerprint"]["hex"].encode(), b"0"*64)
                message = self.work / "message"
                signature = self.work / "signature"
                message.write_bytes(b"ELF-BuildSeal-Ed25519-v1\x00" + normalized)
                signature.write_bytes(bytes.fromhex(stored.decode()))
                run("openssl", "pkeyutl", "-verify", "-pubin", "-rawin", "-inkey", self.pub,
                    "-in", message, "-sigfile", signature)

        # Repeat every fingerprint/signature combination without build data.
        self.configure(fp, sig, "-DBUILDSEAL_ENABLE_BUILD_INFO=OFF", "-DBUILDSEAL_ENABLE_BUILD_COUNTER=OFF",
                       "-DBUILDSEAL_COUNT_EVERY_BUILD=ON")
        self.build()
        assert set(self.metadata()) == {"buildSeal"}
        self.build("_verify")
        assert self.fp.exists() == (fp in ("DETACHED", "BOTH"))
        assert self.sig.exists() == (sig in ("DETACHED", "BOTH"))
        assert (self.dir/"buildseal/MyApplication/Release/counter.txt").read_text().strip() == "1"

    def controls(self):
        key, cert = ima_keys(self.work / "ima")
        state = self.dir/"buildseal/MyApplication/Release"
        counter = state/"counter.txt"
        options = ["-DBUILDSEAL_COUNT_EVERY_BUILD=ON", "-DBUILDSEAL_NATIVE_SIGNATURE=ON",
                   f"-DBUILDSEAL_IMA_PRIVATE_KEY={key}", f"-DBUILDSEAL_IMA_CERTIFICATE={cert}"]
        for info, count, number in (("OFF", "OFF", 0), ("OFF", "ON", 1), ("ON", "OFF", 1),
                                    ("ON", "ON", 2), ("OFF", "OFF", 2)):
            self.configure("BOTH", "BOTH", *options, f"-DBUILDSEAL_ENABLE_BUILD_INFO={info}",
                           f"-DBUILDSEAL_ENABLE_BUILD_COUNTER={count}")
            self.build()
            doc = self.metadata()
            assert set(doc.pop("buildSeal")) == {"format", "fingerprint", "signature", "ima"}
            if count == "ON":
                assert doc.pop("build") == number
            else:
                assert "build" not in doc
            if info == "OFF":
                assert doc == {} and b"MyProduct" not in self.app.read_bytes()
            else:
                assert doc["version"] == "1.2.3" and doc["edition"] == "Community"
            self.build("_verify")
            self.build("_verify_native")
            run("bash", self.repo/"check-embedded.sh", "all", self.app, self.pub)
            if count == "OFF":
                stamp = self.app.stat().st_mtime_ns
                self.build()
                assert self.app.stat().st_mtime_ns == stamp
            if number:
                assert counter.read_text().strip() == str(number)
            else:
                assert not any((state/name).exists() for name in ("counter.txt", "counter.lock", "build_number.hpp"))

        # Even with no application metadata, the configured integrity fields
        # remain protected. A verifier must not rebuild the damaged artifact.
        original = self.app.read_bytes()
        damaged = original.replace(b"release-key-2026", b"release-key-2027")
        assert damaged != original
        self.app.write_bytes(damaged)
        for target in ("_verify_fingerprint", "_verify_signature", "_verify_native", "_verify"):
            self.build(target, ok=False)
        assert self.app.read_bytes() == damaged
        self.app.write_bytes(original)

        # The same build tree must support native signing alone and finally
        # a clean transition back to an ordinary binary without any note.
        self.configure("OFF", "OFF", *options)
        self.build()
        assert set(self.metadata()["buildSeal"]) == {"format", "ima"}
        self.build("_verify")
        assert self.ima_file.exists() and not self.fp.exists() and not self.sig.exists()
        self.configure("OFF", "OFF", "-DBUILDSEAL_NATIVE_SIGNATURE=OFF", "-DBUILDSEAL_IMA_MODE=OFF")
        self.build()
        assert ".note.package" not in run("readelf", "-SW", self.app)
        assert not self.ima_file.exists() and counter.read_text().strip() == "2"

    def tamper(self):
        self.configure("BOTH", "BOTH", "-DBUILDSEAL_COUNT_EVERY_BUILD=ON")
        self.build()
        original = self.app.read_bytes()
        fp = self.fp.read_bytes()
        sig = self.sig.read_bytes()
        trusted = hashlib.sha256(original).hexdigest()
        assert self.verify(EXPECTED_SHA256=trusted)["reference"] == "MATCH"
        damaged = original.replace(b'"apiVersion":3', b'"apiVersion":4')
        assert damaged != original
        self.app.write_bytes(damaged)
        for target in ("_verify", "_verify_signature", "_verify_fingerprint"):
            self.build(target, ok=False)
        assert self.app.read_bytes() == damaged and self.sig.read_bytes() == sig
        # Even if an attacker recomputes BOTH hashes, the signature must still fail.
        inner = self.metadata()["buildSeal"]["fingerprint"]["hex"].encode()
        fixed = hashlib.sha256(damaged.replace(inner, b"0"*64)).hexdigest().encode()
        forgery = damaged.replace(inner, fixed)
        self.app.write_bytes(forgery)
        self.fp.write_text(hashlib.sha256(forgery).hexdigest() + "  MyApplication\n")
        self.build("_verify_fingerprint")
        self.build("_verify_signature", ok=False)
        self.verify(ok=False, EXPECTED_SHA256=trusted)
        self.app.write_bytes(original)
        self.fp.write_bytes(fp)
        for field in ("fingerprint", "signature"):
            old = self.metadata()["buildSeal"][field]["hex"].encode()
            new = (b"a" if old[:1] != b"a" else b"b") + old[1:]
            self.app.write_bytes(original.replace(old, new))
            for mode in ("FINGERPRINT_MODE", "SIGNATURE_MODE"):
                self.verify(ok=False, **{mode: "EMBEDDED"}, **({"PUBLIC_KEY": self.pub}
                            if mode == "SIGNATURE_MODE" else {}))
            self.app.write_bytes(original)
        self.app.write_bytes(original + b"appended")
        self.build("_verify", ok=False)
        self.app.write_bytes(original[:80])
        self.build("_verify", ok=False)
        self.app.write_bytes(original)
        for file, body, target in ((self.fp, fp, "_verify_fingerprint"), (self.sig, sig, "_verify_signature")):
            file.unlink()
            self.build(target, ok=False)
            file.write_bytes(b"bad")
            self.build(target, ok=False)
            file.write_bytes(body)
        self.build("_verify")
        assert self.metadata()["build"] == 1
        self.build()
        assert self.metadata()["build"] == 2
        self.build("_verify")

    def keys(self):
        password = os.urandom(18).hex().encode()
        self.priv, self.pub = generate_keys(self.work / "encrypted", password)
        password_file = self.work / "secret"
        password_file.write_bytes(password + b"\n")
        env = {"BUILDSEAL_SIGNING_PASSWORD_FILE": str(password_file)}
        self.configure("EMBEDDED", "EMBEDDED", pub=False)
        self.build(ok=False)
        self.build(extra=env)
        assert password not in self.app.read_bytes()
        assert "NOT_VERIFIED" in self.build("_show_integrity")
        self.build("_verify_fingerprint")
        self.build("_verify_signature", ok=False)
        self.build("_verify_signature", extra={"BUILDSEAL_PUBLIC_KEY": str(self.pub)})
        _, wrong = generate_keys(self.work / "wrong")
        self.verify(PUBLIC_KEY=wrong, ok=False)
        self.verify(PUBLIC_KEY=self.pub)
        self.configure("EMBEDDED", "EMBEDDED", "-DBUILDSEAL_PUBLIC_KEY=" + str(wrong))
        self.build(ok=False, extra=env)
        self.configure("EMBEDDED", "EMBEDDED")
        self.build(extra=env)
        self.build("_verify")
        old_pub = self.work / "old.pub"
        shutil.copyfile(self.pub, old_pub)
        generate_keys(self.work / "encrypted", password)
        self.build(extra=env)
        self.verify(PUBLIC_KEY=old_pub, ok=False)
        self.build("_verify")

    def pid(self):
        (self.src / "main.cpp").write_text("#include <unistd.h>\nint main(){sleep(30);}\n")
        self.configure("BOTH", "BOTH")
        self.build()
        service = self.work / "service"
        shutil.copy2(self.app, service)
        process = subprocess.Popen([service])
        try:
            running = Path(f"/proc/{process.pid}/exe")
            reference = hashlib.sha256(self.app.read_bytes()).hexdigest()
            replacement = self.work / "replacement"
            shutil.copy2(self.app, replacement)
            replacement.write_bytes(replacement.read_bytes()+b"changed")
            replacement.replace(service)
            self.verify(service, ok=False, EXPECTED_SHA256=reference)
            self.verify(running, EXPECTED_SHA256=reference)
            self.verify(running, PUBLIC_KEY=self.pub, FINGERPRINT_MODE="EMBEDDED", SIGNATURE_MODE="EMBEDDED")
            self.verify(running, PUBLIC_KEY=self.pub, FINGERPRINT_MODE="BOTH", SIGNATURE_MODE="BOTH",
                        SIGNATURE_FILE=self.sig, FINGERPRINT_FILE=self.fp)
        finally:
            process.terminate()
            process.wait(timeout=5)

    def errors(self):
        self.configure("INVALID", "OFF", ok=False)
        self.configure("OFF", "BAD", ok=False)
        self.configure("OFF", "BOTH", "-DBUILDSEAL_SIGNING_KEY=", ok=False)
        self.configure("OFF", "EMBEDDED", "-DBUILDSEAL_SIGNING_KEY=/missing/ed25519.pem", ok=False)
        self.configure("EMBEDDED", "OFF")
        self.build()
        self.verify(SIGNATURE_MODE="EMBEDDED", PUBLIC_KEY=self.pub, ok=False)
        self.verify(PUBLIC_KEY=self.pub, ok=False)
        self.verify(FINGERPRINT_MODE="BOTH", ok=False)
        self.verify(EXPECTED_SHA256="xyz", ok=False)
        self.verify(FINGERPRINT_MODE="EMBEDDED")

    def switch(self):
        self.configure("BOTH", "BOTH")
        self.build()
        assert self.fp.is_file() and self.sig.is_file()
        self.configure("EMBEDDED", "OFF")
        self.build()
        self.build("_verify")
        assert not self.fp.exists() and not self.sig.exists()
        self.configure("DETACHED", "DETACHED")
        self.build()
        assert self.fp.is_file() and self.sig.is_file()
        self.fp.write_text("Manuell abgelegte Referenz")
        self.configure("OFF", "OFF")
        self.build()
        assert "buildSeal" not in self.metadata()
        assert not self.sig.exists() and self.fp.read_text() == "Manuell abgelegte Referenz"

    def ima_setup(self, key, cert, mode="DETACHED", others="OFF", ok=True):
        return self.configure(others, others, "-DBUILDSEAL_IMA_MODE=" + mode, "-DBUILDSEAL_IMA_PRIVATE_KEY=" + str(key),
                              "-DBUILDSEAL_IMA_CERTIFICATE=" + str(cert), ok=ok)

    def apply(self, cert, binary, ok=True):
        return run(self.cmake, "-DBUILDSEAL_BINARY=" + str(binary), "-DBUILDSEAL_IMA_CERTIFICATE=" + str(cert),
                   "-DBUILDSEAL_IMA_FILE=" + str(self.ima_file), "-P", self.src / "cmake/ApplyImaSignature.cmake",
                   ok=ok)

    def ima(self):
        key, cert = ima_keys(self.work / "ima")
        self.ima_setup(key, cert, others="BOTH")
        self.build()
        original = self.app.read_bytes()
        signature = self.ima_file.read_bytes()
        assert b"PRIVATE KEY" not in original and str(key).encode() not in original
        assert self.metadata()["buildSeal"]["ima"] == {
            "algorithm": "RSA_SHA256", "mode": "DETACHED", "version": 2}
        assert len(signature) == 265 and signature[:3] == bytes.fromhex("030204")
        assert int.from_bytes(signature[7:9], "big") == len(signature) - 9
        sk = run("openssl", "x509", "-in", cert, "-inform", "DER", "-noout", "-ext",
                 "subjectKeyIdentifier").splitlines()[-1].strip()
        assert signature[3:7] == bytes.fromhex(sk.replace(":", ""))[-4:]
        pem, raw = self.work / "ima.pub", self.work / "ima.bin"
        pem.write_text(run("openssl", "x509", "-in", cert, "-inform", "DER", "-pubkey", "-noout"))
        raw.write_bytes(signature[9:])
        run("openssl", "dgst", "-sha256", "-verify", pem, "-signature", raw, self.app)
        run("bash", self.repo / "check-embedded.sh", "all", self.app, self.pub)
        for target in ("_verify", "_verify_ima", "_verify_signature", "_verify_fingerprint"):
            self.build(target)
        assert '"ima"' in self.build("_show_integrity")
        self.verify(IMA_MODE="DETACHED", ok=False)
        # An untrusted user attribute must never satisfy a security.ima request.
        os.setxattr(self.app, "user.ima", signature)
        self.verify(IMA_MODE="XATTR", IMA_CERTIFICATE=cert, ok=False)
        os.removexattr(self.app, "user.ima")
        self.verify(IMA_MODE="BOTH", IMA_CERTIFICATE=cert, ok=False)
        self.verify(IMA_MODE="XATTR", IMA_FILE=self.ima_file, IMA_CERTIFICATE=cert, ok=False)
        for i in (0, 1, 2, 3, 7, 8, len(signature) - 1):
            bad = bytearray(signature)
            bad[i] ^= 1
            self.ima_file.write_bytes(bad)
            self.build("_verify_ima", ok=False)
        self.ima_file.write_bytes(signature + b"x")
        self.build("_verify", ok=False)
        self.ima_file.unlink()
        self.build("_verify", ok=False)
        self.build("_verify_signature")
        assert not self.ima_file.exists()
        self.ima_file.write_bytes(signature)
        self.app.write_bytes(original + b"x")
        self.build("_verify_ima", ok=False)
        self.apply(cert, self.app, ok=False)
        assert self.app.read_bytes() == original + b"x"
        self.app.write_bytes(original)
        assert self.metadata()["build"] == 1
        self.build("_verify")
        self.configure("BOTH", "BOTH", "-DBUILDSEAL_IMA_MODE=OFF")
        self.build()
        assert not self.ima_file.exists() and self.sig.exists() and self.fp.exists()
        assert "ima" not in self.metadata()["buildSeal"]
        self.verify(IMA_CERTIFICATE=cert, ok=False)

    def ima_keys(self):
        password = self.work / "secret"
        password.write_text(os.urandom(16).hex() + "\n")
        env = {"BUILDSEAL_IMA_PASSWORD_FILE": str(password)}
        key, cert = ima_keys(self.work / "encrypted ima", password)
        other, wrong = ima_keys(self.work / "other")
        _, missing_skid = ima_keys(self.work / "no skid", skid="none")
        self.ima_setup("", cert, ok=False)
        self.ima_setup(key, "", ok=False)
        self.ima_setup(key, missing_skid, ok=False)
        self.ima_setup(key, self.pub, ok=False)
        self.ima_setup(key, cert, mode="EMBEDDED", ok=False)
        self.ima_setup(other, cert)
        self.build(ok=False)
        self.ima_setup(key, cert)
        self.build(ok=False)
        self.build(extra=env)
        self.build("_verify_ima")
        assert password.read_bytes().strip() not in self.app.read_bytes()
        self.verify(IMA_CERTIFICATE=wrong, ok=False)
        pem = self.work / "ima.pem"
        run("openssl", "x509", "-in", cert, "-inform", "DER", "-out", pem)
        report = self.verify(IMA_CERTIFICATE=pem)
        assert report["ima"]["detached"]["status"] == "VALID"
        key.unlink()
        self.build("_verify")
        self.ima_setup(other, wrong)
        self.build()
        self.verify(IMA_CERTIFICATE=cert, ok=False)
        self.verify(IMA_CERTIFICATE=wrong)
        self.ima_file.write_bytes(b"foreign")
        self.configure("OFF", "OFF", "-DBUILDSEAL_IMA_MODE=OFF")
        self.build()
        assert self.ima_file.read_bytes() == b"foreign"

    def ima_xattr(self):
        # Keep this test unprivileged. Only this temporary copy maps the namespace.
        program = self.src / "cmake/buildseal.py"
        code = program.read_text()
        assert code.count('IMA_ATTR = "security.ima"') == 1
        program.write_text(code.replace('IMA_ATTR = "security.ima"', 'IMA_ATTR = "user.ima"'))
        key, cert = ima_keys(self.work / "ima")
        self.ima_setup(key, cert, mode="BOTH", others="BOTH")
        self.build()
        self.build("_verify")
        assert os.getxattr(self.app, "user.ima") == self.ima_file.read_bytes()
        os.removexattr(self.app, "user.ima")
        self.build("_verify_ima", ok=False)
        self.verify(IMA_MODE="DETACHED", IMA_CERTIFICATE=cert)
        self.apply(cert, self.app)
        self.build("_verify")
        self.ima_file.unlink()
        self.build("_verify", ok=False)
        self.ima_setup(key, cert, mode="XATTR")
        self.build()
        assert not self.ima_file.exists()
        self.build("_verify_ima")
        self.ima_setup(key, cert)
        self.build()
        installed = self.work / "installed"
        shutil.copyfile(self.app, installed)
        link = self.work / "link"
        link.symlink_to(installed)
        self.apply(cert, link, ok=False)
        self.apply(cert, installed)
        report = self.verify(installed, IMA_MODE="XATTR", IMA_CERTIFICATE=cert)
        assert report["ima"]["mode"] == "DETACHED" and report["ima"]["checkedMode"] == "XATTR"
        self.verify(installed, IMA_MODE="BOTH", IMA_FILE=self.ima_file, IMA_CERTIFICATE=cert)
        os.setxattr(installed, "user.ima", b"invalid")
        self.verify(installed, IMA_MODE="XATTR", IMA_CERTIFICATE=cert, ok=False)
        self.ima_file.write_bytes(b"bad")
        self.apply(cert, installed, ok=False)
        assert os.getxattr(installed, "user.ima") == b"invalid"

    def ima_evmctl(self):
        key, cert = ima_keys(self.work / "ima")
        self.ima_setup(key, cert, others="BOTH")
        self.build()
        # The tool insists on <file>.sig. Preserve the real Ed25519 sidecar.
        app = self.work / "sample"
        shutil.copyfile(self.app, app)
        sig = self.work / "sample.sig"
        shutil.copyfile(self.ima_file, sig)
        # evmctl 1.5 splits its public-key list on whitespace, even within paths.
        shutil.copyfile(cert, self.work / "ima.der")
        run(self.evmctl, "ima_verify", "-f", "--key", "ima.der", app, cwd=self.work)
        run(self.evmctl, "ima_setxattr", "--xattr-user", "--sigfile", self.ima_file, app)
        run(self.evmctl, "ima_verify", "--xattr-user", "--key", "ima.der", app, cwd=self.work)
        sig.unlink()
        run(self.evmctl, "ima_sign", "-n", "-f", "--hashalgo", "sha256",
            "--key", key, "--keyid-from-cert", cert, app)
        assert sig.read_bytes() == self.ima_file.read_bytes()
        app.write_bytes(app.read_bytes() + b"x")
        run(self.evmctl, "ima_verify", "-f", "--key", "ima.der", app, cwd=self.work, ok=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--evmctl")
    for name in ("case", "cmake", "generator", "cxx", "make"):
        parser.add_argument("--"+name, required=True)
    options = parser.parse_args()
    if not __debug__:
        raise SystemExit("Tests require Python assertions.")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="elf test ") as folder:
        project = Project(options, Path(folder))
        if options.case.startswith("modes_"):
            _, fp, sig = options.case.split("_")
            project.combination(fp, sig)
        else:
            getattr(project, options.case)()
