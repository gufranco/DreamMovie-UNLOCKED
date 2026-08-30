import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "custom_tools"))

import dreammovie as dm

ALIGNMENT = 96
PVD_SECTOR = 16
ROOT_SECTOR = 18
ROOT_LBA = 1000
FIRST_FILE_SECTOR = 20
SEED = 20260830


def _rng():
    return random.Random(SEED)


def _blank_sector(submode=dm.SUBMODE_FORM1):
    subheader = bytes([0x00, 0x00, submode, 0x00]) * 2
    return bytearray(subheader + bytes(dm.SECTOR_SIZE - dm.SUBHEADER_SIZE))


def _directory_record(name, lba, size, is_directory=False):
    encoded = name.encode("latin-1")
    length = 33 + len(encoded)
    if length % 2:
        length += 1
    record = bytearray(length)
    record[0] = length
    record[2:6] = lba.to_bytes(4, "little")
    record[6:10] = lba.to_bytes(4, "big")
    record[10:14] = size.to_bytes(4, "little")
    record[14:18] = size.to_bytes(4, "big")
    record[25] = 0x02 if is_directory else 0x00
    record[32] = len(encoded)
    record[33 : 33 + len(encoded)] = encoded
    return bytes(record)


def _pvr_payload(sector_total, pixel_format):
    rng = _rng()
    header = bytearray(b"GBIX" + bytes(12) + b"PVRT" + bytes(4))
    header += bytes([pixel_format, 0x01, 0x00, 0x00])
    header += (512).to_bytes(2, "little") + (512).to_bytes(2, "little")
    body = bytes(
        rng.randrange(256)
        for _ in range(sector_total * dm.USER_DATA_SIZE - len(header))
    )
    return bytes(header) + body


def _sdrv_payload(sector_total):
    rng = _rng()
    head = b"SDRV" + bytes(rng.randrange(256) for _ in range(12))
    body = bytes(
        rng.randrange(256) for _ in range(sector_total * dm.USER_DATA_SIZE - len(head))
    )
    return head + body


def _build_disc(files, total_sectors=64):
    image = bytearray(ALIGNMENT)
    for _ in range(total_sectors):
        image += _blank_sector()

    def put_sector_data(sector, payload):
        start = ALIGNMENT + sector * dm.SECTOR_SIZE + dm.SUBHEADER_SIZE
        image[start : start + len(payload)] = payload

    descriptor = bytearray(dm.USER_DATA_SIZE)
    descriptor[0] = 1
    descriptor[1:6] = b"CD001"
    root_record = _directory_record(
        "\x00", ROOT_LBA, dm.USER_DATA_SIZE, is_directory=True
    )
    descriptor[156 : 156 + len(root_record)] = root_record
    put_sector_data(PVD_SECTOR, bytes(descriptor))

    terminator = bytearray(dm.USER_DATA_SIZE)
    terminator[0] = 255
    terminator[1:6] = b"CD001"
    put_sector_data(PVD_SECTOR + 1, bytes(terminator))

    lba_offset = ROOT_SECTOR - ROOT_LBA
    directory = bytearray()
    directory += _directory_record(
        "\x00", ROOT_LBA, dm.USER_DATA_SIZE, is_directory=True
    )
    directory += _directory_record(
        "\x01", ROOT_LBA, dm.USER_DATA_SIZE, is_directory=True
    )
    placed = {}
    sector = FIRST_FILE_SECTOR
    for name, payload in files:
        directory += _directory_record(f"{name};1", sector - lba_offset, len(payload))
        for index in range(dm.sector_count_for(len(payload))):
            chunk = payload[index * dm.USER_DATA_SIZE : (index + 1) * dm.USER_DATA_SIZE]
            put_sector_data(sector + index, chunk)
        placed[name] = ALIGNMENT + sector * dm.SECTOR_SIZE
        sector += dm.sector_count_for(len(payload))
    put_sector_data(ROOT_SECTOR, bytes(directory))

    return image, placed


@pytest.fixture
def two_texture_disc():
    back = _pvr_payload(2, 0x03)
    logo = _pvr_payload(2, 0x03)
    executable = _sdrv_payload(3)
    return _build_disc(
        [("BACK.PVR", back), ("LOGO.PVR", logo), ("MSL.OUT", executable)]
    )


@pytest.fixture
def manifest():
    return {"artifacts": {"source_disc": {"size": 0, "sha256": None}, "payloads": {}}}


def test_form1_detection_accepts_the_end_of_file_submode():
    sector = _blank_sector(submode=0x88)

    accepted = dm.is_form1_sector(sector + bytes(dm.SECTOR_SIZE), 0)

    assert accepted is True


def test_form1_detection_accepts_the_end_of_record_submode():
    sector = _blank_sector(submode=0x09)

    accepted = dm.is_form1_sector(sector + bytes(dm.SECTOR_SIZE), 0)

    assert accepted is True


def test_form1_detection_rejects_form2_sectors():
    sector = _blank_sector(submode=0x28)

    accepted = dm.is_form1_sector(sector + bytes(dm.SECTOR_SIZE), 0)

    assert accepted is False


def test_form1_detection_rejects_a_mismatched_subheader_copy():
    sector = _blank_sector()
    sector[6] = 0x77

    accepted = dm.is_form1_sector(sector + bytes(dm.SECTOR_SIZE), 0)

    assert accepted is False


def test_locate_file_resolves_the_later_texture_not_the_first(two_texture_disc):
    image, placed = two_texture_disc

    located = dm.locate_file(image, ALIGNMENT, "LOGO.PVR")

    assert located["sector_start"] == placed["LOGO.PVR"]
    assert located["sector_start"] != placed["BACK.PVR"]


def test_locate_file_resolves_the_earlier_texture_by_name(two_texture_disc):
    image, placed = two_texture_disc

    located = dm.locate_file(image, ALIGNMENT, "BACK.PVR")

    assert located["sector_start"] == placed["BACK.PVR"]


def test_locate_file_reports_the_directory_when_the_name_is_absent(two_texture_disc):
    image, _ = two_texture_disc

    with pytest.raises(dm.PatchError) as raised:
        dm.locate_file(image, ALIGNMENT, "NOPE.PVR")

    assert "LOGO.PVR" in str(raised.value)


def test_replace_file_writes_every_sector(two_texture_disc, manifest):
    image, placed = two_texture_disc
    replacement = _pvr_payload(2, 0x03)

    sector_start, total = dm.replace_file(
        image, ALIGNMENT, "LOGO.PVR", replacement, b"GBIX", manifest
    )

    assert sector_start == placed["LOGO.PVR"]
    assert total == 2
    assert dm.verify_extent(image, sector_start, replacement) == []


def test_replace_file_leaves_the_neighbouring_texture_untouched(
    two_texture_disc, manifest
):
    image, placed = two_texture_disc
    original_back = bytes(
        image[placed["BACK.PVR"] : placed["BACK.PVR"] + 2 * dm.SECTOR_SIZE]
    )
    replacement = _pvr_payload(2, 0x03)

    dm.replace_file(image, ALIGNMENT, "LOGO.PVR", replacement, b"GBIX", manifest)

    assert (
        bytes(image[placed["BACK.PVR"] : placed["BACK.PVR"] + 2 * dm.SECTOR_SIZE])
        == original_back
    )


def test_replace_file_refuses_a_size_mismatch(two_texture_disc, manifest):
    image, _ = two_texture_disc
    replacement = _pvr_payload(3, 0x03)

    with pytest.raises(dm.PatchError) as raised:
        dm.replace_file(image, ALIGNMENT, "LOGO.PVR", replacement, b"GBIX", manifest)

    assert "Sizes must match" in str(raised.value)


def test_replace_file_refuses_a_wrong_signature(two_texture_disc, manifest):
    image, _ = two_texture_disc
    replacement = _pvr_payload(2, 0x03)

    with pytest.raises(dm.PatchError) as raised:
        dm.replace_file(image, ALIGNMENT, "LOGO.PVR", replacement, b"SDRV", manifest)

    assert "does not start with" in str(raised.value)


def test_replace_file_refuses_when_the_extent_runs_past_the_image(manifest):
    payload = _pvr_payload(2, 0x03)
    image, _ = _build_disc([("LOGO.PVR", payload)], total_sectors=21)

    with pytest.raises(dm.PatchError) as raised:
        dm.replace_file(image, ALIGNMENT, "LOGO.PVR", payload, b"GBIX", manifest)

    assert "past the end" in str(raised.value)


def test_write_extent_never_grows_the_image(two_texture_disc):
    image, placed = two_texture_disc
    original_length = len(image)
    replacement = _pvr_payload(2, 0x03)

    dm.write_extent(image, placed["LOGO.PVR"], replacement)

    assert len(image) == original_length


def test_verify_extent_lists_every_damaged_sector(two_texture_disc):
    image, placed = two_texture_disc
    replacement = _pvr_payload(2, 0x03)
    dm.write_extent(image, placed["LOGO.PVR"], replacement)
    image[placed["LOGO.PVR"] + dm.SUBHEADER_SIZE] ^= 0xFF
    image[placed["LOGO.PVR"] + dm.SECTOR_SIZE + dm.SUBHEADER_SIZE] ^= 0xFF

    mismatched = dm.verify_extent(image, placed["LOGO.PVR"], replacement)

    assert mismatched == [0, 1]


def test_source_disc_shape_rejects_a_different_length():
    manifest = {
        "artifacts": {"source_disc": {"size": 4096, "sha256": None}, "payloads": {}}
    }

    with pytest.raises(dm.PatchError) as raised:
        dm.require_source_disc_shape(bytearray(2048), manifest)

    assert "different dump" in str(raised.value)


def test_source_disc_shape_rejects_a_recorded_digest_mismatch():
    manifest = {
        "artifacts": {"source_disc": {"size": 4, "sha256": "00" * 32}, "payloads": {}}
    }

    with pytest.raises(dm.PatchError) as raised:
        dm.require_source_disc_shape(bytearray(b"abcd"), manifest)

    assert "sha256" in str(raised.value)


def test_source_disc_shape_accepts_a_matching_length():
    manifest = {
        "artifacts": {"source_disc": {"size": 4, "sha256": None}, "payloads": {}}
    }

    dm.require_source_disc_shape(bytearray(b"abcd"), manifest)


def test_repair_sector_produces_a_self_consistent_sector():
    rng = _rng()
    sector = bytearray(rng.randrange(256) for _ in range(dm.SECTOR_SIZE))

    repaired = dm.repair_sector(sector)

    assert repaired is True
    assert dm.sector_is_consistent(sector) is True


def test_repair_sector_is_idempotent():
    rng = _rng()
    sector = bytearray(rng.randrange(256) for _ in range(dm.SECTOR_SIZE))
    dm.repair_sector(sector)
    snapshot = bytes(sector)

    repaired_again = dm.repair_sector(sector)

    assert repaired_again is False
    assert bytes(sector) == snapshot


def test_alignment_detection_finds_the_synthetic_offset(two_texture_disc):
    image, _ = two_texture_disc

    alignment = dm.detect_alignment(image)

    assert alignment == ALIGNMENT


def test_alignment_detection_refuses_an_image_with_no_data_track():
    rng = _rng()
    noise = bytearray(rng.randrange(256) for _ in range(dm.SECTOR_SIZE * 40))

    with pytest.raises(dm.PatchError) as raised:
        dm.detect_alignment(noise)

    assert "no Mode 2 Form 1 data track" in str(raised.value)


def test_find_patched_disc_orders_by_name_not_modification_time(tmp_path):
    older = tmp_path / "DreamMovie (Patched 20260101-000000).cdi"
    newer = tmp_path / "DreamMovie (Patched 20260830-120000).cdi"
    newer.write_bytes(b"n")
    older.write_bytes(b"o")
    os.utime(older, (10**9, 10**9))

    chosen = dm.find_patched_disc(str(tmp_path))

    assert chosen == str(newer)


def test_find_patched_disc_refuses_an_empty_folder(tmp_path):
    with pytest.raises(dm.PatchError) as raised:
        dm.find_patched_disc(str(tmp_path))

    assert "Run '1 - Patch MSL.OUT.py' first" in str(raised.value)


def test_sector_count_rounds_up_a_partial_tail():
    counted = dm.sector_count_for(dm.USER_DATA_SIZE + 1)

    assert counted == 2


def _staged_folder(tmp_path, payload_name, disc_payload, file_payload):
    image, placed = _build_disc([(payload_name, disc_payload)])
    disc = tmp_path / "DreamMovie (Patched 20260101-000000).cdi"
    disc.write_bytes(bytes(image))
    (tmp_path / payload_name).write_bytes(file_payload)
    return disc, placed


def test_in_place_step_writes_the_replacement_to_disk(tmp_path, manifest):
    original = _pvr_payload(2, 0x03)
    replacement = _pvr_payload(2, 0x03)
    replacement = replacement[:4] + bytes(len(replacement) - 4)
    replacement = b"GBIX" + replacement[4:]
    manifest["artifacts"]["payloads"]["LOGO.PVR"] = {"signature": "GBIX"}
    disc, placed = _staged_folder(tmp_path, "LOGO.PVR", original, replacement)

    dm.patch_disc_in_place("LOGO.PVR", folder=str(tmp_path), manifest=manifest)

    written = disc.read_bytes()
    assert dm.verify_extent(bytearray(written), placed["LOGO.PVR"], replacement) == []


def test_in_place_step_leaves_the_disc_untouched_when_it_refuses(tmp_path, manifest):
    original = _pvr_payload(2, 0x03)
    oversized = _pvr_payload(3, 0x03)
    manifest["artifacts"]["payloads"]["LOGO.PVR"] = {"signature": "GBIX"}
    disc, _ = _staged_folder(tmp_path, "LOGO.PVR", original, oversized)
    before = disc.read_bytes()

    with pytest.raises(dm.PatchError):
        dm.patch_disc_in_place("LOGO.PVR", folder=str(tmp_path), manifest=manifest)

    assert disc.read_bytes() == before


def test_in_place_step_refuses_a_missing_payload_file(tmp_path, manifest):
    image, _ = _build_disc([("LOGO.PVR", _pvr_payload(2, 0x03))])
    (tmp_path / "DreamMovie (Patched 20260101-000000).cdi").write_bytes(bytes(image))

    with pytest.raises(dm.PatchError) as raised:
        dm.patch_disc_in_place("LOGO.PVR", folder=str(tmp_path), manifest=manifest)

    assert "not found" in str(raised.value)


def test_identity_reports_every_published_digest():
    fingerprint = dm.identity(b"abcd")

    assert fingerprint["size"] == 4
    assert fingerprint["sha256"] == (
        "88d4266fd4e6338d13b845fcf289579d209c897823b9217da3e161936f031589"
    )
    assert len(fingerprint["crc32"]) == 8
    assert len(fingerprint["sha1"]) == 40
