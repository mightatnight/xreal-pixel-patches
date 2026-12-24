# xreal-pixel-patches

Firmware patches that make **XREAL Air 2 / Air 2 Pro** glasses work cleanly with
**Google Pixel 10 Pro / Pixel 11 Pro** over USB-C DisplayPort — **with full HDCP 1.4 + 2.2
(Netflix / DRM streaming) preserved on both Pixel and PC/Mac/Linux.**

On a Pixel 10/11 Pro with stock or nyan Real firmware, the glasses play sound, Android reports
an external display, the DP link trains — and the screens stay black. The root cause is in the
glasses' LT7911 DisplayPort bridge firmware, and this repository patches it without disabling
HDCP.

---

## ⚠️ WARNING — this can break your glasses

**These patches rewrite the firmware of your glasses. A wrong image, an interrupted
transfer or a mistake on your side can leave the glasses unusable. You use this
entirely at your own risk. Nobody here is responsible for a damaged device.**

- **No firmware is distributed here.** Not XREAL's, not nyan's builds, not the patched
  result. You supply the input image yourself; the builder turns it into a patched image
  on your machine. Do not open issues asking for firmware or download links.
- **Keep the official firmware files.** They are your only recovery path. Full firmware
  readback from the glasses is not available.
- Read the nyan Real firmware kit's own warnings and instructions first. Everything here
  sits on top of that kit, and its rules apply.

---

## 🙏 Credits & Thanks

- **[nyan Real firmware kit](https://github.com/8796n/nyan-real-firmware-kit) by
  [8796n](https://github.com/8796n):** reverse-engineered the Air-family firmware container,
  CRC-32 and bank0 tag, HID protocol, and DP/MCU flashers, and established the
  "patches, never firmware" approach. **ありがとうございます、nyan!**
- **[ponetenop](https://github.com/ponetenop) & Antigravity (Google DeepMind):**
  LT7911 `1140` disassembly, Pixel 11 Pro `dwc_dptx` kernel analysis, `early-hdcp` AUX-gating
  implementation, 8051 simulation suite, and hardware verification on XREAL Air 2 + Pixel 11 Pro.

---

## What the patches do

| Patch | Where | Effect |
|---|---|---|
| `mkcalc` | DP bridge, code `0x472F` + 145 bytes at `0x9166` | When the bridge's pixel-clock measurement returns `0` (as on Pixel 10/11 Pro), compute a starting PLL band/MK from the video stream (`LINK_BW_SET × Mvid / (Nvid >> 6)`) so the PLL can lock; vendor re-measurement then takes over. Non-zero measurements (PC/Mac/Linux) are untouched. |
| `early-hdcp` *(default)* | DP bridge, `0x37D0` (2 bytes) + `0x5720` + 38 bytes at `0x3408` | Keeps **100% stock HDCP init** at link state 2 (`0x3512`, before video starts) and stock monitor (`0x385E`), shortens link state 7's hardcoded `1000 ms` settle delay (`0x03E8`) to `200 ms` (`0x00C8`) so `mkcalc` + PCR lock + OLED bring-up finish ~500 ms *before* Pixel's one-shot `t = 1.03 s` HDCP probe, and gates DPCD `0x6xxxx` AUX reads at `0x5720` until video is live (`E0:90 == 0x0B && XDATA[0666] != 0`). Full stock HDCP 1.4 + 2.2 works cleanly on both Pixel and PC with zero glitching. |
| `off` (`nohdcp`, *optional legacy*) | DP bridge, code `0x9219` (1 byte) | Original permanent HDCP-off mode (`--hdcp-mode off`) for compatibility or hosts where HDCP is not wanted. |

Full technical analysis — Pixel 11 kernel `dwc_dptx` logs, LT7911 disassembly, why deferring
`0x91FD` after video start caused a ~2 s black bar on every host, and why `early-hdcp` avoids
it — is in [docs/root-cause.md](docs/root-cause.md); test results are in
[docs/verification.md](docs/verification.md).

## Notes & known limitations

- **Official `1140` base is recommended** if you don't need nyan's custom MCU modes: it
  requires **no MCU re-flash** (keep official Air 2 MCU `09.1.00.180_20240507.bin`) and avoids
  the broken `nyan` true-720p mode.
- **nyan's true-720p mode** remains broken with the patched nyan image (use 1080p).
- 72 / 90 / 120 Hz and Full-SBS have not been tested on Pixel.
- Only the DP bridge image is patched. Always pair it with the MCU image of the same base.

## Hardware tested

| Setup | Base & Mode | Result |
|---|---|---|
| **XREAL Air 2 (`0x0428`) + Google Pixel 11 Pro** (1080p60, HBR, 4 lanes) | Official `1140` + **`early-hdcp`** | **Picture + full HDCP working**: Pixel home screen and **Netflix** play cleanly on glasses with zero glitching |
| **XREAL Air 2 (`0x0428`) + Windows PC** (USB-C DP) | Official `1140` + **`early-hdcp`** | **Picture + full HDCP working**: Windows desktop and **Netflix in Chrome** play cleanly with zero glitching |
| **XREAL Air 2 Pro (`0x0432`) + Google Pixel 10 Pro** | nyan Air 2 + `off` (`nohdcp`) | Picture at 1080p60 (no HDCP) |

## Inputs and pinned outputs

The builder accepts exactly one of these inputs and verifies/pins the output SHA-256:

| Base | Mode (`--hdcp-mode`) | Input SHA-256 | Output SHA-256 |
|---|---|---|---|
| **official `1140`** *(recommended)* | **`early-hdcp`** *(default)* | `350BACE369A83823D8EF867AE04AD07CF64D724C10EC7CEECFB83861AC9672F3` | `5DA57C8D9EEA9FFAE5A1F7B7CC9D2FD66C2A07ACB2B9CAD58AD0324ED62CC086` |
| official `1140` | `off` (legacy `nohdcp`) | `350BACE369A83823D8EF867AE04AD07CF64D724C10EC7CEECFB83861AC9672F3` | `82F168B47BB1177AAEBF971AF76EDA27092107ED02F64BBBE345963E14709E2A` |
| nyan Real kit Air 2 DP | **`early-hdcp`** *(default)* | `46556947E81DD7EBBD7F26B2541B63E0362804C166C020639DA908D2ABB2F486` | `E9FAEF1B4CA7AEB67F5DF95738228B4171D3FBFEAF47449ADCBF81F3F2E2CC35` |
| nyan Real kit Air 2 DP | `off` (legacy `nohdcp`) | `46556947E81DD7EBBD7F26B2541B63E0362804C166C020639DA908D2ABB2F486` | `F8C401B4B724451963943AAE4F9A2CE4D9FC098959187D231E39AD81812A3AD8` |

## How to use

Python 3.10+. Run everything from the repository root (on Windows, use `py` if `python` opens
the Microsoft Store).

### 1. Clone with submodule and install `hidapi`

```bash
git clone --recursive https://github.com/mightatnight/xreal-pixel-patches
cd xreal-pixel-patches
pip install -r requirements.txt        # hidapi, only needed for flashing
```

### 2. Place the official firmware files

Follow the [nyan kit README](https://github.com/8796n/nyan-real-firmware-kit/blob/main/README.en.md)
and place your official Air 2 / Air 2 Pro firmware files at:

```
nyan-real-firmware-kit/firmware/air2/1140
nyan-real-firmware-kit/firmware/air2/09.1.00.180_20240507.bin
```

Back them up separately. The flasher refuses to run without the official recovery image.

### 3. Build and verify the patched DP image

**Official `1140` base (recommended — no MCU flash needed if already on official `09.1.00.180_20240507.bin`):**

```bash
python tests/test_early_hdcp.py
python patches/build_dp.py --src nyan-real-firmware-kit/firmware/air2/1140 --out air2-dp-pixel-early-hdcp.bin
python tools/flash_dp.py --offline-check air2-dp-pixel-early-hdcp.bin
```

**nyan Real kit base:**

```bash
python nyan-real-firmware-kit/xreal/air2/build_dp.py  --src nyan-real-firmware-kit/firmware/air2/1140 --out air2-dp.bin
python nyan-real-firmware-kit/xreal/air2/build_mcu.py --src nyan-real-firmware-kit/firmware/air2/09.1.00.180_20240507.bin --out air2-mcu.bin
python patches/build_dp.py --src air2-dp.bin --out air2-dp-pixel-early-hdcp.bin
```

Pass `--hdcp-mode off` if you specifically want the legacy HDCP-disabled build.

### 4. Flash

Connect **only** the target Air 2 / Air 2 Pro glasses directly to your computer. Do not unplug
or let the computer sleep during a transfer. On Linux run as root (or grant hidraw/USB access).

```bash
# Optional: only needed if switching between official and nyan MCU bases
# python nyan-real-firmware-kit/xreal/mcu_flash.py --restore --flash            # official MCU
# python nyan-real-firmware-kit/xreal/mcu_flash.py --image air2-mcu.bin --flash # nyan MCU

# Inspect connected glasses & image, then flash DP bridge
python tools/flash_dp.py
python tools/flash_dp.py --image air2-dp-pixel-early-hdcp.bin
python tools/flash_dp.py --image air2-dp-pixel-early-hdcp.bin --flash
```

After flashing, the DP version must read `1140` (`1109` means bank0 fallback — recoverable by
flashing a valid image again).

### 5. On the Pixel

Plug the glasses in and **accept the "use / mirror display" prompt**.

## Going back to stock

```bash
python tools/flash_dp.py --restore --flash
```

## Repository layout

```
patches/build_dp.py       builds & verifies the patched DP image (no hardware access)
patches/mkcalc.asm        8051 PCR MK==0 fallback routine (145 bytes at 0x9166)
patches/early_hdcp.asm    8051 DPCD 0x6xxxx AUX bring-up gate (38 bytes at 0x3408)
patches/asm8051.py        tiny 8051 assembler used to build the patches
tests/test_early_hdcp.py  8051 simulation & pinned-hash test suite
tools/flash_dp.py         allowlist wrapper around nyan's DP flasher
docs/                     root cause analysis and hardware verification
nyan-real-firmware-kit/   submodule: https://github.com/8796n/nyan-real-firmware-kit
```

## License

Apache License 2.0, the same as the nyan Real firmware kit and upstream `xreal-pixel-patches`.
See [LICENSE](LICENSE) and [NOTICE](NOTICE). The license covers this repository's code and
documentation only, not any firmware it processes.

Not affiliated with, endorsed by, or connected to XREAL, Google, or the nyan Real project.
Product names are used only to identify the hardware.
