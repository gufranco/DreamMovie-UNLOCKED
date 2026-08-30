# DreamMovie "UNLOCKED"

![DreamMovie UNLOCKED](image.jpg)

**A patch to finally unlock the best VCD player the SEGA Dreamcast ever saw!**

DreamMovie "UNLOCKED" removes the proprietary IR dongle requirement from the DreamMovie VCD/MP3 player, replacing it with full standard Dreamcast controller support. For the first time, anyone with a Dreamcast can use this software without needing the original (and now extremely rare and expensive) hardware.

---

## Table of Contents

- [Current Version](#current-version)
- [Changelog](#changelog)
- [Changes in This Fork](#changes-in-this-fork)
  - [The SH4 patches](#the-sh4-patches)
  - [The patching tools](#the-patching-tools)
  - [Documentation corrections](#documentation-corrections)
  - [Repository](#repository)
- [Credits](#credits)
- [How to Use](#how-to-use)
  - [Controls](#controls)
  - [Burning to Disc](#burning-to-disc)
  - [Using an Optical Drive Emulator (GDEMU)](#using-an-optical-drive-emulator-gdemu)
  - [Using an Optical Drive Emulator (MODE)](#using-an-optical-drive-emulator-mode)
  - [Using an Optical Drive Emulator (USB-GDROM)](#using-an-optical-drive-emulator-usb-gdrom)
- [MP3 Support Confusion](#mp3-support-confusion)
- [A Personal Note](#a-personal-note)
- [What is DreamMovie?](#what-is-dreammovie)
  - [The Hardware](#the-hardware)
  - [The Earlier Version](#the-earlier-version)
  - [The Good Version](#the-good-version)
- [Locked Behind a Dongle](#locked-behind-a-dongle)
  - [How the Protection Worked](#how-the-protection-worked)
  - [The Challenge-Response Protocol](#the-challenge-response-protocol)
- [Breaking In](#breaking-in)
  - [First Clues](#first-clues)
  - [A Disc Full of Red Herrings](#a-disc-full-of-red-herrings)
  - [Finding the Real Binary](#finding-the-real-binary)
- [Teaching an Old Player New Tricks](#teaching-an-old-player-new-tricks)
  - [Controller Mapping](#controller-mapping)
  - [Writing a Maple Bus Protocol Swap in 304 Bytes](#writing-a-maple-bus-protocol-swap-in-304-bytes)
- [Going Deeper: Code Caves and SH4 Assembly](#going-deeper-code-caves-and-sh4-assembly)
  - [Where to Put New Code in a Binary You Cannot Recompile](#where-to-put-new-code-in-a-binary-you-cannot-recompile)
  - [The VMU Icon Problem](#the-vmu-icon-problem)
  - [The Auto-Advance Saga](#the-auto-advance-saga)
- [Cleanup and Enhancements](#cleanup-and-enhancements)
  - [Fixing the "Engrish"](#fixing-the-engrish)
  - [Better Default Picture Settings](#better-default-picture-settings)
- [Reliability Fixes in 1.1](#reliability-fixes-in-11)
  - [The boot guard was applied in only one place](#the-boot-guard-was-applied-in-only-one-place)
  - [The analog stick was sampled twice per frame](#the-analog-stick-was-sampled-twice-per-frame)
  - [The VMU icon write could hang the console](#the-vmu-icon-write-could-hang-the-console)
  - [The VMU response buffer was misaligned](#the-vmu-response-buffer-was-misaligned)
  - [What is still open](#what-is-still-open)
- [Building the Disc: The CDI Patching Pipeline](#building-the-disc-the-cdi-patching-pipeline)
- [What DreamMovie Still Cannot Do](#what-dreammovie-still-cannot-do)

---

## Current Version

DreamMovie "UNLOCKED" is currently at version [1.1](DreamMovie.UNLOCKED.v1.1.cdi).

## Changelog

- **Version 1.1 (2026-08-30)**
  - Input translation no longer runs before the first Maple transfer completes. Buttons are active-low, so the zeroed response buffer read as every button held at once during the first frames after boot.
  - Analog stick direction is now sampled once per frame instead of being read twice from the live DMA buffer, so the emitted bitmask and the auto-repeat timer can no longer disagree within a single frame.
  - The VMU icon transfer no longer spins waiting for the Maple bus. It retries on the next frame instead, removing an unbounded wait that had no timeout.
  - The VMU response buffer is aligned to 32 bytes, matching the alignment the controller buffers already used.
  - Documentation corrected against the shipped binary. See [Reliability Fixes in 1.1](#reliability-fixes-in-11).
  - Patching tools rewritten around an ISO 9660 name lookup instead of a content-signature search that could silently patch the wrong texture. Every write is now verified before it reaches disk, and the tools ship with a test suite. See [`custom_tools/README.md`](custom_tools/README.md).
- **Version 1.0 (2026-04-05)**
  - Initial public release.
  - Dongle check fully bypassed.
  - Standard Dreamcast controller support with complete button mapping.
  - VMU LCD icon display on boot.
  - OSD text and texture cleanup.
  - Improved default picture settings.

## Changes in This Fork

Upstream is [DerekPascarella/DreamMovie-UNLOCKED](https://github.com/DerekPascarella/DreamMovie-UNLOCKED) at version 1.0. This fork changes 85 bytes of `MSL.OUT`, rewrites the patching tools, and corrects the parts of this document that did not match the shipped binary. What follows is the complete difference.

| Area | 1.0 | This fork |
|---|---|---|
| Boot-time input guard | auto-advance wrapper only | translation routine and analog path as well |
| Analog sampling | twice per frame from the live DMA buffer | once, held in `r6` |
| VMU icon wait | unbounded spin on `SB_MDST` | single check, retries next frame |
| VMU response buffer | `0x0C01F094`, 20 bytes off alignment | `0x0C01F0A0`, 32-byte aligned |
| File lookup inside the CDI | second `GBIX` match, by sort order | ISO 9660 root directory, by name |
| Sub-header test | `== 0x08` in steps 1 to 3, masked in step 4 | masked everywhere |
| Write ordering | steps 2 and 3 wrote, then verified | verified in memory, then written |
| Extent bounds | unchecked | refused when outside the image |
| Step 4 post-write check | 10 sectors | every repaired sector |
| Artifact identity | none | `artifacts.manifest.json`, SHA-256 decides |
| Tests | none | 28 |
| Tool size | 874 lines across four scripts | 142 lines of entry points plus a 434-line library |
| CI | none | tests on every push, plus a guard against committing a disc image |
| Releases | manual | semantic-release from Conventional Commits |
| Dependency updates | none | Dependabot for Actions, npm and pip |

### The SH4 patches

Seven regions change. Byte counts below are the differing bytes only, so a two-byte instruction whose low half is unchanged counts as one. Addresses are RAM at load base `0x8c006800`; file offsets are into `MSL.OUT`.

#### 1. Bound the VMU icon wait

`0x8C01EC9C`, file `0x1849C`, 1 byte, `FC` to `06`.

```asm
; Before. The displacement points back to 0x8c01ec98, so the routine spins
; on SB_MDST until the Maple bus reports idle. Nothing bounds the loop, and
; the dongle watchdog that this patch set removed was the only timeout the
; binary had. A bus that never clears hangs the console on the first frame.

8c01ec96  07 d2   mov.l  @(0x07,PC),r2   ; r2 = 0xA05F6C18, SB_MDST
8c01ec98  22 60   mov.l  @r2,r0          ; read DMA status
8c01ec9a  08 20   tst    r0,r0           ; T = 1 when the bus is idle
8c01ec9c  fc 8b   bf     0x8c01ec98      ; busy: branch back, forever

; After. Same test, branch forward to the rts instead. The one-shot flag at
; 0x8c01ed30 is left clear, so the write is attempted again next frame.

8c01ec9c  06 8b   bf     0x8c01ecac      ; busy: return, retry next frame
```

#### 2. Route the translation entry through a guard

`0x8C01ED50`, file `0x18550`, 1 byte, `74` to `34`.

This literal feeds the `jmp` that the dead dongle-decoder entry uses to reach the controller translation routine.

```asm
8c01ed48  01 d0   mov.l  @(0x01,PC),r0   ; r0 = translation entry point
8c01ed4a  2b 40   jmp    @r0
8c01ed4c  09 00   nop

8c01ed50          .long  0x8C01EE74      ; before: straight into the routine
8c01ed50          .long  0x8C01EE34      ; after:  through the guard below
```

#### 3. The pre-transfer guard

`0x8C01EE34`, file `0x18634`, 61 bytes. The space was a debug routine that formatted two words through `%08X %08X` and that nothing referenced.

```asm
; Buttons are active-low, so an all-zero snapshot means every button held.
; That is the state of the buffer before the first Maple transfer lands.
; The guard either hands control to the real routine or reports no input.

8c01ee34  08 d4   mov.l  @(0x08,PC),r4   ; r4 = 0x8C098200, button snapshot
8c01ee36  42 61   mov.l  @r4,r1          ; r1 = buttons and triggers
8c01ee38  18 21   tst    r1,r1           ; T = 1 when no transfer has landed
8c01ee3a  02 89   bt     0x8c01ee42      ; nothing yet: report an idle pad
8c01ee3c  07 d0   mov.l  @(0x07,PC),r0   ; r0 = 0x8C01EE74
8c01ee3e  2b 40   jmp    @r0             ; tail-jump into the translation
8c01ee40  09 00   nop                    ; delay slot

; No data. Clear every piece of state the translation routine would have
; written, so the first real frame sees a clean edge history rather than a
; phantom release of fifteen buttons.

8c01ee42  00 e0   mov    #0,r0
8c01ee44  01 14   mov.l  r0,@(4,r4)      ; current IR bitmask
8c01ee46  02 14   mov.l  r0,@(8,r4)      ; previous IR bitmask
8c01ee48  03 14   mov.l  r0,@(12,r4)     ; rising-edge bitmask
8c01ee4a  43 63   mov    r4,r3
8c01ee4c  10 73   add    #16,r3          ; r3 = 0x8C098210
8c01ee4e  00 23   mov.b  r0,@r3          ; analog auto-repeat counter
8c01ee50  31 80   mov.b  r0,@(1,r3)      ; analog previous direction
8c01ee52  0b 00   rts                    ; r0 is 0, the empty bitmask
8c01ee54  09 00   nop

8c01ee56  09 00   nop                    ; pad to 4-byte literal alignment
8c01ee58          .long  0x8C098200      ; snapshot base
8c01ee5c          .long  0x8C01EE74      ; translation routine
8c01ee60          .zero  20              ; unused cave space
```

Register use stays inside the caller-saved set, `r0` through `r4`, and the routine makes no call, so `PR` is untouched.

#### 4. Sample the analog stick once

`0x8C01EF00`, file `0x18700`, 14 bytes.

The axis byte was read from the uncached DMA receive buffer here and again at `0x8C01EF24`. A transfer landing between the two reads let the emitted direction and the auto-repeat timer disagree inside one frame.

```asm
; Before.

8c01eefc  33 50   mov.l  @(12,r3),r0     ; r0 = recv[3], analog word
8c01eefe  0c 60   extu.b r0,r0           ; r0 = X axis
8c01ef00  40 e3   mov    #64,r3
8c01ef02  06 33   cmp/hi r0,r3           ; T = 64 > X, stick pushed left
8c01ef04  01 8b   bf     0x8c01ef0a
8c01ef06  2c d3   mov.l  @(0x2c,PC),r3   ; r3 = 0x200, rewind
8c01ef08  3b 22   or     r3,r2
8c01ef0a  c0 e3   mov    #-64,r3         ; two instructions to build 0xC0
8c01ef0c  3c 63   extu.b r3,r3

; After. Stashing the axis in r6 costs one slot, recovered by loading 0xC0
; from a literal instead of building it. The literal slot at 0x8c01efb4 was
; free because the pool held 0x8C099BE8 twice.

8c01ef00  03 66   mov    r0,r6           ; hold the X axis for the repeat timer
8c01ef02  40 e3   mov    #64,r3
8c01ef04  06 33   cmp/hi r0,r3
8c01ef06  01 8b   bf     0x8c01ef0c
8c01ef08  2b d3   mov.l  @(0x2b,PC),r3   ; r3 = 0x200, rewind
8c01ef0a  3b 22   or     r3,r2
8c01ef0c  29 d3   mov.l  @(0x29,PC),r3   ; r3 = 0xC0, from the freed literal
```

#### 5. Reuse the held sample

`0x8C01EF24`, file `0x18724`, 8 bytes.

```asm
; Before. A second trip to the live receive buffer.

8c01ef24  23 d3   mov.l  @(0x23,PC),r3   ; r3 = &0x8C099BE8
8c01ef26  32 63   mov.l  @r3,r3          ; r3 = 0xAC0993E0, recv buffer
8c01ef28  33 50   mov.l  @(12,r3),r0     ; r0 = recv[3], re-read
8c01ef2a  0c 60   extu.b r0,r0

; After. The value from the first read, so both halves see one sample.

8c01ef24  63 60   mov    r6,r0
8c01ef26  09 00   nop
8c01ef28  09 00   nop
8c01ef2a  09 00   nop
```

#### 6. Repurpose the duplicated literal

`0x8C01EFB4`, file `0x187B4`, 4 bytes.

```asm
8c01efb0          .long  0x8C099BE8      ; still read by 0x8c01eef8
8c01efb4          .long  0x8C099BE8      ; before: duplicate, only reader removed
8c01efb4          .long  0x000000C0      ; after:  right-deflection threshold
```

#### 7. Align the VMU response buffer

`0x8C01EFC4`, file `0x187C4`, 1 byte, `94` to `A0`.

Word `+0x04` of the Maple command block in Cave 4 is the physical receive pointer. Every other Maple buffer in the patch set is 32-byte aligned; this one was not.

```asm
8c01efc0          .long  0x80000033      ; last entry, 51 transfer words
8c01efc4          .long  0x0C01F094      ; before: 20 bytes off a boundary
8c01efc4          .long  0x0C01F0A0      ; after:  aligned, 28 bytes of headroom
8c01efc8          .long  0x3200010C      ; 50 data words, Block Write to A1
8c01efcc          .long  0x04000000      ; function type LCD
```

Both addresses sit in the dead region between the icon bitmap and the live `FUN_8c01f0bc`. A Block Write acknowledgement is one word, so 28 bytes is enough.

### The patching tools

The four numbered scripts kept their names and their order. Everything under them changed.

Locating a file no longer depends on sort order. Steps 2 and 3 used to scan for `GBIX` headers matching a pixel format and take the second hit, which worked because `BACK.PVR` and `DISK.PVR` happen to precede `LOGO.PVR` and `FLAG.PVR` on this disc. When the candidate list came back with one entry the script printed a warning and patched it anyway, and that single entry is by construction the sibling texture. Setting the end-of-file bit on one sub-header is enough to trigger it, because steps 1 to 3 compared the sub-header to `0x08` exactly while step 4 masked with `0x28` correctly. Files are now found by reading the ISO 9660 primary volume descriptor, deriving the logical-to-physical LBA offset from the sector that identifies itself as the root extent, and looking the name up.

Four conditions must hold before any byte is written: the name resolves to one file, the size in the directory record matches the replacement, every sector of the extent is Mode 2 Form 1 and inside the image, and the data area carries the expected signature, `SDRV` or `GBIX`. Steps 2 and 3 previously wrote the file to disk and verified afterwards, so a failed verification left a corrupt image behind and `exit 1`. Verification now runs against the in-memory buffer, which puts it before the write rather than after.

Step 4 re-reads every sector it repaired instead of a ten-sector sample, and refuses to write at all if any sector fails to become self-consistent.

`artifacts.manifest.json` records size, CRC32, SHA-1 and SHA-256 for every file the pipeline reads or produces. SHA-256 decides; the other three are published for cross-referencing against community databases. The source disc is user-supplied and is not distributed here, so only its length is enforced, derived from the fact that patching never changes file length. Its SHA-256 field is `null` and filling it in is the most useful thing a holder of an original disc can contribute.

Shared logic moved into `dreammovie.py`. `find_patched_cdi` had been copy-pasted three times and the two texture scripts were 200 lines each differing in eighteen. Ordering by modification time was replaced by ordering by filename, which is already chronological and survives a file copy.

### Documentation corrections

Five statements in this document did not describe the shipped binary:

- The translation routine was given as 138 bytes at `0x8c01ee2a`. It is 304 bytes at `0x8c01ee74`, plus a 28-byte literal pool. `0x8c01ee2a` falls inside the literal `0x01002009` and nothing references it.
- The published translation assembly used `not r3,r3`, a `shlr16`, and `bt` to skip. The binary contains none of those and tests active-low bits directly with `bf`.
- The Cave 4 table was shifted by one word. It described `+0x00` as the receive pointer and `+0x04` as padding; `+0x00` is the DMA control word `0x80000033` and `+0x04` is the receive pointer. The control word was not mentioned.
- Frame constants were given in wire order in one place and stored order in another, so two of the three would be written backwards by anyone following along.
- The auto-advance listing loaded its mask from a literal pool. The binary computes it with `mov #8`, `shll8`, `not`.

### Repository

`.gitignore` now covers disc images, which were previously untracked but unignored, and CI fails the build if one is ever committed. `custom_tools/README.md` holds the sector layout, the identity rules and the test instructions that used to live in per-script header comments. The EDC and ECC routines carry an SPDX header recording that they derive from `ecm.c` by Neill Corlett under GPL-3.0.

---

## Credits

- **Derek Pascarella (ateam)**
  - Reverse engineering, SH4 assembly patching, controller input implementation, OSD/texture edits, tooling.
- **Chris Daioglou (dreammods)**
  - Custom Maple bus decoder that provided critical early clues about the dongle's communication protocol.

---

## How to Use

### Controls

Users must connect their controller in Port A for DreamMovie to recognize it (see more in the [Writing a Maple Bus Protocol Swap in 304 Bytes](#writing-a-maple-bus-protocol-swap-in-304-bytes) section).

For information on how the original IR remote has been mapped to a standard Dreamcast controller, see the [Controller Mapping](#controller-mapping) section.

Note that when in the playback options menu (opened with the Y button), pressing either left or right on the D-Pad is used to confirm a selection. In the track selection menu (opened with the Start button), the A button is used to play a VCD track.

### Burning to Disc

1. Download the [latest release CDI](https://github.com/DerekPascarella/DreamMovie-UNLOCKED/releases).
2. Burn to CD-R with software like DiscJuggler, ImgBurn, or similar.
3. Boot Dreamcast console with DreamMovie UNLOCKED disc in GD-ROM drive.
4. Swap in VCD disc at the title screen.

### Using an Optical Drive Emulator (GDEMU)

GDEMU users are encouraged to use my [openMenu Virtual Folder Bundle](https://github.com/DerekPascarella/openMenu-Virtual-Folder-Bundle) package. Accordingly, the instructions below are written with that package in mind.

1. Download the [latest release CDI](https://github.com/DerekPascarella/DreamMovie-UNLOCKED/releases).
2. Add the CDI to your GDEMU SD card using GD MENU Card Manager.
3. Add one or more VCD disc images to your SD card sequentially after DreamMovie (e.g., if DreamMovie is in slot `23`, place your first VCD disc in slot `24`). Note that as of version 1.5.2, GD MENU Card Manager will automatically convert any CUE-based disc images to a GDEMU-compatible format.
4. Ensure that the Title and Serial values for DreamMovie plus subsequent VCD discs are identical.
5. Ensure that DreamMovie's disc number/count is `1/X`, where `X` represents the total number of discs.
6. Save your SD card.
7. After launching the first disc (i.e., DreamMovie), press GDEMU's disc-swap button at the DreamMovie title screen to cycle to the first disc in the VCD set.
8. If watching a multi-disc VCD and you're prompted to insert the next disc, press the GDEMU's disc-swap button to cycle to the next VCD disc.

Note that you can create as many of these DreamMovie + VCD disc sets as desired on your SD card. Simply repeat steps 3-5 for each.

If looking for a clear example, a typical two-disc VCD (e.g., "Metropolis") would start with DreamMovie as disc `1/3` using the Title value "Metropolis" and a custom Serial value like `VCDMETR`. The first VCD disc for the film would be marked as disc `2/3` and share the same Title and Serial values ("Metropolis" and `VCDMETR`, respectively), and so on.

| Contents | Title | Disc Number | Serial |
|---|---|---|---|
| DreamMovie | Metropolis | 1/3 | VCDMETR |
| Metropolis VCD (Disc 1) | Metropolis | 2/3 | VCDMETR |
| Metropolis VCD (Disc 2) | Metropolis | 3/3 | VCDMETR |

### Using an Optical Drive Emulator (MODE)

1. Download the [latest release CDI](https://github.com/DerekPascarella/DreamMovie-UNLOCKED/releases).
2. Create a folder on your MODE's storage device with the name of your choosing (e.g., "DreamMovie (UNLOCKED v1.0)") and copy the CDI into it.
3. Copy any number of VCD discs to your MODE's storage device in the folder(s) of your choosing (e.g., folders named "Metropolis - Disc 1" and "Metropolis - Disc 2").
4. Once booted to the MODE menu, place cursor over the DreamMovie disc and hold the A button.
5. In the menu that appears, select "Add Disc to Queue."
6. Place cursor over one or more VCD discs and add those to the queue as well.
7. Once complete, hold the A button to bring up the same menu, then select "Launch Current Queue."
8. After launching, press the MODE's disc-swap button at the DreamMovie title screen to cycle to the first disc in the VCD queue.
9. If watching a multi-disc VCD and you're prompted to insert the next disc, press the MODE's disc-swap button to cycle to the next VCD disc in the queue.

### Using an Optical Drive Emulator (USB-GDROM)

Note that there is [a report](https://github.com/DerekPascarella/DreamMovie-UNLOCKED/issues/2) that USB-GDROM won't boot the DreamMovie CDI. Unfortunately, I have no way of rebuilding the disc image (see the [Building the Disc: The CDI Patching Pipeline](https://github.com/DerekPascarella/DreamMovie-UNLOCKED?tab=readme-ov-file#building-the-disc-the-cdi-patching-pipeline) section) in an attempt to produce something the device plays nicely with, so support from its creator, MNEMO, is the only option for a path forward.

1. Download the [latest release CDI](https://github.com/DerekPascarella/DreamMovie-UNLOCKED/releases).
2. Create a folder on your USB-GDROM's storage device with the name of your choosing (e.g., "DreamMovie (UNLOCKED v1.0)") and copy the CDI into it.
3. Copy any number of VCD discs to your USB-GDROM's storage device in the folder(s) of your choosing (e.g., folders named "Metropolis - Disc 1" and "Metropolis - Disc 2").
4. Once booted to the USB-GDROM menu, place cursor over the last VCD disc in the multi-disc set to be watched and press the X button. After that, place the cursor on the next to last disc in the set and press the X button. Repeat until you've cycled from the last disc to the first disc. If watching only a single-disc VCD, you only need to press the X button while cursor is on that disc.
5. Place cursor over the DreamMovie entry and launch the queue by pressing the A button.
6. At the DreamMovie title screen, open the drive lid and close it to cycle to the first VCD disc in the multi-disc set (or just the single-disc VCD) to be watched.
7. If watching a multi-disc VCD and you're prompted to insert the next disc, open the drive lid and close it to cycle to the next VCD disc in the queue.

---

## MP3 Support Confusion

Why am I confused? It's simple, really...

As a kid, I am almost entirely confident I used DreamMovie to play MP3s burned to CD-Rs. The packaging itself touts MP3 support!

However, no matter what I try, I can't get any basic CD-R containing one or more MP3s to be recognized, nor can I get an ISO of said disc to be recognized via any ODE either.

Funny enough, one variant of the DreamMovie packaging (from BearCity) claims SVCD support, which is an outright lie. Does this mean MP3 support is a lie too and I hallucinated the entire childhood tune-rockin' memory?

Maybe, but I don't think so...

That being said, if you can't get your MP3 discs to work, don't feel too badly. More importantly though, if *you can* get one to work, please [reach out to me](https://dreamcastforever.com/?page=contact_information)!

---

## A Personal Note

I was twelve years old when I bought my DreamMovie unit. At the time, the Dreamcast was already fading from store shelves, but for a kid obsessed with imported media, the idea of turning a game console into a VCD player was irresistible. That purchase kicked off what became a lifelong obsession with collecting commercial VCD releases from all over the world.

Fast forward to 2026, and the DreamMovie hardware has become incredibly rare. The IR receiver dongles break, get lost, or simply never show up in the occasional eBay listing. The best VCD playback software the Dreamcast ever saw was locked behind a piece of proprietary plastic that fewer and fewer people still own.

This project started as a "wouldn't it be cool if" thought experiment and turned into untold hours of reverse engineering, SH4 assembly hacking, and more test builds than I care to count. The goal was simple: make DreamMovie work with a standard Dreamcast controller, so that anyone can use it.

---

## What is DreamMovie?

### The Hardware

<img align="right" width="300" src="https://github.com/DerekPascarella/DreamMovie-UNLOCKED/blob/main/title_screen.jpg?raw=true">DreamMovie is an unlicensed SEGA Dreamcast peripheral that turns the console into a VCD (Video CD) and MP3 player. It was released around 2001, sold through outlets like the now-defunct Lik-Sang online store, and for a while was all over eBay. The product was manufactured and distributed under various Chinese company brands, including BearCity and SRC, both of which were known for producing unlicensed console accessories and add-ons during that era.

The package included:
- A proprietary IR receiver that plugs into any controller port
- A small IR remote control (powered by two CR2032 coin cell batteries)
- A self-booting CD-R containing the DreamMovie software

The IR receiver doubles as both an input device (receiving remote control commands) and a hardware dongle (authenticating with the software via challenge-response). Without the receiver plugged in, the software locks up on the title screen.

### The Earlier Version

DreamMovie was not the first attempt at a Dreamcast VCD player. An earlier iteration, commonly referred to as "Dream VCD Player" (its title screen credited "XingHong Electronic Co., Ltd."), existed before it. That version had no IR remote control at all and suffered from serious audio/video synchronization and rendering issues. It did, however, require a controller port dongle to be present in order to operate, the need for which was cracked by the old-school Dreamcast scene release group **Echelon** back in the day, making it freely available. That said, its poor playback quality meant most saw it as nothing but a passing curiosity.

### The Good Version

DreamMovie was the follow-up that got it right. The video playback is clean, the audio stays perfectly in sync, and it handles VCD discs reliably. It is, to this day, the best VCD playback software ever made for the Dreamcast. There is simply nothing else on the platform that comes close.

But it shipped with that dongle and remote requirement, and with these units being unobtanium (or cost prohibitive when found on auction sites), the software became effectively inaccessible to anyone who did not already own one.

Until now...

---

## Locked Behind a Dongle

### How the Protection Worked

The DreamMovie dongle is not just an IR receiver. It is an active authentication device that participates in a continuous challenge-response protocol over the Dreamcast's Maple Bus (the standard peripheral communication bus that controllers, VMUs, and other accessories use).

Here is what happens every frame during normal operation:

1. The software picks a random mode (0 through 3) using a timer-based RNG
2. It constructs a challenge word by combining the mode selector, two secondary keys derived from the random seed, and a 16-bit key value, all packed into a 32-bit word with a `0x40000000` flag
3. It bit-interleaves the challenge through `FUN_8c01f080`, shuffling the data bits into even/odd positions to make the on-wire traffic harder to predict or replay
4. It pre-computes the expected response using one of four XOR formulas (selected by the mode)
5. It sends the challenge to the dongle via Maple DMA
6. The dongle sends back its XOR-encoded answer
7. The software decodes and compares

If the dongle fails to respond correctly more than five times, or if two seconds pass without a valid device on the bus, the software locks out. The error counter resets every 60 seconds (3600 frames), so even intermittent communication glitches are tolerated, but the dongle truly needs to be present and functioning.

### The Challenge-Response Protocol

The challenge word is assembled like this:

```
challenge = (mode << 27) | (tertiary_key << 24) | (secondary_key << 16) | key_seed | 0x40000000
```

Four XOR decode modes handle the response. Each mode picks different bytes from the two response words and XORs them with different halves of the key. For example, Mode 0:

```
decoded = (resp1_byte3 XOR key_high) | (resp1_byte2 XOR key_high) |
          (resp0_byte1 XOR key_low)  | (resp0_byte2 XOR key_low)
```

The other three modes shuffle which bytes get XOR'd and which pass through raw, making it impractical to fake responses without knowing the algorithm.

This is a well-designed protection for a 2001-era consumer product. It is not trivially replayable, it is not a static key check, and the randomized mode selection with bit interleaving makes bus sniffing alone insufficient to clone the dongle.

In short, it's borderline insane that a $25 unlicensed media player for the Dreamcast went to such lengths to thwart "unauthorized" use of its software, but I must say that Chris and I are both impressed!

---

## Breaking In

### First Clues

The first real breakthrough came from Chris Daioglou, who built a custom Maple bus decoder capable of capturing and analyzing the raw traffic between the Dreamcast and the dongle. His work made it possible to observe the challenge-response exchanges in flight and understand the communication pattern: the software was sending structured commands and expecting structured replies, not just polling for a device presence flag.

Armed with that knowledge, I turned to the disassembly.

### A Disc Full of Red Herrings

Before even reaching the binary, the disc itself throws up some obstacles. The DreamMovie disc's file listing looks like this:

```
┌── 0GDTEX.PVR
├── 1ST_READ.BIN
├── BACK.PVR
├── CUBE
├── DCVCD.EXE
├── DISK.PVR
├── FLAG.PVR
├── IP.BIN
├── LOGO.PVR
├── MANATEE2.DRV
├── MANATEE.DRV
├── MP210R.MLT
├── MSL.OUT
├── SEGA.PCX
└── WINCE
    ├── ARIAL.TTF
    ├── ARMCOM.DRV
    ├── D3DIM.DLL
    ├── DDHAL.DLL
    ├── DDI.DLL
    ├── DDRAW.DLL
    ├── DINPUTX.DLL
    ├── DSOUND.DLL
    ├── MAPLEDEV.DLL
    ├── MAPLE.DLL
    ├── MMTIMER.DLL
    ├── OLEAUT32.DLL
    ├── PLATUTIL.DLL
    ├── SNDCORE.DLL
    ├── TIMER.DLL
    ├── TOOLHELP.DLL
    ├── WDMLIB.DLL
    ├── WDMOEM.DLL
    └── WSEGACD.DLL
```

See that `WINCE` directory full of DirectDraw, DirectSound, and Maple DLLs? See the `DCVCD.EXE` (a genuine Windows CE PE32 binary, by the way)? It all screams "this is a Windows CE application." A prospective reverse engineer would reasonably look at `DCVCD.EXE` first, load it into a disassembler expecting DreamMovie's SH4 WinCE code, and end up chasing a dead end.

None of it is functional. The Windows CE files are decoys.

In fact, I'm fairly confident that even `1ST_READ.BIN` itself is a decoy too (see the [Building the Disc: The CDI Patching Pipeline](#building-the-disc-the-cdi-patching-pipeline) section).

### Finding the Real Binary

The actual software lives in `MSL.OUT`, a 472,076-byte binary loaded into Dreamcast RAM at address `0x8c006800`. It's a standard Katana SDK (not Windows CE) application, built with the SEGA development libraries and CRI Middleware. The file starts with an `SDRV` container header that embeds a copy of the ARM7 AICA sound driver (`manatee.drv`), followed by the SH4 executable code starting at file offset `0x9800` (which takes us to the typical base address of `0x8c010000`).

To find it, I used one of my common tricks: boot the game in an emulator that has a debugger, pause at some arbitrary moment during "this is the area I want to see" execution, then look at what instruction the debugger stopped on. From there, it's just a matter of finding what file contains the byte array representing that visible series of instructions.

With the real executable identified, Ghidra handles SH4 disassembly pretty well, especially after you figure out that `0x8c006800` is the base address for `MSL.OUT` (something I was able to calculate thanks to a debugger and its reported memory addresses for instructions). After that, it was a matter of finding the dongle check code, understanding how IR remote input reached the rest of the application, and figuring out how to replace the whole pipeline.

---

## Teaching an Old Player New Tricks

The core challenge was this: the DreamMovie binary has zero code for reading a standard Dreamcast controller. It was never designed for one. The only input path in the entire application flows through the IR dongle's Maple responses, decoded through the challenge-response XOR logic described above. Every button press, every menu navigation, every play/pause/mute/etc. command enters the system as a decoded bitmask from that dongle protocol.

The solution was to replace the dongle communication with standard controller polling, and translate the controller's button format into the IR remote bitmask format that the rest of the application already understands. The application's button handler (`FUN_8c01553c`) dispatches on IR bitmask values through a large binary search tree. If we can produce the right bitmask values from a controller, the entire rest of the application works without (much) modification.

### Controller Mapping

The IR remote has 13 functional buttons (excluding PBC, which is dead code anyway). A standard Dreamcast controller has roughly 15 usable inputs: A, B, X, Y, Start, D-Pad (four directions), Analog stick (four directions), and L/R analog triggers. Plenty of room to map!

| Controller | Remote Function |
|---|---|
| **D-Pad Up** | Volume up, menu navigation |
| **D-Pad Down** | Volume down, menu navigation |
| **D-Pad Left** | Shift audio balance to the left, menu navigation, confirm |
| **D-Pad Right** | Shift audio balance to the right, menu navigation, confirm |
| **A** | Pause / Play |
| **B** | Mute |
| **X** | Sound channel toggle for dual-language VCDs |
| **Y** | Playback options menu |
| **Start** | Track selection menu |
| **L Trigger** | Previous track |
| **R Trigger** | Next track |
| **Analog Left** | Rewind (press or hold) |
| **Analog Right** | Fast-forward (press or hold) |

### Writing a Maple Bus Protocol Swap in 304 Bytes

The translation routine lives at address `0x8c01ee74` (file offset `0x18674`), occupying 304 bytes of code plus a 28-byte literal pool in what used to be the dongle response decoder. Instead of XOR-decoding a cryptographic response, it reads raw controller data from the Maple DMA response buffer.

Every poll copies response word 2, which carries the digital buttons and both analog triggers, into a snapshot at `0x8C098200`. The translation routine reads that snapshot rather than the live DMA buffer, so a transfer landing mid-frame cannot change the value under it.

Here is the core of the translation logic, in SH4 assembly:

```asm
; Read the button snapshot. Buttons are active-low, so a set bit means
; released and there is no need to invert the word first.
mov.l  @(disp,PC),r4      ; r4 = 0x8C098200 (snapshot base)
mov.l  @r4,r1             ; r1 = buttons + triggers
mov    r1,r0
mov    #0,r2              ; r2 = IR bitmask accumulator (starts at 0)

; Example: D-Up (bit 4) -> IR bitmask 0x400000
tst    #0x10,r0           ; T = 1 when the bit is clear, meaning pressed
bf     skip_dup           ; bit set, so not pressed: skip
mov    #64,r3
shll16 r3                 ; r3 = 0x400000
or     r3,r2              ; accumulate into IR bitmask

skip_dup:
; ... repeat for each of the button mappings ...
```

Each button follows the same pattern: test a bit, branch if not pressed, load the corresponding IR bitmask constant from a literal pool, OR it into the accumulator. After all buttons are processed, the accumulated bitmask is stored where the rest of the application expects to find it. The entire input path, from Maple DMA to the button handler's binary search tree, works exactly as if an IR remote had been used.

To make this work, two other patches are also needed.

The dongle handshake function (`FUN_8c01ed58`) normally scans all four controller ports looking for a device that responds with `0x20888888` (the dongle's device ID). A standard controller will never respond with this, so the handshake is stubbed to **hardcode Port A (users must connect their controller to the first port)**.

The challenge generator is replaced entirely by a polling routine at `0x8c01ed7c`. Instead of building a cryptographic challenge with random keys and bit interleaving, it programs the Maple registers once and then sends a standard "Get Condition" command every frame.

Values below are shown as they sit in memory, little-endian, which is the form a patcher writes. Reverse the bytes to read them as Maple wire fields.

```
Command table +0x00: 0x80000002  (last entry, 3 transfer words)
Command table +0x04: 0x0C0993E0  (receive buffer, physical, 32-byte aligned)
Frame word 0:        0x01002009  (cmd 0x09 Get Condition, recipient 0x20 = port A, 1 data word)
Frame word 1:        0x01000000  (function type = controller)
```

One-time register setup, guarded by a null check on the send-buffer pointer:

```
SB_MSYS   (0xA05F6C80) = 0xC3500000   timeout 50000, sending rate 0
SB_MDAPRO (0xA05F6C8C) = 0x6155404F   security code plus a range covering all 16 MB
SB_MDTSEL (0xA05F6C10) = 0x00000000   software trigger
SB_MDEN   (0xA05F6C14) = 0x00000001   enable
```

This is the same command the Dreamcast BIOS sends when polling a controller. Response word 2 carries the digital buttons and both analog triggers and is copied into the snapshot at `0x8C098200`. Response word 3 carries the analog stick axes.

Before triggering a new transfer the routine checks `SB_MDST` (`0xA05F6C18`) and returns without polling if a transfer is still running, so it never blocks the frame.

---

## Going Deeper: Code Caves and SH4 Assembly

### Where to Put New Code in a Binary You Cannot Recompile

A recurring problem when patching a compiled binary is: where do you put new code? You typically cannot make the file bigger, and you cannot relink the binary. Every byte of new functionality has to fit inside the existing binary's footprint.

The answer: **code caves**. When we replaced the dongle check with controller polling, we killed the challenge generator, the response decoder, the handshake scanner, and the dongle watchdog timer. All that dead code became available real estate.

Below is a map of all such code caves.

| Cave | RAM Address | File Offset | Size | Contents |
|---|---|---|---|---|
| Cave 1 | `0x8c01ec8c` | `0x1848C` | 128 bytes | VMU icon wrapper (52B) + auto-advance wrapper (56B) |
| Cave 2 | `0x8c01ed30` | `0x18530` | 24 bytes | Flag byte storage + padding |
| Cave 3 | `0x8c01ed60` | `0x18560` | 28 bytes | Trampoline code |
| Cave 5 | `0x8c01ee34` | `0x18634` | 64 bytes | Pre-transfer guard (44B) + 20 bytes still free |
| Cave 4 | `0x8c01efc0` | `0x187C0` | 252 bytes | VMU DMA command block + icon bitmap + response buffer |

Cave 5 was a leftover debug routine that printed two hex words through a `%08X %08X` format string. Nothing referenced it, so it was reclaimed in 1.1.

The old challenge generator body alone freed up 275 bytes of contiguous space. Combined with the stubbed handshake and watchdog functions, there was enough room for an entirely new feature: VMU icon support!

### The VMU Icon Problem

<img align="right" width="200" src="https://github.com/DerekPascarella/DreamMovie-UNLOCKED/blob/main/vmu.jpg?raw=true">With a standard controller connected, there is now typically a VMU sitting in its socket, staring blankly at the user. All Dreamcast software worth its salt displays a custom icon on the VMU's 48x32 monochrome LCD (except "Death Crimson 2", but I fixed that problem with my English translation patch too). DreamMovie, having been designed for an IR remote with no VMU, does nothing.

The obvious solution would be to call `_pdVmsLcdWrite`, the standard SEGA PD (Peripheral Driver) library function for writing to VMU screens. The function exists in the binary (DreamMovie links the full PD library, v1.46). There is just one problem: the PD library was never initialized. Without initialization, the PD library's internal state structures are all zeroed out, its DMA ring is dormant, and calling any of its peripheral functions would crash.

Initializing the PD library properly would require calling `_pdGunSetCallback`, which calls `_kdInitSystem`, which sets up the entire Maple bus driver stack, DMA buffers, interrupt handlers, and port management. Bringing all of that to life inside a running binary, without breaking the custom Maple DMA polling we just set up for controller input, was not feasible.

So I went lower. Much lower.

The solution was to build a raw Maple DMA Block Write command by hand, embed it directly in the binary, and trigger it with a one-shot wrapper. The complete 212-byte DMA command block sits in Cave 4 and includes:

Values are shown as stored in memory, little-endian.

| Offset | Contents |
|---|---|
| `+0x00` | `0x80000033` (DMA control word: last entry, 51 transfer words) |
| `+0x04` | `0x0C01F0A0` (receive buffer, physical, 32-byte aligned) |
| `+0x08` | `0x3200010C` (frame header: 50 data words, Port A to VMU slot 1, cmd = Block Write) |
| `+0x0C` | `0x04000000` (function type: LCD) |
| `+0x10` | `0x00000000` (partition 0, block 0) |
| `+0x14` | 192 bytes of icon bitmap data (48x32, 1 bit per pixel) |

The receive buffer sits in the 28 bytes of dead space between the end of the bitmap and the live `FUN_8c01f0bc`. A Block Write acknowledgement is a single header word, so it fits with room to spare. In 1.0 that pointer was `0x0C01F094`, which is 20 bytes off a 32-byte boundary while every other Maple buffer in the patch was aligned. It was moved to the next boundary in 1.1.

The wrapper function in Cave 1 checks a one-shot flag byte (in Cave 2). When the flag is clear it reads `SB_MDST` and returns immediately if a transfer is already running, so the icon write simply retries on the next frame. Otherwise it writes the DMA start address to the Maple DMA control register (`0xA05F6C04`), sets the trigger bit (`0xA05F6C18`), and sets the flag so it never fires again. One raw DMA transaction, no SDK functions, no library initialization. The icon appears on the VMU and stays there.

Getting the command byte right was its own adventure. The initial implementation used command `0x0B` (Block Read). Seven failed test iterations later, I spoke with Chris, who set me straight on some Maple protocol details that I was horribly misunderstanding: Block Write is command `0x0C`, not `0x0B`! A one-digit mistake cost me hours of debugging.

### The Auto-Advance Saga

VCD discs can contain multiple video files (tracks). A proper VCD player, when it reaches the end of one track, should automatically start playing the next one. DreamMovie has this feature built in. When the dongle check was replaced with controller input, auto-advance inexplicably broke.

It took a long time to figure out why.

DreamMovie uses bit `0x800` in its player state word as a monitoring gate. Here is how the lifecycle is supposed to work:

```
BOOT:       Init sets bit 0x800 (gate CLOSED, monitoring blocked)
                |
USER PRESSES PLAY (via dongle):
            Dongle response processing clears bit 0x800 (gate OPEN)
                |
TRACK ENDS: Monitoring path checks FUN_8c017298 (more tracks?)
            If yes: FUN_8c01f0bc starts next track
            If no:  Re-sets bit 0x800 (gate CLOSED again)
                |
DISC SWAP:  Init runs again, bit 0x800 set (safe state)
```

The problem: when we replaced the dongle protocol with controller polling, we also killed the code path that cleared bit `0x800`. The dongle response decoder had a side effect: as part of its normal operation, it would clear that bit when valid input was received. Our replacement controller code faithfully translated button presses into IR bitmasks, but it never touched the state word's monitoring gate. Bit `0x800` stayed set forever. The auto-advance monitoring path checked it every frame, saw the gate was closed, and did nothing.

The fix is a 56-byte wrapper function at `0x8c01ecc0` (Cave 1), inserted into the per-frame execution path via a trampoline hook:

```asm
; Auto-advance wrapper (0x8c01ecc0)
; Called every frame via trampoline at 0x8c01ed60

sts.l  pr,@-r15              ; save return address
mov.l  @(vmu_wrapper),r0     ; r0 = 0x8c01ec8c
jsr    @r0                   ; call VMU wrapper first (piggyback)
nop

mov.l  @(controller_data),r0
mov.l  @r0,r0                ; r0 = button snapshot at 0x8C098200
tst    r0,r0                 ; is it zero? (no transfer has landed yet)
bt     .done                 ; if zero, skip (prevents false trigger on boot)

tst    #0x04,r0              ; test A button (bit 2, active-low: 0 = pressed)
bf     .done                 ; not pressed, skip

mov.l  @(player_struct),r0
mov.l  @r0,r0                ; r0 = player struct pointer
mov.l  @(0x08,r0),r3         ; r3 = state word
mov    #8,r1
shll8  r1                    ; r1 = 0x0800
not    r1,r1                 ; r1 = 0xFFFFF7FF
and    r1,r3                 ; clear bit 0x800 (open the gate)
mov.l  r3,@(0x08,r0)         ; write back

.done:
lds.l  @r15+,pr              ; restore return address
rts
nop
```

The zero-data guard (`tst r0,r0` / `bt .done`) is critical. On the very first frame after boot, the controller DMA has not yet executed, so the data buffer contains `0x00000000`. Since the buttons are active-low, all-zeros means "every button pressed," which would falsely detect an A press and open the gate immediately, causing the player to auto-advance on boot before the user has even selected a file. An earlier version without this guard did exactly that.

With the wrapper in place, the lifecycle works again: boot with gate closed, user presses A to start playback, gate opens, auto-advance proceeds normally through multi-file VCDs, and disc swaps reset cleanly.

---

## Cleanup and Enhancements

### Fixing the "Engrish"

DreamMovie was developed in China, and the English text in the UI, while functional, had some rough spots.

**OSD string changes in MSL.OUT:**

| Original | Patched |
|---|---|
| VCD Slowly Play | Slow playback |
| VCD Fast Play | Fast playback |
| VCD picture brightoft | Picture black level |

Several other OSD labels (like "VCD picture size", "VCD picture position") were also cleaned up for consistency, dropping the redundant "VCD" prefix.

In addition, several OSD indicator textures embedded in `FLAG.PVR` (a 512x512px twiddled ARGB4444 PVR texture) were edited to fix awkward wording and improve readability.

There was also one texture that was removed entirely: the PBC indicator icon.

PBC (Playback Control) is a VCD feature for interactive menus. DreamMovie has a PBC toggle button on its remote (the status of which is reflected by a PBC icon on the OSD), but the underlying functionality is completely dead code. The PBC bit gets toggled in memory and the icon renders, but nothing in the playback engine ever reads that bit. Since we had already run out of controller buttons to map, removing the icon was the path of least resistance rather than writing an assembly hack to toggle PBC off by default.

### Better Default Picture Settings

DreamMovie ships with a "brightoft" (brightness offset) filter enabled by default at level 1 out of 14. This filter (which I renamed to "Picture black level") washes out black levels noticeably. The "UNLOCKED" patch changes the default from 1 to 0, disabling the filter. The result is deeper blacks and a more natural-looking picture out of the box.

Users can still adjust this setting through the OSD menus. The new default simply provides a better starting point.

---

## Reliability Fixes in 1.1

Disassembling the shipped `MSL.OUT` at base `0x8c006800` turned up four defects. All four are fixed in 1.1, which changes 85 bytes and leaves the file length untouched.

### The boot guard was applied in only one place

The Auto-Advance Saga above describes this failure and fixes it in one place. On the first frames after boot the response buffer is still zero, buttons are active-low, and zero therefore means every button held at once. The guard that catches it went into the auto-advance wrapper and nowhere else.

The translation routine reads the same buffer and had no such check. Its first two instructions went straight from the load into `tst #16,r0`, so during those frames it produced a bitmask with every button set, and the rising-edge computation that follows turned all of them into fresh presses. The analog path has the same hole: a zeroed axis byte is a full-left deflection, which fires rewind and starts the auto-repeat timer.

The fix is a 44-byte guard in Cave 5. The old entry point now lands there, and it either falls through to the translation routine or, when no transfer has landed yet, returns an empty bitmask after clearing the edge state and the analog repeat counters:

```asm
mov.l  @(snapshot),r4        ; r4 = 0x8C098200
mov.l  @r4,r1
tst    r1,r1
bt     .no_data
mov.l  @(translate),r0       ; r0 = 0x8c01ee74
jmp    @r0
nop

.no_data:
mov    #0,r0
mov.l  r0,@(4,r4)            ; current mask
mov.l  r0,@(8,r4)            ; previous mask
mov.l  r0,@(12,r4)           ; edge mask
mov    r4,r3
add    #16,r3
mov.b  r0,@r3                ; analog repeat counter
mov.b  r0,@(1,r3)            ; analog previous direction
rts
nop
```

One case survives by design. A snapshot of exactly zero is also what a controller reports when every button is held with both triggers released, so that input still reads as "no data". It is not a reachable hand position, and 1.0 already made the same trade in the auto-advance wrapper.

### The analog stick was sampled twice per frame

The stick direction was read straight from the DMA receive buffer at two separate points, once to build the bitmask and once to drive the auto-repeat timer. That buffer is uncached and a transfer can land between the two reads, so a single call could emit "left" while the repeat timer recorded "right" or "centred".

The first read now stashes the axis byte in `r6` and the second reads it back, so both halves of the routine see one sample. The freed instruction slot came from folding `mov #-64,r3` and `extu.b r3,r3` into a single literal load, using a duplicate `0x8C099BE8` entry that the literal pool was carrying twice.

### The VMU icon write could hang the console

The icon wrapper waited for the Maple bus with a spin loop that had no iteration cap and no timeout:

```asm
poll:
mov.l  @r2,r0                ; r2 = SB_MDST
tst    r0,r0
bf     poll                  ; spins forever if the bus never goes idle
```

The dongle watchdog this patch removed had a two-second timeout; the replacement had none. The loop is now a single check that returns and leaves the one-shot flag clear, so the write retries on the next frame instead of blocking inside one:

```asm
mov.l  @r2,r0
tst    r0,r0
bf     .done                 ; bus busy, try again next frame
```

### The VMU response buffer was misaligned

Maple receive buffers are 32-byte aligned. The controller send and receive buffers both were. The VMU response pointer was `0x0C01F094`, which is 20 bytes off a boundary. It is now `0x0C01F0A0`, still inside the same dead region and still clear of `FUN_8c01f0bc` by 28 bytes.

### How 1.1 was verified

Every patched instruction was disassembled and read back, encodings and branch displacements were recomputed, and the rebuilt image was checked sector by sector: 231 of 231 for `MSL.OUT`, 257 of 257 for each texture, and 4378 of 4378 Mode 2 Form 1 sectors carrying a valid EDC and both ECC parities.

Both images were then booted in Flycast against a real BIOS dump. Patched 1.1 reaches the title screen and holds there, which exercises the parts a static read cannot reach: `MSL.OUT` loads, the dongle bypass still passes, the redirected entry point runs through the new guard into the translation routine, and the patched `LOGO.PVR` renders. Unmodified 1.0 was booted the same way as a control and behaves identically.

Flycast's high-level BIOS replacement, `reios`, cannot boot this disc at all and restarts in a loop, because it follows the stock path through the decoy `1ST_READ.BIN` rather than the disc's own bootstrap. That happens identically on an unpatched 1.0 image, so it says nothing about the patch. And booting to the title screen does not exercise the analog sampling fix or the VMU icon path, which need controller input and a VCD loaded.

### What is still open

The icon write fires once and never inspects the response, so a VMU inserted after boot does not get an icon. Checking the acknowledgement needs more room than Cave 1 has left, and the failure is cosmetic.

The title screen still reads "UNLOCKED v1.0". That string is pixels inside `LOGO.PVR`, not text in `MSL.OUT`, so it needs the texture edited and re-injected through step 2 of the pipeline.

---

## Building the Disc: The CDI Patching Pipeline

All of my attempts to rebuild the CDI disc image from scratch (extracting files, modifying them, remastering a new image) produced discs that would not boot. Whether this was due to additional protection mechanisms in the disc structure, subtle sector layout requirements, or something else entirely, the rebuilt images were simply not functional.

I will say though that my high-level analysis of DreamMovie's `IP.BIN` reveals `1ST_READ.BIN` is likely also a decoy, and it has custom code to launch `MSL.OUT` in some way that I can't reproduce with my own standard `IP.BIN`. To be fair though, I didn't try very hard.

You see, good hacking to me *usually* means taking the path of least resistance. As such, the solution was to skip rebuilding the disc image entirely, and instead patch the original CDI image in-place. Four Python scripts handle the complete pipeline (available here in this repository for the curious):

- **`1 - Patch MSL.OUT.py`** reads `DreamMovie.cdi`, replaces `MSL.OUT` sector by sector, and writes a new timestamped image. Sub-headers and EDC/ECC regions are left untouched at this stage.
- **`2 - Patch LOGO.PVR.py`** replaces the 524,320 byte `LOGO.PVR` texture across 257 Mode 2 Form 1 sectors of the newest patched image.
- **`3 - Patch FLAG.PVR.py`** does the same for `FLAG.PVR`.
- **`4 - Fix ECC.py`** runs last, recomputing the EDC (CRC-32) and ECC (Reed-Solomon) checksums for every sector whose stored EDC no longer matches its data. Without this step, some disc burning software treats the edited sectors as damaged and "corrects" them, undoing the patch.

All four share `dreammovie.py`, and `custom_tools/README.md` carries the sector layout, the identity rules, and how to run the tests.

Files are located by walking the ISO 9660 filesystem and looking the name up in the root directory. Through 1.0 they were found by searching for content signatures and taking the second match, which relied on `BACK.PVR` and `DISK.PVR` sorting ahead of `LOGO.PVR` and `FLAG.PVR`. That worked on this disc. One unexpected sub-header byte anywhere in the target extent shrank the candidate list to a single entry, and the script then patched the sibling texture and exited zero. A name lookup has no such failure mode.

Nothing is written until the name resolves to exactly one file, the size recorded in the directory matches the replacement, every sector of the extent is Mode 2 Form 1 and inside the image, and the data area starts with the expected signature. Every write is verified in memory before it reaches disk, so a rejected patch leaves the previous image intact.

`artifacts.manifest.json` records size, CRC32, SHA-1, and SHA-256 for every file the pipeline touches. The source disc is never distributed here and its digest is not yet recorded, so only its length is enforced. Anyone holding a verified vanilla dump can close that gap by filling the field in.

The entire pipeline runs in seconds.

---

## What DreamMovie Still Cannot Do

Even with the "UNLOCKED" patch, DreamMovie has two limitations compared to a typical VCD player (including SEGA Saturn's):

1. **No true PBC (Playback Control) support:** VCD 2.0 PBC enables interactive menus, typically static images with numbered choices that let you jump to specific chapters or segments. DreamMovie has the PBC toggle in its UI, but the underlying playback engine ignores it completely. Discs that rely on PBC menus will play their video content fine, but the menu navigation will not function.

2. **No playback time indicator:** There is no on-screen display showing elapsed time, total duration, or any kind of progress bar. The CRI Sofdec library does expose a `_SFD_GetTime` function that returns the current position in 90kHz PTS (Presentation Timestamp) ticks, so the data is technically available. However, I'm not aware of any API for total duration, and implementing even an elapsed-time-only display would require (by my back-of-the-napkin estimate) roughly 350 bytes of new code spread across multiple fragments of available space, well beyond the comfortable limits of what the remaining code caves can hold.

Despite these limitations, DreamMovie remains the best VCD playback experience available on the Dreamcast, and it is now open to everyone!
