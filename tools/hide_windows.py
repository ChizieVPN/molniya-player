#!/usr/bin/env python3
"""Hide child consoles and windows in the supplied Molniya x64 Windows binary."""

import argparse
import hashlib
import struct
import sys
from pathlib import Path

ORIGINAL_SHA256 = "dfbc01b73a3a5e2415c56dfa70f9c14e88f4d1cc70e8a6ae70028e197611217c"
TEXT_RVA = 0x1000
TEXT_OFFSET = 0x400
RDATA_RVA = 0x67D000
RDATA_OFFSET = 0x67B800
CREATE_PROCESS_RVA = 0x67BCF0
ATTACH_CONSOLE_RVA = 0x67ADF0
CREATE_PROCESS_IAT = 0x93A400
CAVE_RVA = 0x67C380
TEXT_VIRTUAL_SIZE_OFFSET = 0x188
TEXT_VIRTUAL_SIZE = 0x67B366
PATCHED_TEXT_VIRTUAL_SIZE = 0x67B3B0
CAVE_SIZE = 48


def relative(opcode: bytes, address: int, target: int) -> bytes:
    return opcode + struct.pack("<i", target - (address + len(opcode) + 4))


def file_offset(rva: int) -> int:
    return TEXT_OFFSET + rva - TEXT_RVA


def cave_code() -> bytes:
    # Windows x64: at callee entry argument 6 (creation flags) is [rsp+0x30],
    # and argument 9 (STARTUPINFO*) is [rsp+0x48]. No stack frame is needed:
    # this is a tail jump to the real KERNEL32!CreateProcessW import.
    code = bytearray()
    code += b"\x80\x64\x24\x30\xef"  # and byte [rsp+0x30], ~0x10: clear CREATE_NEW_CONSOLE
    # Preserve DETACHED_PROCESS (0x08): it also suppresses a console.
    code += b"\x80\x4c\x24\x33\x08"  # or byte [rsp+0x33], 0x08: CREATE_NO_WINDOW (0x08000000)
    code += b"\x4c\x8b\x54\x24\x48"  # mov r10, [rsp+0x48]: STARTUPINFO*
    code += b"\x4d\x85\xd2"          # test r10, r10
    code += b"\x74\x0c"              # jz tail (a null pointer is passed through unchanged)
    code += b"\x41\x80\x4a\x3c\x01"  # or byte [r10+0x3c], 1: STARTF_USESHOWWINDOW
    code += b"\x66\x41\xc7\x42\x40\x00\x00"  # mov word [r10+0x40], 0: SW_HIDE
    assert len(code) == 32
    code += relative(b"\xff\x25", CAVE_RVA + len(code), CREATE_PROCESS_IAT)
    assert len(code) == 38
    return bytes(code).ljust(CAVE_SIZE, b"\xcc")


def original_thunk(address: int, import_rva: int) -> bytes:
    return relative(b"\xff\x25", address, import_rva) + b"\xcc" * 10


def patched_create_thunk() -> bytes:
    return relative(b"\xe9", CREATE_PROCESS_RVA, CAVE_RVA) + b"\x90" + b"\xcc" * 10


def patched_attach_thunk() -> bytes:
    # The GUI process must not attach to a parent's console (Rust's panic hook
    # calls AttachConsole(-1)). Return FALSE and leave FreeConsole unchanged.
    return b"\x31\xc0\xc3" + b"\xcc" * 13


def write_at(data: bytearray, rva: int, value: bytes) -> None:
    start = file_offset(rva)
    data[start:start + len(value)] = value


def set_virtual_size(data: bytearray, size: int) -> None:
    struct.pack_into("<I", data, TEXT_VIRTUAL_SIZE_OFFSET, size)


def original_bytes(data: bytes) -> bytes:
    restored = bytearray(data)
    write_at(restored, CREATE_PROCESS_RVA, original_thunk(CREATE_PROCESS_RVA, CREATE_PROCESS_IAT))
    write_at(restored, ATTACH_CONSOLE_RVA, original_thunk(ATTACH_CONSOLE_RVA, 0x93A3B8))
    write_at(restored, CAVE_RVA, b"\xcc" * CAVE_SIZE)
    set_virtual_size(restored, TEXT_VIRTUAL_SIZE)
    return bytes(restored)


def validate_pe(data: bytes) -> None:
    if data[:2] != b"MZ":
        raise ValueError("not a Windows PE executable")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", data, pe + 4)[0] != 0x8664:
        raise ValueError("expected an x64 PE executable")
    if struct.unpack_from("<H", data, pe + 24 + 68)[0] != 2:
        raise ValueError("expected the Windows GUI subsystem (2)")
    section = pe + 24 + struct.unpack_from("<H", data, pe + 20)[0]
    if data[section:section + 8] != b".text\0\0\0":
        raise ValueError("unexpected .text section")
    if section + 8 != TEXT_VIRTUAL_SIZE_OFFSET:
        raise ValueError("unexpected PE section layout")
    create_name = RDATA_OFFSET + 0x93B172 - RDATA_RVA + 2
    attach_name = RDATA_OFFSET + 0x93B0D8 - RDATA_RVA + 2
    if data[create_name:create_name + 15] != b"CreateProcessW\0":
        raise ValueError("CreateProcessW import was not found")
    if data[attach_name:attach_name + 14] != b"AttachConsole\0":
        raise ValueError("AttachConsole import was not found")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def apply_patch(original: bytes) -> bytes:
    result = bytearray(original)
    if original[file_offset(CAVE_RVA):file_offset(CAVE_RVA) + CAVE_SIZE] != b"\xcc" * CAVE_SIZE:
        raise ValueError("the executable's code cave is not empty")
    if original[file_offset(CREATE_PROCESS_RVA):file_offset(CREATE_PROCESS_RVA) + 16] != original_thunk(CREATE_PROCESS_RVA, CREATE_PROCESS_IAT):
        raise ValueError("unexpected CreateProcessW thunk")
    if original[file_offset(ATTACH_CONSOLE_RVA):file_offset(ATTACH_CONSOLE_RVA) + 16] != original_thunk(ATTACH_CONSOLE_RVA, 0x93A3B8):
        raise ValueError("unexpected AttachConsole thunk")

    write_at(result, CREATE_PROCESS_RVA, patched_create_thunk())
    write_at(result, ATTACH_CONSOLE_RVA, patched_attach_thunk())
    write_at(result, CAVE_RVA, cave_code())
    set_virtual_size(result, PATCHED_TEXT_VIRTUAL_SIZE)
    return bytes(result)


def patch(data: bytes) -> bytes:
    validate_pe(data)
    if sha256(data) == ORIGINAL_SHA256:
        original = data
    else:
        original = original_bytes(data)
        if sha256(original) != ORIGINAL_SHA256:
            raise ValueError("unsupported binary; this patch is specific to the supplied Molniya build")
    return apply_patch(original)


def is_patched(data: bytes) -> bool:
    validate_pe(data)
    if sha256(data) == ORIGINAL_SHA256:
        return False
    original = original_bytes(data)
    return sha256(original) == ORIGINAL_SHA256 and data == apply_patch(original)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, default=Path("Molniya-win64/molniya.exe"))
    parser.add_argument("--output", type=Path, help="write to another file instead of patching in place")
    parser.add_argument("--check", action="store_true", help="exit nonzero if the input is not patched; do not write")
    args = parser.parse_args()
    if args.check and args.output:
        parser.error("--check cannot be combined with --output")
    try:
        data = args.input.read_bytes()
        if args.check:
            if not is_patched(data):
                print("not patched", file=sys.stderr)
                return 1
            print("hidden-window patch is present")
            return 0
        result = patch(data)
        output = args.output or args.input
        if not output.exists() or output.read_bytes() != result:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(result)
        print(f"{output}: {sha256(result)}")
        return 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
