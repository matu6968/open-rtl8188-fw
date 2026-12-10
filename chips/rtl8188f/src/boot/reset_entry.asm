; ROM calls the reset vector with its continuation already on the stack.
; The firmware first returns to the address encoded after its init records.
	.area	CSEG (CODE)
	.globl	_apply_init_table
	.globl	_fw_init_records
	.globl	_fw_init_continuation

_rtl8188f_reset_entry::
	mov	dptr,#_fw_init_records
	lcall	_apply_init_table

_rtl8188f_init_records_done::
	; Upper IDATA is addressed through R0. Direct 0x81 below is SP.
	mov	r0,#0x86
	mov	@r0,0x81
	inc	r0
	mov	@r0,#0xff
	inc	r0
	mov	@r0,#0xff
	mov	r7,#3
	clr	a
	mov	r0,#0x80
clear_task_slots:
	mov	@r0,a
	inc	r0
	mov	@r0,a
	inc	r0
	djnz	r7,clear_task_slots
	mov	r0,#0x81
	mov	@r0,#0x30

	mov	dptr,#_fw_init_continuation
	mov	a,#1
	movc	a,@a+dptr
	push	0xe0
	clr	a
	movc	a,@a+dptr
	push	0xe0

	orl	0x89,#0x01
	mov	0x8a,#0x60
	mov	0x8c,#0x79
	setb	0x8c
	setb	0xaf
_rtl8188f_reset_return::
	ret
