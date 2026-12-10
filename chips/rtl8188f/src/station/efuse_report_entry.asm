	.include "rom.inc"

	.area	CSEG (CODE)

; Factory ROM 0x6a21 copies from the bank-three generic pointer and count
; into the generic pointer in R3:R2:R1. The two report windows are fixed.
_rom_publish_efuse_debug_report::
	mov	0x1b,#1
	mov	0x1c,#0x93
	mov	0x1d,#0xfc
	mov	0x1e,#10
	mov	r3,#1
	mov	r2,#1
	mov	r1,#0xa0
	lcall	ROM_COPY_GENERIC_MEMORY
	mov	0x1b,#1
	mov	0x1c,#0x94
	mov	0x1d,#0x0d
	mov	0x1e,#5
	mov	r3,#1
	mov	r2,#1
	mov	r1,#0xaa
	ljmp	ROM_COPY_GENERIC_MEMORY
