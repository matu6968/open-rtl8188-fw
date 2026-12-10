; Fixed XDATA signature for the RTL8188FTV 8051.
; File offset 0 is CPU 0x8000.
; 0x01F0 = 0xA5, 0x01F1 = 0x5A, 0x01F5 = 0xA5, then spin.
; Those addresses are REG_HMEBOX_EXT0_8188F and the following bytes
; of REG_HMEBOX_EXT1_8188F.

	.area	VECTOR (ABS,CODE)
	.org	0x8000
	ljmp	beat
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

	.org	0x8040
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
