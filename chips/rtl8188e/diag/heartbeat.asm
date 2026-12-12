; Fixed XDATA signature for the RTL8188EUS 8051.
; File offset 0 is CPU 0x4000.
; 0x01F0 = 0xA5, 0x01F1 = 0x5A, 0x01F5 = 0xA5, then spin.
; Those addresses are REG_HMEBOX_EXT_0 and the following bytes
; of REG_HMEBOX_EXT_1.

	.area	VECTOR (ABS,CODE)
	.org	0x4000
	ljmp	beat
	.org	0x4003
	reti
	.org	0x400B
	reti
	.org	0x4013
	reti
	.org	0x401B
	reti
	.org	0x4023
	reti

	.org	0x4040
beat:
	clr	0xAF
	mov	dptr,#0x01F0
	mov	a,#0xA5
	movx	@dptr,a
	inc	dptr
	mov	a,#0x5A
	movx	@dptr,a
	mov	dptr,#0x01F5
	mov	a,#0xA5
	movx	@dptr,a
stop:
	sjmp	stop
