; Volatile on-card test for the compiled 0xc8d8 routine at CODE 0xd200.
; Mailbox 0x01f0..0x01f5: A5, 5A, preserved bytes, cleared bytes.
	.area	PROBE (ABS,CODE)
	.org	0x8000
	ljmp	probe_start
	.org	0x8040
probe_start:
	clr	0xaf
	mov	0x81,#0x4f
	mov	dptr,#0x85bc
	mov	a,#0x80
	movx	@dptr,a
	inc	dptr
	mov	a,#0x31
	movx	@dptr,a
	inc	dptr
	mov	a,#0x72
	movx	@dptr,a
	lcall	0xd200
	mov	dptr,#0x85bd
	movx	a,@dptr
	mov	r5,a
	inc	dptr
	movx	a,@dptr
	mov	r6,a
	mov	dptr,#0x85bc
	mov	a,#0x81
	movx	@dptr,a
	lcall	0xd200
	mov	dptr,#0x85bd
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	movx	a,@dptr
	mov	dptr,#0x01f5
	movx	@dptr,a
	mov	dptr,#0x01f1
	mov	a,#0x5a
	movx	@dptr,a
	inc	dptr
	mov	a,r5
	movx	@dptr,a
	inc	dptr
	mov	a,r6
	movx	@dptr,a
	inc	dptr
	mov	a,r7
	movx	@dptr,a
	mov	dptr,#0x01f0
	mov	a,#0xa5
	movx	@dptr,a
probe_done:
	sjmp	probe_done
