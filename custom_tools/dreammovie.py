# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: Neill Corlett, ecm.c, for the EDC and ECC algorithm

import glob
import hashlib
import json
import os
import struct
import sys
import zlib
from datetime import datetime

SECTOR_SIZE = 2336
USER_DATA_SIZE = 2048
SUBHEADER_SIZE = 8
EDC_OFFSET = 0x808
ECC_P_OFFSET = 0x80C
ECC_P_LENGTH = 172
ECC_Q_OFFSET = 0x8B8
ECC_Q_LENGTH = 104

SUBMODE_FORM_MASK = 0x28
SUBMODE_FORM1 = 0x08

PATCHED_GLOB = "DreamMovie (Patched *).cdi"
PATCHED_STAMP = "%Y%m%d-%H%M%S"
MANIFEST_NAME = "artifacts.manifest.json"

ROOT_RECORD_OFFSET = 156
ROOT_SEARCH_WINDOW = 4096

_ECC_F_LUT = [0] * 256
_ECC_B_LUT = [0] * 256
_EDC_LUT = [0] * 256
_ZERO_ADDRESS = bytes(4)
_LUTS_READY = False


class PatchError(Exception):
    pass


def fail(message):
    raise PatchError(message)


def script_directory():
    return os.path.dirname(os.path.abspath(__file__))


def read_binary(path):
    with open(path, "rb") as handle:
        return handle.read()


def require_file(path, label):
    if not os.path.isfile(path):
        fail(f"{label} not found at {path}")
    return path


def identity(payload):
    return {
        "size": len(payload),
        "crc32": f"{zlib.crc32(payload) & 0xFFFFFFFF:08X}",
        "sha1": hashlib.sha1(payload).hexdigest(),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


def load_manifest():
    path = os.path.join(script_directory(), MANIFEST_NAME)
    if not os.path.isfile(path):
        fail(f"{MANIFEST_NAME} is missing from {script_directory()}")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def require_source_disc_shape(image, manifest):
    expected = manifest["artifacts"]["source_disc"]
    if len(image) != expected["size"]:
        fail(
            f"disc image is {len(image):,} bytes, expected {expected['size']:,}. "
            "Patching never changes file length, so a different size means a "
            "different dump."
        )
    recorded = expected.get("sha256")
    if recorded is None:
        return
    actual = hashlib.sha256(image).hexdigest()
    if actual != recorded:
        fail(f"disc image sha256 is {actual}, manifest requires {recorded}")


def report_payload_identity(name, payload, manifest):
    recorded = manifest["artifacts"]["payloads"].get(name) or {}
    expected = recorded.get("sha256")
    actual = identity(payload)
    if expected is not None and actual["sha256"] == expected:
        print(f"  {name}: {actual['size']:,} bytes, matches manifest")
        return
    print(f"  {name}: {actual['size']:,} bytes, sha256 {actual['sha256']}")
    if expected is not None:
        print(f"    manifest records {expected}")
        print("    continuing, since payloads are authored in this repository")


def is_form1_sector(image, sector_start):
    if sector_start < 0 or sector_start + SECTOR_SIZE > len(image):
        return False
    if (
        image[sector_start : sector_start + 4]
        != image[sector_start + 4 : sector_start + 8]
    ):
        return False
    return image[sector_start + 2] & SUBMODE_FORM_MASK == SUBMODE_FORM1


def sector_count_for(length):
    return (length + USER_DATA_SIZE - 1) // USER_DATA_SIZE


def detect_alignment(image):
    best_alignment = -1
    best_score = 0
    for alignment in range(SECTOR_SIZE):
        total = (len(image) - alignment) // SECTOR_SIZE
        if total < 10:
            continue
        step = max(1, total // 100)
        score = sum(
            1
            for index in range(0, min(total, step * 100), step)
            if is_form1_sector(image, alignment + index * SECTOR_SIZE)
        )
        if score > best_score:
            best_score = score
            best_alignment = alignment
    if best_score < 5:
        fail("no Mode 2 Form 1 data track found in this image")
    return best_alignment


def form1_sector_range(image, alignment):
    total = (len(image) - alignment) // SECTOR_SIZE
    first = None
    last = None
    for index in range(total):
        if is_form1_sector(image, alignment + index * SECTOR_SIZE):
            if first is None:
                first = index
            last = index
    if first is None:
        fail("no Mode 2 Form 1 sectors at the detected alignment")
    return first, last


def sector_user_data(image, alignment, sector):
    start = alignment + sector * SECTOR_SIZE + SUBHEADER_SIZE
    return image[start : start + USER_DATA_SIZE]


def _find_primary_volume_descriptor(image, alignment):
    total = (len(image) - alignment) // SECTOR_SIZE
    for sector in range(total):
        data = sector_user_data(image, alignment, sector)
        if len(data) < 6:
            break
        if data[0] == 1 and data[1:6] == b"CD001":
            return sector
    fail("no ISO 9660 primary volume descriptor found in this image")


def _directory_self_lba(image, alignment, sector):
    data = sector_user_data(image, alignment, sector)
    if len(data) < 34 or data[0] < 34:
        return None
    if data[32] != 1 or data[33] != 0:
        return None
    return int.from_bytes(data[2:6], "little")


def _derive_lba_offset(image, alignment, pvd_sector, root_lba):
    total = (len(image) - alignment) // SECTOR_SIZE
    limit = min(pvd_sector + ROOT_SEARCH_WINDOW, total)
    for sector in range(pvd_sector, limit):
        if _directory_self_lba(image, alignment, sector) == root_lba:
            return sector - root_lba
    fail(
        f"could not locate the root directory. The volume descriptor points at "
        f"LBA {root_lba} and no sector in range identifies itself as that extent."
    )


def _read_directory(image, alignment, lba_offset, lba, length):
    raw = b""
    for index in range(sector_count_for(length)):
        raw += bytes(sector_user_data(image, alignment, lba + lba_offset + index))
    entries = {}
    cursor = 0
    while cursor < length and cursor + 33 <= len(raw):
        record_length = raw[cursor]
        if record_length == 0:
            boundary = ((cursor // USER_DATA_SIZE) + 1) * USER_DATA_SIZE
            if boundary <= cursor or boundary >= length:
                break
            cursor = boundary
            continue
        name_length = raw[cursor + 32]
        name = raw[cursor + 33 : cursor + 33 + name_length].decode("latin-1")
        entries[name] = {
            "lba": int.from_bytes(raw[cursor + 2 : cursor + 6], "little"),
            "size": int.from_bytes(raw[cursor + 10 : cursor + 14], "little"),
            "is_directory": bool(raw[cursor + 25] & 0x02),
        }
        cursor += record_length
    return entries


def read_root_directory(image, alignment):
    pvd_sector = _find_primary_volume_descriptor(image, alignment)
    descriptor = sector_user_data(image, alignment, pvd_sector)
    root_record = descriptor[ROOT_RECORD_OFFSET : ROOT_RECORD_OFFSET + 34]
    root_lba = int.from_bytes(root_record[2:6], "little")
    root_size = int.from_bytes(root_record[10:14], "little")
    lba_offset = _derive_lba_offset(image, alignment, pvd_sector, root_lba)
    return _read_directory(
        image, alignment, lba_offset, root_lba, root_size
    ), lba_offset


def locate_file(image, alignment, filename):
    entries, lba_offset = read_root_directory(image, alignment)
    for candidate in (f"{filename};1", filename):
        record = entries.get(candidate)
        if record is not None and not record["is_directory"]:
            return {
                "name": candidate,
                "sector_start": alignment + (record["lba"] + lba_offset) * SECTOR_SIZE,
                "declared_size": record["size"],
            }
    visible = sorted(name for name in entries if name not in ("\x00", "\x01"))
    fail(f"{filename} is not in the disc root directory. Found: {', '.join(visible)}")


def require_signature(image, sector_start, signature, label):
    data_start = sector_start + SUBHEADER_SIZE
    found = bytes(image[data_start : data_start + len(signature)])
    if found != signature:
        fail(
            f"{label} does not start with {signature!r} at offset {data_start}, "
            f"found {found!r}. Refusing to write."
        )


def require_form1_extent(image, sector_start, sector_total, label):
    end = sector_start + sector_total * SECTOR_SIZE
    if sector_start < 0 or end > len(image):
        fail(
            f"{label} extent spans {sector_start} to {end}, past the end of a "
            f"{len(image):,} byte image. Refusing to write."
        )
    for index in range(sector_total):
        if not is_form1_sector(image, sector_start + index * SECTOR_SIZE):
            fail(
                f"{label} sector {index + 1} of {sector_total} is not Mode 2 "
                "Form 1. Refusing to write."
            )


def write_extent(image, sector_start, payload):
    total = sector_count_for(len(payload))
    for index in range(total):
        chunk = payload[index * USER_DATA_SIZE : (index + 1) * USER_DATA_SIZE]
        target = sector_start + index * SECTOR_SIZE + SUBHEADER_SIZE
        image[target : target + len(chunk)] = chunk
    return total


def verify_extent(image, sector_start, payload):
    mismatched = []
    for index in range(sector_count_for(len(payload))):
        chunk = payload[index * USER_DATA_SIZE : (index + 1) * USER_DATA_SIZE]
        target = sector_start + index * SECTOR_SIZE + SUBHEADER_SIZE
        if bytes(image[target : target + len(chunk)]) != chunk:
            mismatched.append(index)
    return mismatched


def replace_file(image, alignment, filename, payload, signature, manifest):
    located = locate_file(image, alignment, filename)
    sector_start = located["sector_start"]
    if located["declared_size"] != len(payload):
        fail(
            f"{filename} is {located['declared_size']:,} bytes on disc but the "
            f"replacement is {len(payload):,} bytes. Sizes must match."
        )
    total = sector_count_for(len(payload))
    require_form1_extent(image, sector_start, total, filename)
    require_signature(image, sector_start, signature, filename)
    print(f"  {located['name']} at offset {sector_start}, {total} sectors")
    write_extent(image, sector_start, payload)
    mismatched = verify_extent(image, sector_start, payload)
    if mismatched:
        fail(f"{filename} verification failed in sectors {mismatched[:8]}")
    print(f"  verified all {total} sectors in memory")
    return sector_start, total


def new_output_path(directory):
    stamp = datetime.now().strftime(PATCHED_STAMP)
    return os.path.join(directory, f"DreamMovie (Patched {stamp}).cdi")


def find_patched_disc(directory):
    matches = sorted(glob.glob(os.path.join(directory, PATCHED_GLOB)))
    if not matches:
        fail("no patched CDI in this folder. Run '1 - Patch MSL.OUT.py' first.")
    if len(matches) > 1:
        print(f"  {len(matches)} patched images present, using the newest by name")
    return matches[-1]


def write_output(path, image):
    with open(path, "wb") as handle:
        handle.write(image)
    print(f"  wrote {len(image):,} bytes to {os.path.basename(path)}")


def patch_disc_in_place(payload_name, folder=None, manifest=None, next_step=None):
    folder = folder or script_directory()
    manifest = manifest or load_manifest()

    payload = read_binary(
        require_file(os.path.join(folder, payload_name), payload_name)
    )
    disc_path = find_patched_disc(folder)
    image = bytearray(read_binary(disc_path))

    print("Inputs")
    report_payload_identity(payload_name, payload, manifest)
    print(f"  target: {os.path.basename(disc_path)}, {len(image):,} bytes")

    alignment = detect_alignment(image)
    print(f"\nLocating the data track\n  sector alignment {alignment}")

    print(f"\nReplacing {payload_name}")
    signature = manifest["artifacts"]["payloads"][payload_name]["signature"]
    replace_file(
        image, alignment, payload_name, payload, signature.encode("ascii"), manifest
    )

    print("\nWriting")
    write_output(disc_path, image)

    if next_step:
        print(f"\nDone. Next: run '{next_step}'.")
    return disc_path


def _init_luts():
    global _LUTS_READY
    if _LUTS_READY:
        return
    for index in range(256):
        shifted = ((index << 1) ^ (0x11D if index & 0x80 else 0)) & 0xFF
        _ECC_F_LUT[index] = shifted
        _ECC_B_LUT[index ^ shifted] = index
        value = index
        for _ in range(8):
            value = ((value >> 1) ^ (0xD8018001 if value & 1 else 0)) & 0xFFFFFFFF
        _EDC_LUT[index] = value
    _LUTS_READY = True


def compute_edc(sector, length):
    _init_luts()
    value = 0
    for index in range(length):
        value = ((value >> 8) ^ _EDC_LUT[(value ^ sector[index]) & 0xFF]) & 0xFFFFFFFF
    return value


def _ecc_parity(data, major_count, minor_count, major_mult, minor_inc):
    _init_luts()
    size = major_count * minor_count
    result = bytearray(major_count * 2)
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        ecc_a = 0
        ecc_b = 0
        for _ in range(minor_count):
            byte = _ZERO_ADDRESS[index] if index < 4 else data[index - 4]
            index += minor_inc
            if index >= size:
                index -= size
            ecc_a ^= byte
            ecc_b ^= byte
            ecc_a = _ECC_F_LUT[ecc_a]
        ecc_a = _ECC_B_LUT[_ECC_F_LUT[ecc_a] ^ ecc_b]
        result[major] = ecc_a
        result[major + major_count] = ecc_a ^ ecc_b
    return result


def _p_parity(sector):
    return _ecc_parity(sector, 86, 24, 2, 86)


def _q_parity(sector):
    return _ecc_parity(sector, 52, 43, 86, 88)


def stored_edc(sector):
    return struct.unpack_from("<I", sector, EDC_OFFSET)[0]


def repair_sector(sector):
    computed = compute_edc(sector, EDC_OFFSET)
    if computed == stored_edc(sector):
        return False
    struct.pack_into("<I", sector, EDC_OFFSET, computed)
    sector[ECC_P_OFFSET : ECC_P_OFFSET + ECC_P_LENGTH] = _p_parity(sector)
    sector[ECC_Q_OFFSET : ECC_Q_OFFSET + ECC_Q_LENGTH] = _q_parity(sector)
    return True


def sector_is_consistent(sector):
    if compute_edc(sector, EDC_OFFSET) != stored_edc(sector):
        return False
    if sector[ECC_P_OFFSET : ECC_P_OFFSET + ECC_P_LENGTH] != _p_parity(sector):
        return False
    return sector[ECC_Q_OFFSET : ECC_Q_OFFSET + ECC_Q_LENGTH] == _q_parity(sector)


def run(entry_point):
    try:
        entry_point()
    except PatchError as error:
        print(f"\nError: {error}")
        sys.exit(1)
