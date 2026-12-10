	.include "rom.inc"

	.area	CSEG (CODE)

_rom_release_macid_sample::
	mov	r7,0x82
	mov	r5,#1
	ljmp	ROM_RELEASE_MACID_SAMPLE

_rom_restore_macid_rate::
	mov	r7,0x82
	ljmp	ROM_RESTORE_MACID_RATE

_rom_apply_sample_rate::
	mov	r7,0xf0
	mov	r5,0x83
	mov	r3,0x82
	ljmp	ROM_APPLY_SAMPLE_RATE

; The MAC ID, maximum and current rate are already in increase_macid_rate's cells.
_rom_find_next_rate::
	mov	r3,0x6e
	mov	r5,0x73
	mov	r7,0x70
	lcall	ROM_FIND_NEXT_RATE
	mov	0x82,r7
	ret

_read_saved_rate_weight::
	mov	r0,0x82
	mov	dptr,#0x944e
	movx	a,@dptr
	mov	r3,a
	inc	dptr
	movx	a,@dptr
	mov	r2,a
	inc	dptr
	movx	a,@dptr
	mov	r1,a
	mov	0x82,r0
	mov	0x83,#0
	lcall	ROM_030F
	mov	0x82,a
	ret

_rom_multiply_rate_weight::
	mov	r5,0xf0
	mov	r4,#0
	mov	r6,0x83
	mov	r7,0x82
	lcall	ROM_MULTIPLY_RATE_WEIGHT
	mov	0x83,r6
	mov	0x82,r7
	ret
