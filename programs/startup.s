; sloputron-1 start-up probe (Phase 4 step 2d, docs/phase4/hold.md)
;
; What it checks: whether each thread's first instructions, run right after the start-up hold,
; read the block RAMs correctly. The register file starts with r15 = the thread number, so
; a thread that reads its r15 wrongly (the Phase 3 failure: every thread read 0) stores in
; the wrong slot. A wrong program-ROM read runs a different instruction and the store is
; missed or misplaced.
;   1. Every thread, as its first instruction, reads r15 and stores '0' + r15 at RAM
;      0x030 + r15.
;   2. Every thread waits 65,536 loop turns (about 44 ms at 12 MHz), long after start-up.
;   3. The thread that now reads r15 = 0 prints RAM 0x030..0x033 and "\r\n"; the others
;      idle.
; Correct output: "0123\r\n". A slot nobody wrote prints as a 0x00 byte.
; scripts/hold_test.py restarts the board many times and checks every report.

start:  mov   r1, r15                   ; the first instruction: read r15
        add   r1, 0x30                  ; '0' + thread number
        st    r1, [r1]                  ; RAM[0x030 + t] = '0' + t
        li    r3, 0
wait:   add   r3, 1                     ; C is set when r3 wraps to 0
        bcc   wait
        mov   r1, r15
        skip  z, r1
idle:   jmp   idle                      ; threads 1-3
        li    r12, lo(putc)
        ldhi  r12, hi(putc)
        li    r4, 0x30
        ld    r2, [r4]
        jal   r13, r12
        ld    r2, [r4+1]
        jal   r13, r12
        ld    r2, [r4+2]
        jal   r13, r12
        ld    r2, [r4+3]
        jal   r13, r12
        li    r2, 13
        jal   r13, r12
        li    r2, 10
        jal   r13, r12
done:   jmp   done

; putc: send r2's low byte. Returns through r13. Uses r10, r11.
putc:   li    r10, UART_STATUS & 0xff
pwait:  ld    r11, [r10]
        and   r11, 1                    ; transmitter busy?
        skip  z, r11
        jmp   pwait
        li    r10, UART_TX & 0xff
        st    r2, [r10]
        jal   r0, r13
