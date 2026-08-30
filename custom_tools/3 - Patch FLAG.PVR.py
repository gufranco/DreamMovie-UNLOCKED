#!/usr/bin/env python3

import dreammovie as dm

PAYLOAD = "FLAG.PVR"
NEXT_STEP = "4 - Fix ECC.py"


def main():
    dm.patch_disc_in_place(PAYLOAD, next_step=NEXT_STEP)


if __name__ == "__main__":
    dm.run(main)
