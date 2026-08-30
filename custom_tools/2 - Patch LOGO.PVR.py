#!/usr/bin/env python3

import dreammovie as dm

PAYLOAD = "LOGO.PVR"
NEXT_STEP = "3 - Patch FLAG.PVR.py"


def main():
    dm.patch_disc_in_place(PAYLOAD, next_step=NEXT_STEP)
    print("EDC and ECC are stale until '4 - Fix ECC.py' runs.")


if __name__ == "__main__":
    dm.run(main)
