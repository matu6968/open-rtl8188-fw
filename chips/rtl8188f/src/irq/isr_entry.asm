; Firmware vectors enter with the interrupted PSW and register bank active.
; Preserve bank zero explicitly because the C bodies are compiled for it.
	.area	CSEG (CODE)
	.globl	_dispatch_firmware_interrupt
	.globl	_dispatch_extended_firmware_interrupt
	.globl	_trace_and_ack_system_interrupt
	.globl	_trace_interrupt_8023

	.macro full_isr entry, handler
entry::
	push	0xe0
	push	0xf0
	push	0x83
	push	0x82
	push	0xd0
	mov	0xd0,#0
	push	0x00
	push	0x01
	push	0x02
	push	0x03
	push	0x04
	push	0x05
	push	0x06
	push	0x07
	lcall	handler
	pop	0x07
	pop	0x06
	pop	0x05
	pop	0x04
	pop	0x03
	pop	0x02
	pop	0x01
	pop	0x00
	pop	0xd0
	pop	0x82
	pop	0x83
	pop	0xf0
	pop	0xe0
	reti
	.endm

	full_isr _entry_firmware_interrupt, _dispatch_firmware_interrupt
	full_isr _entry_extended_firmware_interrupt, _dispatch_extended_firmware_interrupt
	full_isr _entry_system_interrupt, _trace_and_ack_system_interrupt
	full_isr _entry_trace_interrupt, _trace_interrupt_8023
