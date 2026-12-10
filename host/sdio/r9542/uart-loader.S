.syntax unified
.arm
.arch armv7-a
.global _start
_start:
    cpsid if
    ldr sp, =0x36ff0
    ldr r4, =0x28000
    blx r4
    b receive_linux
