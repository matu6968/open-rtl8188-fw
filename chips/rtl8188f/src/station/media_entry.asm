	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_handle_media_status
	.globl	_set_tx_pause_state
	.globl	_update_macid_tx_option
	.globl	_reset_media_controller

_handle_native_media_status::
	mov	0x5b,r3
	mov	0x5c,r2
	mov	0x5d,r1
	ljmp	_handle_media_status

_read_media_parameter::
	mov	r3,0x5b
	mov	r2,0x5c
	mov	r1,0x5d
	mov	0x83,#0
	lcall	ROM_030F
	mov	0x82,a
	ret

_set_native_tx_pause_state::
	mov	0x83,r7
	mov	0x82,r5
	ljmp	_set_tx_pause_state

	.macro critical_call entry, body
entry::
	setb	c
	jbc	0xaf,1$
	clr	c
1$:
	push	0xd0
	lcall	body
	pop	0xd0
	mov	0xaf,c
	ret
	.endm

	critical_call _set_macid_tx_option, _update_macid_tx_option
	critical_call _restore_macid_zero_controller, _reset_media_controller
