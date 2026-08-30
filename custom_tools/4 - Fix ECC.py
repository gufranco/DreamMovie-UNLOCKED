#!/usr/bin/env python3

import dreammovie as dm

PROGRESS_INTERVAL = 5000


def main():
    folder = dm.script_directory()
    disc_path = dm.find_patched_disc(folder)
    image = bytearray(dm.read_binary(disc_path))

    print("Input")
    print(f"  {disc_path.rsplit('/', 1)[-1]}: {len(image):,} bytes")

    alignment = dm.detect_alignment(image)
    first, last = dm.form1_sector_range(image, alignment)
    print("\nData track")
    print(f"  alignment {alignment}, sectors {first} to {last}")

    print("\nRecomputing EDC and ECC where the stored EDC is stale")
    checked = 0
    skipped = 0
    repaired = []
    for index in range(first, last + 1):
        offset = alignment + index * dm.SECTOR_SIZE
        if not dm.is_form1_sector(image, offset):
            skipped += 1
            continue

        checked += 1
        sector = bytearray(image[offset : offset + dm.SECTOR_SIZE])
        if not dm.repair_sector(sector):
            continue

        if not dm.sector_is_consistent(sector):
            dm.fail(
                f"sector {index} at offset {offset} is still inconsistent after "
                "recomputation. Nothing was written."
            )
        image[offset : offset + dm.SECTOR_SIZE] = sector
        repaired.append(index)

        if checked % PROGRESS_INTERVAL == 0:
            print(f"  {checked:,} checked, {len(repaired)} repaired")

    print(f"  {checked:,} checked, {len(repaired)} repaired, {skipped} Form 2 skipped")

    if not repaired:
        print("\nEvery sector already carried a correct EDC. Nothing to write.")
        print("Done. The image is ready to burn or use with an ODE.")
        return

    print("\nWriting")
    dm.write_output(disc_path, image)

    print(f"\nRe-reading {len(repaired)} repaired sectors from disk")
    written = dm.read_binary(disc_path)
    for index in repaired:
        offset = alignment + index * dm.SECTOR_SIZE
        if not dm.sector_is_consistent(
            bytearray(written[offset : offset + dm.SECTOR_SIZE])
        ):
            dm.fail(f"sector {index} failed verification after being written")
    print("  every repaired sector verified")

    print("\nDone. The image is ready to burn or use with an ODE.")
    print(f"  sha256 {dm.identity(written)['sha256']}")


if __name__ == "__main__":
    dm.run(main)
