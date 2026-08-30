#!/usr/bin/env python3

import os

import dreammovie as dm

PAYLOAD = "MSL.OUT"
SOURCE_DISC = "DreamMovie.cdi"
NEXT_STEP = "2 - Patch LOGO.PVR.py"


def main():
    folder = dm.script_directory()
    manifest = dm.load_manifest()

    payload = dm.read_binary(dm.require_file(os.path.join(folder, PAYLOAD), PAYLOAD))
    image = bytearray(
        dm.read_binary(dm.require_file(os.path.join(folder, SOURCE_DISC), SOURCE_DISC))
    )

    print("Inputs")
    dm.report_payload_identity(PAYLOAD, payload, manifest)
    dm.require_source_disc_shape(image, manifest)
    print(f"  {SOURCE_DISC}: {len(image):,} bytes, length matches the manifest")

    print("\nLocating the data track")
    alignment = dm.detect_alignment(image)
    print(f"  sector alignment {alignment}")

    print(f"\nReplacing {PAYLOAD}")
    signature = manifest["artifacts"]["payloads"][PAYLOAD]["signature"].encode("ascii")
    dm.replace_file(image, alignment, PAYLOAD, payload, signature, manifest)

    output = dm.new_output_path(folder)
    print("\nWriting")
    dm.write_output(output, image)

    print(f"\nDone. Next: run '{NEXT_STEP}'.")
    print("EDC and ECC are stale until '4 - Fix ECC.py' runs.")


if __name__ == "__main__":
    dm.run(main)
