#!/usr/bin/env python3
"""Build an XREAL Air 2 / Air 2 Pro DP-bridge image that works with Pixel 10/11 Pro.

You supply the input image; nothing is downloaded and no hardware is touched.
Accepted inputs (exact SHA-256, checked before anything else):

  official 1140              350BACE369A83823D8EF867AE04AD07CF64D724C10EC7CEECFB83861AC9672F3
  nyan Real kit Air 2 output 46556947E81DD7EBBD7F26B2541B63E0362804C166C020639DA908D2ABB2F486

Patches applied (details in docs/root-cause.md):

  mkcalc       0x472F + 0x9166 (patches/mkcalc.asm)
               When the bridge's pixel-clock measurement returns 0 (as it does with
               Pixel 10/11 Pro), derive a starting PLL band/MK from the video stream
               (link rate x Mvid / Nvid) so the PLL can lock; vendor re-measurement
               then takes over. A non-zero measurement is left untouched.

  --hdcp-mode  Controls how the early-HDCP bring-up stall is resolved:
    early-hdcp (default) Keep 100% stock HDCP init at link state 2 (0x3512) and
               stock HDCP monitor at 0x385E, shorten link state 7's hardcoded 1000 ms
               wait (0x37D0/0x37D6) to 200 ms so mkcalc + PCR lock + OLED bring-up
               finish ~500 ms before Pixel's one-shot HDCP probe at t = 1.03 s, and
               gate DPCD 0x6xxxx AUX reads at 0x5720 (patches/early_hdcp.asm) until
               video is live (E0:90 == 0x0B && XDATA[0666] != 0). Preserves full
               stock HDCP 1.4 + 2.2 on both Pixel and PC/Mac/Linux with zero glitching.
    off        Original nohdcp (1 byte at 0x9219): permanently disables HDCP.

The container helpers (CRC-32, bank0 tag, validation) are the nyan Real firmware kit's
own, imported from the submodule. Output SHA-256s are pinned per (input, hdcp-mode).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
KIT = ROOT / "nyan-real-firmware-kit" / "xreal"
if not (KIT / "air2" / "build_dp.py").exists():
    sys.exit("nyan-real-firmware-kit submodule missing: git submodule update --init")
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(HERE))
from air2 import build_dp as kit                    # noqa: E402  (nyan Real firmware kit, Apache-2.0)
from asm8051 import assemble, assemble_with_labels  # noqa: E402

HDR = 0x40
MKCALC_CAVE = 0x9166               # zero padding before the HDCP-init routine at 0x91FD
MKCALC_CAVE_END = 0x91FD
HDCP_CAVE = 0x3408                 # zero padding at 0x3407..0x34C7 (0x3406 is string NUL)
HDCP_CAVE_END = 0x34C7

MKCALC = assemble((HERE / "mkcalc.asm").read_text().splitlines(), MKCALC_CAVE)
EARLY_HDCP, EARLY_HDCP_LABELS = assemble_with_labels(
    (HERE / "early_hdcp.asm").read_text().splitlines(), HDCP_CAVE
)
assert EARLY_HDCP_LABELS["aux_early_hdcp"] == HDCP_CAVE


def _ljmp(addr: int) -> bytes:
    return bytes([0x02, (addr >> 8) & 0xFF, addr & 0xFF])


def patches_for_mode(hdcp_mode: str) -> list[tuple[str, int, bytes, bytes]]:
    base = [
        ("mkcalc: hook the MKvalue print", 0x472F,
         bytes.fromhex("7bff7a9f798a900448121afe9005e8121b16123fc1"),
         bytes.fromhex("129166") + bytes(18)),
        ("mkcalc: fallback routine", MKCALC_CAVE, bytes(len(MKCALC)), MKCALC),
    ]
    if hdcp_mode == "early-hdcp":
        return base + [
            ("early_hdcp: shorten state-7 wait 1000ms->200ms", 0x37D0,
             bytes.fromhex("64037004a3e064e8"),
             bytes.fromhex("64007004a3e064c8")),
            ("early_hdcp: gate DPCD 0x6xxxx until video live", 0x5720,
             bytes.fromhex("7838e6b40605e49006f0f022"),
             _ljmp(EARLY_HDCP_LABELS["aux_early_hdcp"])),
            ("early_hdcp: AUX bring-up gate routine", HDCP_CAVE,
             bytes(len(EARLY_HDCP)), EARLY_HDCP),
        ]
    if hdcp_mode == "off":
        return base + [
            ("nohdcp: always take the HDCP Invalid branch", 0x9219,
             bytes.fromhex("706f7bff7ac3"), bytes.fromhex("80")),
        ]
    kit.fail("unknown hdcp mode: %s" % hdcp_mode)
    raise AssertionError("unreachable")


PATCHES = patches_for_mode("early-hdcp")

# (input SHA-256) -> (human name, {hdcp_mode: pinned output SHA-256})
INPUT_SPECS: dict[str, tuple[str, dict[str, str]]] = {
    kit.STOCK_SHA256: (
        "official 1140",
        {
            "early-hdcp": "5DA57C8D9EEA9FFAE5A1F7B7CC9D2FD66C2A07ACB2B9CAD58AD0324ED62CC086",
            "off": "82F168B47BB1177AAEBF971AF76EDA27092107ED02F64BBBE345963E14709E2A",
        },
    ),
    kit.OUTPUT_SHA256: (
        "nyan Real kit Air 2 output",
        {
            "early-hdcp": "E9FAEF1B4CA7AEB67F5DF95738228B4171D3FBFEAF47449ADCBF81F3F2E2CC35",
            "off": "F8C401B4B724451963943AAE4F9A2CE4D9FC098959187D231E39AD81812A3AD8",
        },
    ),
}

# All pinned output digests -> descriptive label (used by tools/flash_dp.py)
PINNED_OUTPUTS: dict[str, str] = {
    digest: f"Pixel fix (mkcalc+hdcp:{mode}) on {name}"
    for name, modes in INPUT_SPECS.values()
    for mode, digest in modes.items()
}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest().upper()


def build(src: bytes, hdcp_mode: str = "early-hdcp") -> bytes:
    if len(MKCALC) > MKCALC_CAVE_END - MKCALC_CAVE:
        kit.fail("mkcalc routine does not fit the cave")
    if len(EARLY_HDCP) > HDCP_CAVE_END - HDCP_CAVE:
        kit.fail("early_hdcp routine does not fit the cave")
    patches = patches_for_mode(hdcp_mode)
    out = bytearray(src)
    for label, code, guard, new in patches:
        off = code + HDR
        if src[off:off + len(guard)] != guard:
            kit.fail("guard mismatch at code 0x%04X (%s)" % (code, label))
        out[off:off + len(new)] = new
    kit.fix_bank0_tag(out)
    kit.fix_container_crc(out)
    return bytes(out)


def verify(src: bytes, img: bytes, hdcp_mode: str = "early-hdcp") -> None:
    kit.validate_container(img, "patched image")
    payload = img[HDR:]
    if kit.crc8_tag(payload + b"\xFF" * (kit.BANK0 - 1 - len(payload)) + bytes([img[0x38]])):
        kit.fail("bank0 tag does not verify")
    patches = patches_for_mode(hdcp_mode)
    allowed = {0, 1, 2, 3, 0x38}
    for _label, code, _guard, new in patches:
        allowed |= set(range(code + HDR, code + HDR + len(new)))
    stray = [i for i, (a, b) in enumerate(zip(src, img)) if a != b and i not in allowed]
    if stray:
        kit.fail("bytes changed outside the patch records: " + " ".join("0x%X" % i for i in stray))
    if build(src, hdcp_mode) != img:
        kit.fail("build is not deterministic")


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog="You supply the firmware. This tool contains none and touches no hardware.",
    )
    ap.add_argument("--src", type=Path, required=True, metavar="DP_IMAGE",
                    help="official 1140 or the nyan kit's Air 2 DP output")
    ap.add_argument(
        "--hdcp-mode",
        choices=("early-hdcp", "off"),
        default="early-hdcp",
        help="HDCP handling mode: early-hdcp (default, preserves HDCP) or off (legacy nohdcp)",
    )
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, metavar="FILE")
    group.add_argument("--check-only", action="store_true")
    group.add_argument("--verify", type=Path, metavar="FILE",
                       help="check FILE is byte-identical to the build")
    a = ap.parse_args()

    src = a.src.read_bytes()
    digest = sha(src)
    if digest not in INPUT_SPECS:
        kit.fail("input SHA-256 %s is neither the official 1140 nor the nyan Air 2 output" % digest)
    kit.validate_container(src, "input")
    name, modes = INPUT_SPECS[digest]
    want = modes[a.hdcp_mode]
    patches = patches_for_mode(a.hdcp_mode)
    img = build(src, a.hdcp_mode)
    verify(src, img, a.hdcp_mode)
    if sha(img) != want:
        kit.fail("output SHA-256 %s does not match the pinned %s" % (sha(img), want))

    print("=== XREAL Air 2 / Air 2 Pro DP for Pixel (mkcalc + hdcp:%s) ===" % a.hdcp_mode)
    print("  input         : %s  %s" % (name, digest))
    for label, code, _guard, new in patches:
        print("  patch         : 0x%04X  %-46s %d byte%s" % (
            code, label, len(new), "" if len(new) == 1 else "s"))
    print("  bank0 tag     : 0x%02X (verified)" % img[0x38])
    print("  container CRC : 0x%08X (verified)" % kit.head(img)["stored_crc"])
    print("  output SHA-256: %s (pinned)" % sha(img))
    if a.verify:
        if not a.verify.exists() or a.verify.read_bytes() != img:
            kit.fail("%s differs from the build or is missing" % a.verify)
        print("  verify        : %s [byte-identical]" % a.verify)
    elif a.check_only:
        print("  check-only    : nothing written")
    else:
        if a.out.resolve() == a.src.resolve():
            kit.fail("refusing to overwrite the input image")
        a.out.write_bytes(img)
        print("  wrote         : %s" % a.out)
    print("  hardware      : not touched")


if __name__ == "__main__":
    main()
