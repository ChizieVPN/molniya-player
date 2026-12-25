import ctypes
import mmap
import platform
import struct
import unittest
import zipfile
from pathlib import Path

from tools import hide_windows as patch

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "Molniya-win64" / "molniya.exe"


class BinaryPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patched = BINARY.read_bytes()

    def test_patch_is_reproducible_and_idempotent(self):
        original = patch.original_bytes(self.patched)
        self.assertEqual(patch.sha256(original), patch.ORIGINAL_SHA256)
        self.assertEqual(patch.patch(original), self.patched)
        self.assertEqual(patch.patch(self.patched), self.patched)
        self.assertTrue(patch.is_patched(self.patched))
        self.assertFalse(patch.is_patched(original))

    def test_only_hidden_process_code_and_section_size_changed(self):
        original = patch.original_bytes(self.patched)
        allowed = set(range(patch.TEXT_VIRTUAL_SIZE_OFFSET, patch.TEXT_VIRTUAL_SIZE_OFFSET + 4))
        for rva, length in ((patch.CREATE_PROCESS_RVA, 16), (patch.ATTACH_CONSOLE_RVA, 16), (patch.CAVE_RVA, patch.CAVE_SIZE)):
            allowed.update(range(patch.file_offset(rva), patch.file_offset(rva) + length))
        changed = {i for i, (left, right) in enumerate(zip(original, self.patched)) if left != right}
        self.assertTrue(changed)
        self.assertTrue(changed <= allowed)
        self.assertEqual(len(original), len(self.patched))
        self.assertEqual(struct.unpack_from("<I", self.patched, patch.TEXT_VIRTUAL_SIZE_OFFSET)[0], patch.PATCHED_TEXT_VIRTUAL_SIZE)

    def test_gui_subsystem_and_imports_are_intact(self):
        patch.validate_pe(self.patched)
        pe = struct.unpack_from("<I", self.patched, 0x3C)[0]
        self.assertEqual(struct.unpack_from("<H", self.patched, pe + 24 + 68)[0], 2)
        self.assertEqual(self.patched[patch.file_offset(0x67B5F0):patch.file_offset(0x67B5F0) + 6], b"\xff\x25\x32\xf8\x2b\x00")  # ShowWindow is untouched

    def test_rejects_unrelated_binary(self):
        with self.assertRaisesRegex(ValueError, "unsupported binary"):
            patch.patch(self.patched[:100] + b"x" + self.patched[101:])

    def test_installer_has_a_hidden_noninteractive_entrypoint(self):
        vbs = (BINARY.parent / "install.vbs").read_text(encoding="utf-8")
        ps = (BINARY.parent / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("shell.Run(command, 0, True)", vbs)
        self.assertIn("-WindowStyle Hidden", vbs)
        self.assertIn("-NonInteractive", vbs)
        self.assertIn("-Quiet", vbs)
        self.assertIn("if ($Quiet)", ps)
        self.assertIn("if (-not $Quiet) { Read-Host", ps)
        self.assertEqual(ps.count("Read-Host"), 2)
        self.assertTrue((BINARY.parent / "install.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_distribution_archive_matches_extracted_files(self):
        with zipfile.ZipFile(ROOT / "molniya-win64.zip") as archive:
            self.assertIsNone(archive.testzip())
            names = {item.filename for item in archive.infolist() if not item.is_dir()}
            expected = {item.relative_to(ROOT).as_posix() for item in BINARY.parent.iterdir() if item.is_file()}
            self.assertEqual(names, expected)
            for name in names:
                self.assertEqual(archive.read(name), (ROOT / name).read_bytes())

    @unittest.skipUnless(platform.system() == "Linux" and platform.machine() in ("x86_64", "AMD64"), "native x64 execution test")
    def test_windows_abi_wrapper_executes_and_preserves_stdio(self):
        try:
            memory = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
        except OSError as error:
            self.skipTest(f"executable memory unavailable: {error}")
        self.addCleanup(memory.close)
        base = ctypes.addressof(ctypes.c_char.from_buffer(memory))
        thunk, cave, harness, fake, iat = 0x100, 0x200, 0x300, 0x400, 0x500

        def put(offset, data):
            memory[offset:offset + len(data)] = data

        def rel(opcode, offset, target):
            return patch.relative(opcode, base + offset, base + target)

        put(thunk, rel(b"\xe9", thunk, cave) + b"\x90" + b"\xcc" * 10)
        cave_bytes = bytearray(patch.cave_code())
        cave_bytes[32:38] = rel(b"\xff\x25", cave + 32, iat)
        put(cave, cave_bytes)
        put(fake, b"\xb8\x78\x56\x34\x12\xc3")  # mov eax, 0x12345678; ret
        put(iat, struct.pack("<Q", base + fake))

        # Linux x64 caller: flags=EDI, STARTUPINFO*=RSI, output*=RDX.
        # It constructs the Windows x64 argument stack and calls the thunk.
        harness_code = b"\x48\x83\xec\x58"       # sub rsp, 0x58
        harness_code += b"\x89\x7c\x24\x28"    # mov [rsp+0x28], edi (Windows arg 6)
        harness_code += b"\x48\x89\x74\x24\x40" # mov [rsp+0x40], rsi (Windows arg 9)
        harness_code += rel(b"\xe8", harness + len(harness_code), thunk)
        harness_code += b"\x8b\x4c\x24\x28"    # mov ecx, [rsp+0x28] (modified flags)
        harness_code += b"\x89\x0a"              # mov [rdx], ecx
        harness_code += b"\x48\x83\xc4\x58\xc3" # add rsp, 0x58; ret
        put(harness, harness_code)

        call = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)(base + harness)
        for flags, expected in ((0, 0x08000000), (0x10, 0x08000000), (0x18, 0x08000008), (0x00080419, 0x08080409), (0x40000000, 0x48000000)):
            with self.subTest(flags=flags):
                startup = ctypes.create_string_buffer(0x70)
                struct.pack_into("<I", startup, 0, 0x70)
                struct.pack_into("<I", startup, 0x3C, 0x100)  # STARTF_USESTDHANDLES
                struct.pack_into("<H", startup, 0x40, 5)
                struct.pack_into("<Q", startup, 0x50, 0x1234)
                output = ctypes.c_uint32(0)
                self.assertEqual(call(flags, ctypes.addressof(startup), ctypes.addressof(output)), 0x12345678)
                self.assertEqual(output.value, expected)
                self.assertEqual(struct.unpack_from("<I", startup, 0x3C)[0], 0x101)
                self.assertEqual(struct.unpack_from("<H", startup, 0x40)[0], 0)  # SW_HIDE
                self.assertEqual(struct.unpack_from("<I", startup, 0)[0], 0x70)
                self.assertEqual(struct.unpack_from("<Q", startup, 0x50)[0], 0x1234)

        output = ctypes.c_uint32(0)
        self.assertEqual(call(0, None, ctypes.addressof(output)), 0x12345678)
        self.assertEqual(output.value, 0x08000000)

    @unittest.skipUnless(platform.system() == "Linux" and platform.machine() in ("x86_64", "AMD64"), "native x64 execution test")
    def test_attach_console_returns_false(self):
        try:
            memory = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
        except OSError as error:
            self.skipTest(f"executable memory unavailable: {error}")
        self.addCleanup(memory.close)
        memory[:16] = patch.patched_attach_thunk()
        base = ctypes.addressof(ctypes.c_char.from_buffer(memory))
        call = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_uint32)(base)
        self.assertEqual(call(0xFFFFFFFF), 0)


if __name__ == "__main__":
    unittest.main()
