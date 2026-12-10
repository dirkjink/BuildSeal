"""Native code signing. No signing operation is reachable from a verification target."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def options(parser):
    parser.add_argument("--native", choices=("CODESIGN", "AUTHENTICODE"))
    parser.add_argument("--identity")
    parser.add_argument("--bundle", action="store_true")
    parser.add_argument("--runtime", action="store_true")
    parser.add_argument("--entitlements")
    parser.add_argument("--notarize", action="store_true")
    parser.add_argument("--notary-profile")
    parser.add_argument("--timestamp-url")
    parser.add_argument("--sign-tool")
    parser.add_argument("--win-cert")
    parser.add_argument("--win-key")
    parser.add_argument("--win-ca")


def run(*cmd, env=None, json_output=False):
    # Tools are selected by the build configuration, never by binary contents.
    result = subprocess.run([str(x) for x in cmd], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    log = result.stdout.decode("utf-8", "replace").strip()
    if result.returncode or not json_output:
        log = (log + "\n" + result.stderr.decode("utf-8", "replace")).strip()
    if result.returncode:
        raise ValueError(f"{Path(cmd[0]).name} fehlgeschlagen ({result.returncode}): {log}")
    return log


def mac_target(args):
    if sys.platform != "darwin":
        raise ValueError("Apple codesign und die Notarisierung erfordern einen macOS-Host.")
    if args.bundle:
        p = args.binary
        if p.parent.name != "MacOS" or p.parent.parent.name != "Contents":
            raise ValueError("Kein App-Bundle mit Contents/MacOS.")
        return p.parents[2]
    return args.binary


def notarize(args, target):
    if not args.notary_profile or args.identity == "-" or not args.runtime:
        raise ValueError("Notarisierung benötigt Developer ID, Hardened Runtime und Keychain-Profil.")
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory)/"submit.zip"
        run("/usr/bin/ditto", "-c", "-k", "--keepParent", target, archive)
        result = json.loads(run("/usr/bin/xcrun", "notarytool", "submit", archive,
                                "--keychain-profile", args.notary_profile,
                                "--wait", "--output-format", "json", json_output=True))
        if result.get("status") != "Accepted":
            raise ValueError(f"Apple-Notarisierung abgelehnt: {result.get('status')} {result.get('id')}")
    if args.bundle:
        run("/usr/bin/xcrun", "stapler", "staple", target)
        run("/usr/bin/xcrun", "stapler", "validate", target)


def windows_password_file():
    return os.environ.get("BUILDSEAL_WIN_PASSWORD_FILE", os.environ.get("BUILDINFO_WIN_PASSWORD_FILE"))


def windows_tool(args):
    if args.sign_tool:
        return args.sign_tool
    found = shutil.which("signtool.exe")
    if not found:
        raise ValueError("SignTool fehlt. Windows SDK einrichten oder BUILDSEAL_SIGNTOOL angeben.")
    return found


def check_windows(args):
    if not re.fullmatch(r"[0-9a-fA-F]{40}", args.identity or ""):
        raise ValueError("AUTHENTICODE benötigt den 40-stelligen Zertifikat-Fingerabdruck.")
    if args.timestamp_url and not re.match(r"^https?://[^\s]+$", args.timestamp_url):
        raise ValueError("Ungültige Zeitstempel-URL.")


def verify(args, scheme):
    if scheme == "CODESIGN":
        target = mac_target(args)
        cmd = ["/usr/bin/codesign", "--verify", "--strict", "--all-architectures", "--verbose=2"]
        # Evaluate the identity requirement in every architecture. A display
        # name on a self-signed certificate alone is not proof of origin.
        if args.identity != "-":
            if args.identity and re.fullmatch("[a-fA-F0-9]{40}", args.identity):
                rule = f'certificate leaf = H"{args.identity}"'
            else:
                rule = "anchor apple generic"
                if args.identity:
                    cn = args.identity.replace("\\", "\\\\").replace('"', '\\"')
                    rule += f' and certificate leaf[subject.CN] = "{cn}"'
            cmd.append("-R=" + rule)
        run(*cmd, target)
        details = run("/usr/bin/codesign", "-d", "--verbose=4", target)
        if args.identity == "-":
            if "Signature=adhoc" not in details:
                raise ValueError("Erwartete Ad-hoc-Signatur fehlt.")
        elif "Signature=adhoc" in details:
            raise ValueError("Eine Ad-hoc-Signatur belegt keine Entwickleridentität.")
        if args.runtime and not re.search(r"flags=0x[0-9a-fA-F]+\([^)]*\bruntime\b", details):
            raise ValueError("Hardened Runtime fehlt.")
    elif args.win_ca:
        check_windows(args)
        run("osslsigncode", "verify", "-CAfile", args.win_ca,
            "-require-leaf-hash", "sha1:"+args.identity, "-in", args.binary)
    else:
        run(windows_tool(args), "verify", "/pa", "/v", args.binary)
        if args.identity:
            check_windows(args)
            # Keep inputs out of the PowerShell source code.
            env = dict(os.environ, BI_EXE=str(args.binary), BI_THUMB=args.identity)
            shell = Path(os.environ.get("SystemRoot", r"C:\Windows"))/"System32/WindowsPowerShell/v1.0/powershell.exe"
            run(shell, "-NoProfile", "-NonInteractive", "-Command",
                "$ErrorActionPreference='Stop'; $s=Get-AuthenticodeSignature -LiteralPath $env:BI_EXE; "
                "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Thumbprint -ne $env:BI_THUMB) { exit 1 }",
                env=env)


def sign(args):
    if not args.identity:
        raise ValueError("Eine native Signatur erfordert eine explizite Identität.")
    if args.native == "CODESIGN":
        target = mac_target(args)
        cmd = ["/usr/bin/codesign", "--force", "--sign", args.identity,
               "--timestamp=none" if args.identity == "-" else "--timestamp"]
        if args.runtime:
            cmd.extend(["--options", "runtime"])
        if args.entitlements:
            cmd.extend(["--entitlements", args.entitlements])
        run(*cmd, target)
        verify(args, args.native)
        if args.notarize:
            notarize(args, target)
            verify(args, args.native)
        return
    check_windows(args)
    if args.win_ca:
        if not (args.win_cert and args.win_key):
            raise ValueError("Für osslsigncode fehlen Zertifikat und Schlüssel.")
        with tempfile.TemporaryDirectory(dir=args.binary.parent) as folder:
            output = Path(folder)/"signed.exe"
            cmd = ["osslsigncode", "sign", "-h", "sha256", "-certs", args.win_cert, "-key", args.win_key]
            password_file = windows_password_file()
            if password_file:
                cmd.extend(["-readpass", password_file])
            if args.timestamp_url:
                cmd.extend(["-ts", args.timestamp_url])
            run(*cmd, "-in", args.binary, "-out", output)
            shutil.copymode(args.binary, output)
            os.replace(output, args.binary)
    else:
        cmd = [windows_tool(args), "sign", "/fd", "SHA256", "/sha1", args.identity]
        if args.timestamp_url:
            cmd.extend(["/tr", args.timestamp_url, "/td", "SHA256"])
        run(*cmd, args.binary)
    verify(args, args.native)
