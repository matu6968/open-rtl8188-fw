; Cold-boot diagnostic. Trace unexpected interrupt delivery explicitly.
	.area	VECTOR (ABS,CODE)
	.org	0x8000
	ljmp	_rtl8188f_reset_entry
	.org	0x8003
	reti
	.org	0x8013
	ljmp	unexpected_interrupt
	.org	0x8023
	ljmp	unexpected_interrupt
	.org	0x8043
	ljmp	unexpected_interrupt
	.org	0x804b
	ljmp	unexpected_interrupt
	.org	0x8053
	reti

	.area	CSEG (CODE)
unexpected_interrupt:
	clr	0xaf
	mov	dptr,#0x01f0
	mov	a,#0xee
	movx	@dptr,a
1$:
	sjmp	1$

	.globl	_rtl8188f_reset_entry
