; These two gaps are padding in the USB 4.0 download. Preserve the ROM
; callbacks at 0x8119 and 0x8134 and the rate tables beginning at 0x8200.

	.include "rom.inc"

	.area	POWER_HOST (ABS,CODE)
	.org	0x811c

; Stock 0xb123. R3:R2:R1 points to the host's command payload.
_handle_inactive_power::
	lcall	ROM_READ_GENERIC_BYTE
	anl	a,#3
	mov	r7,a
	mov	dptr,#0x9204
	movx	a,@dptr
	anl	a,#0xfc
	orl	a,r7
	movx	@dptr,a
	anl	a,#1
	mov	r7,a
	ljmp	load_inactive_countdown

	.org	0x8170

; Stock 0x8ff9. The host supplies page offsets relative to the TX boundary.
; The factory generic-pointer read at 0x030f preserves R1-R3 and R5-R7.
_handle_reserved_pages::
	mov	dptr,#0x0209
	movx	a,@dptr
	mov	r5,a
	mov	r6,#0
copy_page:
	mov	dph,#0
	mov	dpl,r6
	lcall	ROM_030F
	add	a,r5
	mov	r7,a
	mov	a,r6
	add	a,#0xc6
	mov	dpl,a
	mov	dph,#0x84
	mov	a,r7
	movx	@dptr,a
	inc	r6
	cjne	r6,#7,copy_page
	ret

load_inactive_countdown:
	mov	dptr,#1
	lcall	ROM_030F
	mov	dptr,#0x9205
	movx	@dptr,a
	dec	a
	mov	r6,a
	mov	dptr,#2
	lcall	ROM_030F
	mov	dptr,#0x9206
	movx	@dptr,a
	inc	dptr
	mov	a,r6
	movx	@dptr,a

; Stock 0xaf25. R7 selects enter or leave. Preserve the interrupt state
; through the ROM calls that update the beacon masks and media state.
	setb	c
	jbc	0xaf,save_interrupt_state
	clr	c
save_interrupt_state:
	push	0xd0
	mov	a,r7
	mov	r4,a
	mov	dptr,#0x9206
	movx	a,@dptr
	mov	r6,a
	mov	dptr,#0x013f
	mov	a,#0x10
	movx	@dptr,a
	mov	r5,a
	mov	r7,#3
	mov	a,r6
	jz	no_interval
	lcall	ROM_ENABLE_EXTENDED_INTERRUPT_BITS
	mov	a,r4
	jz	leave_inactive
	mov	dptr,#0x9206
	movx	a,@dptr
	mov	dptr,#0x0573
	movx	@dptr,a
	sjmp	enter_inactive
no_interval:
	lcall	ROM_DISABLE_EXTENDED_INTERRUPT_BITS
	mov	a,r4
	jz	leave_inactive
	mov	r7,#2
	mov	r5,#2
	lcall	ROM_DISABLE_FW_INTERRUPT_BITS
	mov	r5,#1
	lcall	ROM_DISABLE_FW_INTERRUPT_BITS
enter_inactive:
	lcall	ROM_PREPARE_STATE_8
	sjmp	restore_interrupt_state
leave_inactive:
	mov	r7,#2
	mov	r5,#2
	lcall	ROM_ENABLE_FW_INTERRUPT_BITS
	mov	r5,#1
	lcall	ROM_ENABLE_FW_INTERRUPT_BITS
	lcall	ROM_RESUME_STATE_8
restore_interrupt_state:
	pop	0xd0
	mov	0xaf,c
	ret
