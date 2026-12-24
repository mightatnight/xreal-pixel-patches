# Verification

## Hardware-tested setups

### Setup A — XREAL Air 2 + Google Pixel 11 Pro + Windows PC (`early-hdcp` on official `1140`)

| | |
|---|---|
| Glasses | XREAL Air 2, PID `0x0428`, projectCode `0x0900` |
| Phone | Google Pixel 11 Pro — 1080p60, HBR (`rate=1`), 4 lanes (`dwc_dptx`) |
| PC | Windows 11 (USB-C DisplayPort) |
| Base firmware | Official XREAL DP `1140` (`350BACE3…`) + official MCU `09.1.00.180_20240507.bin` (`C07633E9…`) |
| Flashed image | `mkcalc` + `early-hdcp` (`5DA57C8D9EEA9FFAE5A1F7B7CC9D2FD66C2A07ACB2B9CAD58AD0324ED62CC086`) |

#### Results (`mkcalc` + `early-hdcp`)

| Host | Test | Result |
|---|---|---|
| Pixel 11 Pro | Home screen / normal apps (1080p60) | **Clean picture**, zero black bar, zero stutter |
| Pixel 11 Pro | **Netflix** (HDCP protected playback) | **Plays cleanly on glasses**, zero glitching |
| Windows PC | Desktop (1080p60) | **Clean picture**, zero black bar, zero stutter |
| Windows PC | **Netflix in Chrome** (HDCP protected playback) | **Plays cleanly on glasses**, zero glitching |

#### HDCP approaches tested on Setup A

| DP image (official `1140` base) | Pixel 11 Pro | Windows Desktop |
|---|---|---|
| `mkcalc` + `off` (`nohdcp`, `82F168B4…`) | Clean picture, **no Netflix** (HDCP off) | Clean picture, no HDCP |
| `mkcalc` + deferred `0x91FD` (`defer`, `defer-fast`, `defer-passive`, `defer-no-reset`, `defer-hdcp14`) | Picture with **~2 s horizontal black bar + stutter**, **no Netflix** (`dwc_dptx` aborted HDCP at `t = 1.03 s` before `0666 == 1`) | **~2 s horizontal black bar** even on desktop with no HDCP active (caused by running `0x91FD` after video started) |
| **`mkcalc` + `early-hdcp` (`5DA57C8D…`)** | **Clean picture + Netflix working (zero glitching)** | **Clean picture + Netflix working (zero glitching)** |

---

### Setup B — Upstream baseline: XREAL Air 2 Pro + Google Pixel 10 Pro + Linux (`off` / `nohdcp` on nyan base)

| | |
|---|---|
| Glasses | XREAL Air 2 Pro, PID `0x0432` |
| Phone | Google Pixel 10 Pro, Android 17 beta `DP11.260918.006`, kernel 6.12 |
| Laptop | AMD Radeon 880M (DCN 3.5), Linux 7.2, Hyprland |
| Base firmware | nyan Real kit Air 2 outputs (DP `46556947…`, MCU `950CA953…`) |

- `mkcalc` + `off` (`F8C401B4…`): 1080p60 picture on Pixel 10 Pro (no HDCP), Linux laptop 1080p60/90 working; nyan true-720p mode remains broken.
- `mkcalc` + `early-hdcp` on nyan base (`E9FAEF1B…`): verified offline with 8051 simulation and container/CRC/bank0/SHA checks (not yet hardware-flashed on Air 2 Pro).

---

## Automated offline checks

Run `python tests/test_early_hdcp.py` and `python tools/flash_dp.py --offline-check <image>`:

- Exact input SHA-256 verification (official `1140` or nyan Air 2 DP output);
- Guard-byte verification at every patch site (`0x472F`, `0x9166`, `0x37D0`, `0x5720`, `0x3408`);
- Only the patch records, bank0 tag (`0x38`), and container CRC-32 (`0x00..0x03`) change;
- Exact 8051 simulation of `0x5720` → `0x3408` verifying:
  - `0x3512` (`LCALL 0x91FD`) and `0x385E` (`LCALL 0x9E8B`) remain untouched;
  - `0x37D0` state-7 timer is `0x00C8` (200 ms);
  - DPCD `0x6xxxx` reads return `0x00` during bring-up (`E0:90 != 0x0B` or `0666 == 0`) while clearing `06F0`;
  - Non-`0x6xxxx` DPCD reads remain untouched at all times;
  - DPCD `0x6921D` (`RxCaps`) and `0x68028` (`Bcaps`) pass through untouched once `E0:90 == 0x0B && 0666 != 0`;
- Deterministic rebuild and pinned output SHA-256 verification for both `early-hdcp` and `off` on both bases.
