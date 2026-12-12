	.include "isr_frame.inc"

	.area	CSEG (CODE)
	.globl	_dispatch_firmware_interrupt
	.globl	_dispatch_extended_interrupt
	.globl	_dispatch_system_interrupt

	full_isr _entry_firmware_interrupt, _dispatch_firmware_interrupt
	full_isr _entry_extended_interrupt, _dispatch_extended_interrupt
	full_isr _entry_system_interrupt, _dispatch_system_interrupt
