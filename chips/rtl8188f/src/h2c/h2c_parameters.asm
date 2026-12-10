	.include "rom.inc"

	.area	CSEG (CODE)

; Stock 0xa037 saves the native tag:high:low argument in XDATA.
_save_h2c_payload::
	mov	dptr,#0x93c3
	mov	a,r3
	movx	@dptr,a
	inc	dptr
	mov	a,r2
	movx	@dptr,a
	inc	dptr
	mov	a,r1
	movx	@dptr,a
	ret

saved_payload_at_offset:
	mov	r0,0x82
	mov	dptr,#0x93c3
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
	ret

; The factory ROM understands the stock Keil pointer tags.
_read_saved_h2c_byte::
	lcall	saved_payload_at_offset
	lcall	ROM_030F
	mov	0x82,a
	ret

; Input is value:offset in DPH:DPL. ROM ignores stores to CODE pointers.
_write_saved_h2c_byte::
	mov	r7,0x83
	lcall	saved_payload_at_offset
	mov	a,r7
	ljmp	ROM_034E
