; CODE dump for the RTL8188FTV 8051.
; File offset 0 is CPU 0x8000 (page 0 of the 4 KB download window).
; MOVC walks the 64 KB code space. The host acks each byte in
; REG_HMEBOX_EXT1_8188F (0x01F4). Data is published in
; REG_HMEBOX_EXT0_8188F (0x01F0): seq, byte, address low, address high.
; 0x01F5 is 0x11 while running and 0x22 after the wrap to address 0.
; Seq 0 means "not published". Seq skips 0 when it wraps.

	.area	VECTOR (ABS,CODE)
	.org	0x8000
	ljmp	dump
	.org	0x8003
	reti
	.org	0x800B
	reti
	.org	0x8013
	reti
	.org	0x801B
	reti
	.org	0x8023
	reti
	.org	0x802B
	reti
	.org	0x8033
	reti
	.org	0x803B
	reti
	.org	0x8043
	reti
	.org	0x804B
	reti
	.org	0x8053
	reti

	.org	0x8060
dump:
	clr	0xAF
	mov	dptr,#0x01F4
	clr	a
	movx	@dptr,a
	mov	dptr,#0x01F0
	clr	a
	movx	@dptr,a
	mov	dptr,#0x01F5
	mov	a,#0x11
	movx	@dptr,a
	mov	r0,#1
	mov	dptr,#0
byte:
	mov	r2,dpl
	mov	r3,dph
	clr	a
	movc	a,@a+dptr
	mov	r1,a
	mov	dptr,#0x01F0
	clr	a
	movx	@dptr,a
	inc	dptr
	mov	a,r1
	movx	@dptr,a
	inc	dptr
	mov	a,r2
	movx	@dptr,a
	inc	dptr
	mov	a,r3
	movx	@dptr,a
	mov	dptr,#0x01F0
	mov	a,r0
	movx	@dptr,a
wait:
	mov	dptr,#0x01F4
	movx	a,@dptr
	xrl	a,r0
	jnz	wait
	mov	dpl,r2
	mov	dph,r3
	inc	dptr
	mov	a,dpl
	orl	a,dph
	jz	done
	inc	r0
	cjne	r0,#0,byte
	mov	r0,#1
	sjmp	byte
done:
	mov	dptr,#0x01F5
	mov	a,#0x22
	movx	@dptr,a
stop:
	sjmp	stop
