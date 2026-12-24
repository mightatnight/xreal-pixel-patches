; Early-bring-up HDCP via stock state-2 init + 200 ms state-7 timer + AUX gate (DP 1140).
; Placed in unreferenced zero padding at 0x3408..0x34C7 (leaving string NUL at 0x3406).
;
; Why:
;   1. Running 100% stock 0x91FD at link state 2 (0x3512, before video starts)
;      prevents the ~2 s late-init horizontal black bar on all hosts.
;   2. Shortening link state 7's settle wait (0x37D0/0x37D6) from 1000 ms (0x03E8)
;      to 200 ms (0x00C8) lets mkcalc + PCR lock + OLED bring-up (0666 == 1) finish
;      around t = 0.5 s -- ~500 ms BEFORE Pixel 11's one-shot HDCP probe at t = 1.03 s.
;   3. Gating DPCD 0x6xxxx reads at 0x5720 until E0:90 == 0x0B && 0666 != 0 blocks
;      any premature HDCP probe during bring-up, then exposes full stock HDCP 1.4 + 2.2
;      to every host (including Pixel 11 Pro) once video is stably live.
;
; Hooks:
;   - 0x472F -> LCALL 0x9166 (standard mkcalc)
;   - 0x37D1: 0x03 -> 0x00, 0x37D7: 0xE8 -> 0xC8 (state 7 wait: 1000 ms -> 200 ms)
;   - 0x5720 (DPCD AUX read tail) -> LJMP aux_early_hdcp
;   (0x3512 stays 100% stock LCALL 0x91FD; 0x385E stays 100% stock LCALL 0x9E8B!)

aux_early_hdcp:
 MOV R0,#38h               ; DPCD addr[19:16]
 MOV A,@R0
 CJNE A,#06h,aux_ret       ; non-HDCP DPCD -> untouched
 CLR A
 MOV DPTR,#06F0h           ; stock behavior: clear CP_IRQ latch on 0x6xxxx read
 MOVX @DPTR,A
 MOV DPTR,#0E090h          ; hide HDCP until video link is live (E0:90 == 0x0B)
 MOVX A,@DPTR
 CJNE A,#0Bh,aux_hide
 MOV DPTR,#0666h           ; hide HDCP until OLED bring-up complete (0666 != 0)
 MOVX A,@DPTR
 JNZ aux_ret               ; video live -> expose full stock HDCP 1.4 + 2.2!

aux_hide:
 MOV R0,#29h               ; AUX read length (1..16)
 MOV A,@R0
 JZ aux_ret
 MOV R7,A
 MOV R0,#4Bh               ; AUX read response buffer in IRAM
 CLR A
aux_zloop:
 MOV @R0,A
 INC R0
 DJNZ R7,aux_zloop
aux_ret:
 RET
