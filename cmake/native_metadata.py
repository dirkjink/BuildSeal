"""Build host step for PE resources and Mach-O property lists."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys


def version_fields(version, build):
    if not re.fullmatch(r"\d+(?:\.\d+){0,3}", version):
        raise ValueError("Native Version muss aus ein bis vier Zahlen bestehen.")
    product = list(map(int, version.split(".")))
    product.extend([0] * (4 - len(product)))
    if max(product) > 65535:
        raise ValueError("Ein Teil der Windows-Version überschreitet 65535.")
    file_version = product.copy()
    if build is not None:
        if not 0 <= build <= 65535:
            raise ValueError("Windows FILEVERSION erfordert eine Build-Nummer zwischen 0 und 65535.")
        file_version[3] = build
    return file_version, product


def resource(args, info):
    def rc_string(value):
        if any(ord(c) < 32 for c in value):
            raise ValueError("Ungültiger Text in Windows-Ressource.")
        return '"' + value.replace("\\", "\\\\").replace('"', '""') + '\\0"'

    rc = ['#pragma code_page(65001)', 'LANGUAGE 0, 0', '47001 RCDATA "build-info.json"']
    if "version" in info or "build" in info:
        fv, pv = version_fields(str(info.get("version", "0")), info.get("build"))
        strings = {"FileVersion": ".".join(map(str, fv))}
        if args.project:
            strings.update(OriginalFilename=args.name, ProductVersion=str(info.get("version", "0")),
                           ProductName=args.project)
        rc.extend(["1 VERSIONINFO", "FILEVERSION " + ",".join(map(str, fv)),
                   "PRODUCTVERSION " + ",".join(map(str, pv)), "FILEFLAGSMASK 0x3fL",
                   "FILEFLAGS 0", "FILEOS 0x40004L", "FILETYPE " + ("2" if args.dll else "1"),
                   'BEGIN', 'BLOCK "StringFileInfo"', 'BEGIN', 'BLOCK "040904B0"', 'BEGIN'])
        rc.extend(f'VALUE "{k}", {rc_string(v)}' for k, v in strings.items())
        rc.extend(['END', 'END', 'BLOCK "VarFileInfo"', 'BEGIN',
                   'VALUE "Translation", 0x0409, 1200', 'END', 'END'])
    (args.dir/"build-info.rc").write_text("\n".join(rc)+"\n", encoding="utf-8")
    if args.windres:
        cmd = [args.rc, "--codepage=65001", "-i", "build-info.rc", "-O", "coff", "-o", "build-info.obj"]
    else:
        cmd = [args.rc, "/nologo", "/c", "65001", "/fo", "build-info.res", "build-info.rc"]
    subprocess.run(cmd, cwd=args.dir, check=True)


def plist(args, info):
    dest = args.bundle / "Contents/Info.plist" if args.bundle else args.dir/"build-info.plist"
    previous = b""
    if args.bundle:
        previous = dest.read_bytes()
        values = plistlib.loads(previous)
    else:
        values = {"CFBundleExecutable": args.name, "CFBundleName": args.project} if args.project else {}
    updates = {}
    if "version" in info:
        updates["CFBundleShortVersionString"] = str(info["version"])
    if "build" in info:
        updates["CFBundleVersion"] = str(info["build"])
    values.update(updates)
    # Keep CMake's XML formatting so an unchanged configure does not invalidate
    # a signed bundle. Fall back to a full plist write for nonstandard templates.
    raw = previous
    if previous and not previous.startswith(b"bplist"):
        for key, value in updates.items():
            pattern = rb"(<key>" + key.encode() + rb"</key>\s*<string>)[^<]*(</string>)"
            raw = re.sub(pattern, lambda m: m[1] + value.encode("ascii") + m[2], raw, count=1)
    if not raw or plistlib.loads(raw) != values:
        fmt = plistlib.FMT_BINARY if previous.startswith(b"bplist") else plistlib.FMT_XML
        raw = plistlib.dumps(values, fmt=fmt, sort_keys=False)
    if not dest.exists() or dest.read_bytes() != raw:
        temp = dest.with_suffix(".plist.buildinfo-tmp")
        temp.write_bytes(raw)
        os.replace(temp, dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--fields", required=True)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--rc")
    parser.add_argument("--windres", action="store_true")
    parser.add_argument("--dll", action="store_true")
    args = parser.parse_args()
    info = json.loads((args.dir/"build-info.json").read_bytes())
    # A CUSTOM field named "version" is not necessarily a numeric version.
    info = {k: info[k] for k in args.fields.split(",") if k in info}
    if args.rc:
        resource(args, info)
    else:
        plist(args, info)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Build-Metadaten: {exc}")
