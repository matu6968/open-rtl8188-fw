; ROM enters via LCALL 0x4000 with its continuation on the hardware stack.
	.area	CSEG (CODE)
	.globl	_apply_init_table
	.globl	_fw_init_records
	.globl	_scheduler_task_entries

_rtl8188e_reset_entry::
	mov	dptr,#_fw_init_records
	lcall	_apply_init_table

; Stock 0x41dd. These writes seed the scheduler's upper IDATA and task zero's
; initial return frame. Direct 0x81 is SP. Indirect 0x81 is task zero's flags.
_rtl8188e_init_records_done::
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

	mov	dptr,#_scheduler_task_entries
	mov	a,#1
	movc	a,@a+dptr
	push	0xe0
	clr	a
	movc	a,@a+dptr
	push	0xe0

	orl	0x89,#1
	mov	0x8a,#0x60
	mov	0x8c,#0x79
	setb	0x8c
	setb	0xaf
	ret
