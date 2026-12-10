"""Bounded PE and Mach-O readers. Only designated resources contain metadata."""
import hashlib
import struct


def check(ok, message):
    if not ok:
        raise ValueError(message)


def u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


class PE:
    kind = "PE"

    def __init__(self, data):
        coff = u32(data, 60)
        check(coff >= 64 and data[coff:coff+4] == b"PE\0\0", "Ungültiger PE-Header.")
        n, opt_size = struct.unpack_from("<H12xH", data, coff + 6)
        opt = coff + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        check(magic in (0x10b, 0x20b), "PE32 oder PE32+ erforderlich.")
        dirs = opt + (96 if magic == 0x10b else 112)
        sections = opt + opt_size
        check(u32(data, dirs-4) >= 5 and dirs + 40 <= sections and
              0 < n <= 96 and sections + 40*n <= len(data), "PE-Verzeichnisse beschädigt.")
        self.checksum, self.security = opt + 64, dirs + 32
        res_rva, res_size = struct.unpack_from("<II", data, dirs+16)
        cert, length = struct.unpack_from("<II", data, self.security)
        self.end = cert or len(data)
        if cert or length:
            check(cert > 0 and cert % 8 == 0 and length >= 8 and cert+length == len(data),
                  "Ungültige PE-Zertifikatstabelle.")
            p = cert
            while p < len(data):
                size, version, typ = struct.unpack_from("<IHH", data, p)
                check(size > 8 and version == 0x200 and typ == 2, "Ungültiges WIN_CERTIFICATE.")
                p += (size + 7) & ~7
            check(p == len(data), "Falsche Zertifikatlänge.")
        spans = []
        for i in range(n):
            va, size, ptr = struct.unpack_from("<III", data, sections + i*40 + 12)
            if size:
                check(sections + 40*n <= ptr and ptr + size <= self.end, "Ungültige PE-Sektion.")
                spans.append((va, size, ptr))

        def locate(rva, size):
            hits = [ptr + rva - va for va, length, ptr in spans
                    if va <= rva and rva + size <= va + length]
            check(len(hits) == 1 and size > 0, "Ungültige PE-Ressourcenadresse.")
            return hits[0]

        root = locate(res_rva, res_size)

        def resource(node, ident, directory):
            check(node + 16 <= res_size, "Ressourcenverzeichnis abgeschnitten.")
            count = sum(struct.unpack_from("<HH", data, root+node+12))
            check(node + 16 + 8*count <= res_size, "Ressourceneinträge abgeschnitten.")
            values = []
            for i in range(count):
                key, dest = struct.unpack_from("<II", data, root+node+16+i*8)
                if key == ident or ident is None:
                    check(bool(dest >> 31) == directory, "Ungültige PE-Ressourcenstruktur.")
                    values.append(dest & 0x7fffffff)
            check(len(values) == 1, "Eindeutige RCDATA-Ressource 47001 fehlt.")
            return values[0]

        # RT_RCDATA -> private numeric ID -> single language -> data entry.
        node = resource(resource(resource(0, 10, True), 47001, True), None, False)
        check(node + 16 <= res_size, "PE-Dateneintrag abgeschnitten.")
        va, size = struct.unpack_from("<II", data, root + node)
        pos = locate(va, size)
        check(root <= pos and pos + size <= root+res_size, "RCDATA außerhalb der Ressourcen.")
        self.offsets = [pos]
        self.payload = data[pos:pos+size]

    def canonical(self, data, authenticode=False):
        # The PE checksum is refreshed whenever embedded slots change.
        # Only a configured Authenticode step may add alignment and a table.
        buf = bytearray(data[:self.end] if authenticode else data)
        buf[self.checksum:self.checksum+4] = bytes(4)
        if authenticode:
            buf[self.security:self.security+8] = bytes(8)
            buf.extend(bytes(-len(buf) % 8))
        return bytes(buf)

    def refresh(self, data):
        # Recompute the optional PE file checksum after filling the slots.
        buf = bytearray(data)
        buf[self.checksum:self.checksum+4] = bytes(4)
        words = memoryview(buf) if not len(buf) % 2 else buf + b"\0"
        value = sum(item[0] for item in struct.iter_unpack("<H", words))
        while value >> 16:
            value = (value & 65535) + (value >> 16)
        struct.pack_into("<I", buf, self.checksum, (value + len(buf)) & 0xffffffff)
        return bytes(buf)


class MachSlice:
    """Little-endian Mach-O 64 (x86_64 and arm64, including subtypes)."""

    def __init__(self, data, start, size):
        self.start, self.end = start, start + size
        check(size >= 32 and self.end <= len(data) and u32(data, start) == 0xfeedfacf,
              "Mach-O 64 Bit (Little Endian) erforderlich.")
        self.cpu = data[start+4:start+12]
        n, length = struct.unpack_from("<II", data, start+16)
        cur = start + 32
        stop = cur + length
        check(stop <= self.end and n <= length // 8, "Ungültige Mach-O-Load-Commands.")
        self.signature = self.linkedit = self.offset = None
        for _ in range(n):
            cmd, count = struct.unpack_from("<II", data, cur)
            check(count >= 8 and count % 8 == 0 and cur + count <= stop, "Ungültiges Mach-O-Kommando.")
            if cmd == 0x19:  # LC_SEGMENT_64
                check(count >= 72, "Segment-Header unvollständig.")
                name = data[cur+8:cur+24].rstrip(b"\0")
                offset, length = struct.unpack_from("<QQ", data, cur+40)
                num = u32(data, cur+64)
                check(count == 72+80*num and offset + length <= size, "Ungültiges Mach-O-Segment.")
                if name == b"__LINKEDIT":
                    check(self.linkedit is None and offset + length == size, "Ungültiges __LINKEDIT.")
                    self.linkedit = cur
                if name == b"__TEXT":
                    for index in range(num):
                        sec = cur+72+80*index
                        if data[sec:sec+16].rstrip(b"\0") != b"__buildinfo":
                            continue
                        length_json, pos = struct.unpack_from("<QI", data, sec+40)
                        check(self.offset is None and pos >= stop - start
                              and offset <= pos and pos+length_json <= offset+length,
                              "Mehrdeutige oder ungültige __buildinfo-Sektion.")
                        self.offset = start + pos
                        self.payload = data[self.offset:self.offset+length_json]
            elif cmd == 0x1d:  # LC_CODE_SIGNATURE
                check(self.signature is None and count == 16, "Ungültige Code-Signature-Angabe.")
                self.signature = cur
            cur += count
        check(cur == stop and self.offset is not None, "Mach-O-Sektion __TEXT,__buildinfo fehlt.")
        self.limit = self.end
        if self.signature is not None:
            pos, length = struct.unpack_from("<II", data, self.signature+8)
            check(self.linkedit is not None and pos+length == size and length >= 12 and
                  pos >= struct.unpack_from("<Q", data, self.linkedit+40)[0] and
                  start+pos >= self.offset+len(self.payload), "Ungültige Mach-O-Signaturgrenzen.")
            self.limit = start + pos
            magic, total, count = struct.unpack_from(">III", data, self.limit)
            check(magic == 0xfade0cc0 and 12+8*count <= total <= length,
                  "Ungültiger Code-Signature-SuperBlob.")

    def canonical(self, data):
        buf = bytearray(data[self.start:self.limit])
        if self.signature is not None:
            # Changing the signature blob changes its length and __LINKEDIT sizes.
            for pos, length in ((self.linkedit+32, 8), (self.linkedit+48, 8), (self.signature+12, 4)):
                p = pos - self.start
                buf[p:p+length] = bytes(length)
        return buf

    def refresh(self, buf):
        if self.signature is None:
            return
        # Cross-build only: refresh the SHA-256 pages of a simple linker ad-hoc
        # signature. Never modify a CMS signature, entitlements or a signed app.
        _, total, n, typ, rel = struct.unpack_from(">5I", buf, self.limit)
        check((n, typ) == (1, 0) and 20 <= rel <= total-40,
              "Für diese Mach-O-Signatur ist Apple codesign erforderlich.")
        cd = self.limit + rel
        magic, length, _, flags, off, _, special, pages, limit, hsize, ht, _, shift = \
            struct.unpack_from(">9I4B", buf, cd)
        check(magic == 0xfade0c02 and flags & 2 and special == 0 and hsize == 32 and ht == 2
              and 0 < shift <= 20 and limit == self.limit-self.start and rel+length <= total
              and 40 <= off and off+pages*32 <= length, "Unbekannte Ad-hoc-CodeDirectory.")
        block = 1 << shift
        check((limit+block-1)//block == pages, "Ungültige Seitenanzahl.")
        for i in range(pages):
            pos = self.start+i*block
            dest = cd+off+i*32
            buf[dest:dest+32] = hashlib.sha256(buf[pos:min(pos+block, self.limit)]).digest()


class MachO:
    kind = "MACHO"

    def __init__(self, data):
        magic = data[:4]
        self.slices = []
        if magic in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
            wide = magic[-1] == 0xbf
            n = struct.unpack_from(">I", data, 4)[0]
            stride = 32 if wide else 20
            prev = 8+n*stride
            check(0 < n <= 64 and prev <= len(data), "Ungültiger Universal-Header.")
            for i in range(n):
                pos = 8+i*stride
                cpu, sub, start, size, align = struct.unpack_from(">IIQQI" if wide else ">5I", data, pos)
                check(align <= 31 and start % (1 << align) == 0 and start >= prev and
                      start+size <= len(data) and not any(data[prev:start]), "Ungültiger Universal-Slice.")
                part = MachSlice(data, start, size)
                check(part.cpu == struct.pack("<II", cpu, sub), "Widersprüchliche CPU-Angaben.")
                self.slices.append(part)
                prev = start+size
            check(prev == len(data), "Zusatzdaten nach Universal-Binary.")
        else:
            self.slices.append(MachSlice(data, 0, len(data)))
        self.payload = self.slices[0].payload
        check(all(s.payload == self.payload for s in self.slices),
              "Abweichende Metadaten in den Universal-Slices.")
        self.offsets = [s.offset for s in self.slices]
        self.signed = any(s.signature is not None for s in self.slices)

    def canonical(self, data):
        # Fat offsets and alignment padding may change when codesign grows a slice.
        out = bytearray(data[:4])
        for part in self.slices:
            body = part.canonical(data)
            out.extend(struct.pack(">Q", len(body)))
            out.extend(body)
        return bytes(out)

    def refresh(self, data):
        buf = bytearray(data)
        for part in self.slices:
            part.refresh(buf)
        return bytes(buf)


def parse(data):
    if data[:2] == b"MZ":
        return PE(data)
    return MachO(data)
