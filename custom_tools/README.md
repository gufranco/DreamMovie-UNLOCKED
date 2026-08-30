# Patching Tools

Four ordered scripts that patch a vanilla DreamMovie CDI in place, plus the shared library they all call. Rebuilding the disc image from extracted files produces something that will not boot, so the pipeline edits sector payloads inside the original image and leaves its structure alone.

Run them in order from this folder:

```
python3 "1 - Patch MSL.OUT.py"
python3 "2 - Patch LOGO.PVR.py"
python3 "3 - Patch FLAG.PVR.py"
python3 "4 - Fix ECC.py"
```

Step 1 reads `DreamMovie.cdi` and writes a new `DreamMovie (Patched YYYYMMDD-HHMMSS).cdi`. Steps 2 through 4 edit the newest patched image in place. The whole run takes a few seconds.

## What each step does

| Step | Reads | Writes |
|---|---|---|
| `1 - Patch MSL.OUT.py` | `MSL.OUT`, `DreamMovie.cdi` | a new timestamped patched image |
| `2 - Patch LOGO.PVR.py` | `LOGO.PVR` | newest patched image, in place |
| `3 - Patch FLAG.PVR.py` | `FLAG.PVR` | newest patched image, in place |
| `4 - Fix ECC.py` | newest patched image | the same image, EDC and ECC repaired |

Steps 1 through 3 leave EDC and ECC stale by design. Step 4 recomputes both for every sector whose stored EDC no longer matches its data. Without it, some burning software treats the edited sectors as damaged and "corrects" them back, undoing the patch.

## Sector layout

The CDI holds headerless Mode 2 Form 1 sectors. The data track does not start at file offset zero, so the alignment is detected rather than assumed.

| Offset in sector | Size | Contents |
|---|---|---|
| `0x000` | 8 | Sub-header, four bytes repeated twice |
| `0x008` | 2048 | User data |
| `0x808` | 4 | EDC, CRC-32 over `0x000` through `0x807` |
| `0x80C` | 172 | ECC P parity |
| `0x8B8` | 104 | ECC Q parity |

EDC uses the reflected polynomial `0xD8018001`. ECC is a Reed-Solomon product code over GF(2^8) with primitive polynomial `0x11D`. For Mode 2 Form 1 the four-byte sector address that Mode 1 would carry is treated as zeros, per ECMA-130.

## How a file is located

Files are found by walking the ISO 9660 filesystem: read the primary volume descriptor, derive the logical-to-physical LBA offset by finding the sector that identifies itself as the root extent, then read the root directory and look the name up.

Earlier versions instead searched for content signatures and took the second match, relying on `BACK.PVR` and `DISK.PVR` sorting before `LOGO.PVR` and `FLAG.PVR`. That worked, but a single unexpected sub-header byte anywhere in the target extent silently reduced the candidate list to one, and the script then patched the sibling texture and exited zero. A name lookup has no such failure mode.

Before any write, a replacement must clear four checks:

1. The name resolves to exactly one file in the root directory.
2. The size recorded in the directory equals the replacement size.
3. Every sector of the extent is Mode 2 Form 1 and inside the image.
4. The data area starts with the expected signature, `SDRV` for `MSL.OUT` and `GBIX` for the textures.

Any failure aborts before a byte is written.

## Artifact identity

`artifacts.manifest.json` records size, CRC32, SHA-1, and SHA-256 for every file the pipeline reads or produces. SHA-256 decides accept or reject. CRC32 and SHA-1 are published only so a copy can be cross-referenced against community databases.

The source disc is user-supplied and never distributed here. Its length is recorded and enforced, because patching rewrites sector payloads without changing file length, so the released image fixes what the source length must be. Its SHA-256 is `null` because no verified vanilla dump was available when the manifest was written. Filling that field in turns the length check into a real identity check, and it is the single most useful contribution anyone with an original disc can make.

Compute a digest yourself:

| Platform | Command |
|---|---|
| macOS | `shasum -a 256 DreamMovie.cdi` |
| Linux | `sha256sum DreamMovie.cdi` |
| Windows PowerShell | `Get-FileHash DreamMovie.cdi -Algorithm SHA256` |

The three payloads are authored in this repository rather than supplied by the user, so a digest mismatch there prints a notice and continues. That is deliberate: the whole point of the folder is editing them.

## Tests

```
python3 -m pytest tests/dreammovie -q
```

The suite builds a synthetic CDI in memory, complete with an ISO 9660 volume descriptor, a root directory, and two textures sharing a pixel format, then exercises the paths that are hard to reach with the real 29 MB image. It covers the sub-header masking that the signature search got wrong, name resolution when two candidates share a format, refusal on size mismatch, wrong signature, and out-of-range extents, the guarantee that a refused patch leaves the file on disk untouched, and EDC and ECC round-tripping.

## Licensing

The EDC and ECC routines in `dreammovie.py` are derived from `ecm.c` by Neill Corlett and carry an SPDX header recording that. The repository as a whole has no `LICENSE` file, which is worth resolving, since GPL-3.0 code cannot sit under an unstated licence.
