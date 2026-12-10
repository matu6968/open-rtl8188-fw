; Bridges for the Keil register ABI at the stock H2C call sites.

	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_h2c_route
	.globl	_service_h2c_queue
	.globl	_h2c_update_option_bit0
	.globl	_h2c_store_parameter_25
	.globl	_h2c_store_parameter_49

_dispatch_host_command_entry::
	mov	dptr,#0x93c0
	mov	a,r3
	movx	@dptr,a
	inc	dptr
	mov	a,r2
	movx	@dptr,a
	inc	dptr
	mov	a,r1
	movx	@dptr,a
	mov	dptr,#0x93bf
	mov	a,r7
	movx	@dptr,a
	mov	0x82,a

	; The original switch keeps all argument registers except R0.
	push	0xd0
	anl	0xd0,#0xe7
	push	0xf0
	push	0x00
	push	0x01
	push	0x02
	push	0x03
	push	0x04
	push	0x05
	push	0x06
	push	0x07
	lcall	_h2c_route
	pop	0x07
	pop	0x06
	pop	0x05
	pop	0x04
	pop	0x03
	pop	0x02
	pop	0x01
	pop	0x00
	pop	0xf0
	pop	0xd0
	mov	r0,0x83
	clr	a
	jmp	@a+dptr

_dispatch_xdata_command_record::
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	mov	r1,0x82
	mov	r2,0x83
	mov	r3,#1
	ljmp	_dispatch_host_command_entry

_service_h2c_queue_entry::
	setb	c
	jbc	0xaf,1$
	clr	c
1$:
	push	0xd0
	lcall	_service_h2c_queue
	pop	0xd0
	mov	0xaf,c
	ret

_signal_h2c_queue_progress::
	mov	r5,#0x68
	mov	r7,#0xfe
	ljmp	ROM_WRITE_XDATA_PAGE_ZERO

	.globl	_rom_collect_host_mailboxes
_rom_collect_host_mailboxes = ROM_COLLECT_HOST_MAILBOXES

	; ROM 0x02f6 reads a byte through the vendor generic pointer R3:R2:R1.
	.macro command_byte entry, handler
entry::
	lcall	ROM_READ_GENERIC_BYTE
	mov	0x82,a
	ljmp	handler
	.endm

	command_byte _h2c_update_option_entry, _h2c_update_option_bit0
	command_byte _h2c_store_parameter_25_entry, _h2c_store_parameter_25
	command_byte _h2c_store_parameter_49_entry, _h2c_store_parameter_49
