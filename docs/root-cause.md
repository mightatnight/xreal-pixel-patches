# Root cause: XREAL Air 2 / Air 2 Pro black on Pixel 10 / 11 Pro

Addresses are 8051 code addresses in the Air 2-family DP-bridge image `1140`
(file offset = code + `0x40`, see the nyan kit's container documentation). Registers are
bridge `page:reg`, as the bridge firmware addresses them in XDATA.

## What the phone sees

Everything looks healthy from Android's side once the external display is enabled:
DisplayPort alt mode on 4 lanes (pin assignment C), HPD high, link training "success",
EDID read (1920×1080@60, 1280×720@60), SurfaceFlinger presenting frames, USB audio
working. The glasses stay black. The same happens with official firmware.

Note: if the "use / mirror display" prompt is dismissed, Android keeps the external
display disabled and sends no frames at all. That is a separate, phone-side reason for a
black screen; accept the prompt first.

## Where the bridge stops

Bridge state read live from the glasses while the Pixel drove them, compared with a
working laptop (same 1080p60 RGB 8-bit stream; Mvid/Nvid `0x8000` on both):

| Register | Meaning | Laptop (picture) | Pixel (black) |
|---|---|---|---|
| `E0:90` | link state machine | `0B` | `09` |
| `E3:6C` bit 7 | PCR PLL lock | set | set |
| `F2:DF` bit 6 | pixel clock (PCR) stable | **set** | **clear** |
| `F2:F4..F8` | PCR clock measurement | real value, band 3 | **0**, default `F7=0x28`, band 0 |
| `F2:37/3A/3B/3C` | PCR PLL setting | `00 04 F7 CA` | **`00 00 00 00`** |
| XDATA `0446` | video OK flag | `01` | `00` |
| page `E7` | output timing | configured | empty |
| `F1:CC..D3` | per-lane error counters | `0x8000` (clean) | `0x8000` (clean) |

The lanes are clean and the stream header is correct; the bridge simply never gets a
usable pixel clock.

## The mechanism

The pixel-clock-recovery (PCR) state machine (sub-state XDATA `06EC`, code
`0x4600..0x48F8`) runs per link start:

- **state 0** (`0x461F`) resets the measurement;
- **state 1** (`0x467B`) waits until the measurement is ready (`F2:E2 & 0x30 == 0x10`,
  10 rounds), takes `MK = F2:F6:F5:F4` (stored at XDATA `0448`), prints
  `"MKvalue = 0x%lx"`, sets the band `F2:63[2:0]` from `F2:F8`, and programs the PLL:
  `F2:37/3A/3B/3C = MK`;
- later states wait for lock and stability.

With the Pixel 10 Pro's stream the measurement in state 1 returns **zero**. The firmware
does not check it: the PLL is programmed with 0, produces no clock, the next measurement
is zero again, and the loop never recovers. PCR never becomes stable, the link state
machine stays at 9, the video-OK flag stays 0, and the glasses' MCU — which only opens the
OLED panels after it sees video — keeps them off.

Giving the PLL any sane starting value breaks the loop: once a clock exists, the
firmware's own re-measurement works and it reprograms the PLL with the real value
(`0x04F7CA` on the Pixel at 1080p60, identical to the laptop's).

Why the Pixel's stream starts the measurement at zero while a laptop's does not was not
determined (the stream header, colour format and link were ruled out; see
[verification.md](verification.md)).

## The fix: `mkcalc`

The 21-byte `MKvalue` print sequence at `0x472F` is replaced by `LCALL 0x9166` (plus
padding). The routine at `0x9166` ([`patches/mkcalc.asm`](../patches/mkcalc.asm), 145
bytes in unreferenced zero padding before the HDCP-init routine at `0x91FD`):

1. returns immediately if the measured MK (XDATA `0448`) is non-zero — the vendor path is
   untouched on hosts where the measurement works;
2. otherwise computes the stream's pixel clock ratio from values the bridge already has:
   `Q = (LINK_BW_SET × Mvid) / (Nvid >> 6)` — `LINK_BW_SET` is IRAM `2E` (stored by the
   AUX handler for writes to DPCD `0x100`), Mvid is `F3:CC..CE`, Nvid is `F3:D8..DA`;
3. picks the band as the number of doublings until `Q × 2^band ≥ 0x7C0` (1080p → 3,
   720p → 4, 1080p120 / SBS60 → 2, matching the bands the firmware measures itself);
4. sets `F2:63[2:0]` = band and stores `MK = (Q << band) × 116` to `0448`, from where the
   vendor code programs the PLL.

The firmware's own 32-bit multiply (`0x1963`) and divide (`0x19EE`) are used. If no
stream data is available, the 1080p60 values are used.

## The second problem: HDCP during link bring-up — and how `early-hdcp` fixes it without disabling HDCP

The Pixel starts HDCP about a second after video starts. With stock `1140` + `mkcalc` alone,
the bridge stalls during bring-up and never reaches PCR lock.

Kernel `dmesg` captured from a Google Pixel 11 Pro (`dwc_dptx`) revealed the exact timing
behind both the stall and why simply deferring HDCP failed:

```
[519674.779] dwc_dptx: ENABLE MODE: "1920x1080": 60 148500
[519674.780] dwc_dptx: set auth state from HDCP_AUTH_ABORT to HDCP_AUTH_RESET
[519675.810] dwc_dptx: Trying HDCP22...        (+1.030 s after ENABLE MODE)
[519675.814] dwc_dptx: HDCP22 is not supported. rxcaps(0x000000)
[519675.814] dwc_dptx: Trying HDCP13...
[519675.816] dwc_dptx: HDCP13 is not supported
[519675.816] dwc_dptx: HDCP aborted
```

Three findings came directly out of this trace + LT7911 `1140` disassembly:

1. **Pixel's HDCP probe is one-shot at `t = +1.03 s`:** After `ENABLE MODE`, `dwc_dptx`
   waits ~1.03 s and reads DPCD `RxCaps` (`0x6921D`) and `Bcaps` (`0x68028`). If both read
   zero, it transitions to `HDCP_AUTH_ABORT` and never retries — so Android never sets
   `FLAG_SECURE` on the external display and DRM apps (Netflix) refuse to output video to the
   glasses.
2. **Stock `1140` link state 7 wastes `1000 ms` before PCR (`mkcalc`) even starts:** In
   `0x34C7`, state 7 (`0x37B3..0x37DF`) loops `0x03E8` (1000) × 1 ms before advancing to state
   8 (`0x45ED` PCR / `mkcalc`). Total bring-up to OLED-ready (`E0:90 == 0x0B && XDATA[0666] == 1`)
   therefore takes ~1.4 s — colliding directly with Pixel's `t = +1.03 s` HDCP probe.
3. **Calling `0x91FD` *after* video is running causes a ~2 s horizontal black bar on every host:**
   Hardware testing showed that deferring `0x91FD` (`F10A`, `E6D9`, `F1C4`, `D004`, `ED00`)
   until `0666 == 1` produced a periodic ~2-second horizontal black bar + stutter even on
   Windows Desktop with zero HDCP active, and even on Pixel 11 after `dwc_dptx` had already
   printed `HDCP aborted`. Running unmodified stock `0x91FD` at link state 2 (`0x3512`, before
   video starts) avoids this completely.

### The fix: `early-hdcp`

Instead of disabling HDCP (`nohdcp` at `0x9219`) or deferring `0x91FD`, `early-hdcp` makes
three surgical changes while leaving `0x3512` (`LCALL 0x91FD`) and `0x385E` (`LCALL 0x9E8B`)
100% stock:

1. **Shorten link state 7 wait (`0x37D0`/`0x37D6`):** change the immediate comparison
   `0x03E8` (1000 ms) → `0x00C8` (200 ms). `mkcalc`, PCR lock, and OLED bring-up
   (`E0:90 == 0x0B && XDATA[0666] == 1`) now complete by `t ≈ 0.5 s` — ~500 ms *before*
   Pixel's `1.03 s` probe.
2. **Gate DPCD `0x6xxxx` AUX reads during bring-up (`0x5720` → [`patches/early_hdcp.asm`](../patches/early_hdcp.asm),
   38 bytes at `0x3408`):** every DPCD read in `1140` passes through `0x547B` and exits via
   `0x5720` right before `0xC352` transmits `IRAM[0x4B..]` over AUX. While `E0:90 != 0x0B` or
   `XDATA[0666] == 0`, the hook zeroes the `0x6xxxx` response bytes (preventing any premature
   HDCP handshake during the first ~0.5 s). Once video is live (`E0:90 == 0x0B && 0666 != 0`),
   all stock `0x6xxxx` responses pass straight through untouched.
3. **Result:** At `t = +1.03 s`, Pixel's `dwc_dptx` sees real `RxCaps`/`Bcaps` on an already
   locked, live video stream, authenticates HDCP cleanly, and Netflix plays on the glasses with
   zero glitching.

The legacy `nohdcp` (`--hdcp-mode off`, 1 byte at `0x9219`) remains available for compatibility.

## Ruled out (tested on hardware)

| Hypothesis | Test | Result |
|---|---|---|
| Phone-side display policy | display enabled, frames presented | still black |
| Glasses cannot decrypt HDCP | HDCP 2.2 enabled on a running laptop picture | picture stays |
| HDCP alone | `nohdcp` only (HDCP no longer advertised, no HDCP on the Pixel) | still black |
| Mvid equality gate (`0x8E2E`, needs 4 identical Mvid samples) | gate bypassed | still black; the Pixel's Mvid is constant anyway |
| Link rate HBR vs RBR | RBR forced (`06CF` = `06`) | still black |
| Colour format / bit depth | MISC0 `F3:EB` | `0x20` (RGB 8 bpc) on both hosts |
| Deferring `0x91FD` until `0666 == 1` (`defer` / `defer-no-reset` / `defer-hdcp14`) | flashed on Air 2 + Pixel 11 Pro & Windows Desktop | ~2 s horizontal black bar on *both* Pixel and Windows Desktop; Pixel aborted HDCP at `1.03 s` before `0666 == 1` |
| **Stock `0x91FD` at state 2 + 200 ms state-7 wait + `0x5720` AUX gate (`early-hdcp`)** | **flashed on Air 2 (`1140`) + Pixel 11 Pro & Windows PC** | **100% clean picture + working Netflix/HDCP on both Pixel 11 Pro and Windows** |

