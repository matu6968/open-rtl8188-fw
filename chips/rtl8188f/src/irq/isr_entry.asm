; Firmware vectors enter with the interrupted PSW and register bank active.
; Preserve bank zero explicitly because the C bodies are compiled for it.
	.area	CSEG (CODE)
	.globl	_dispatch_firmware_interrupt
	.globl	_dispatch_extended_firmware_interrupt
	.globl	_trace_and_ack_system_interrupt
	.globl	_trace_interrupt_8023

	.include "isr_frame.inc"

	full_isr _entry_firmware_interrupt, _dispatch_firmware_interrupt
	full_isr _entry_extended_firmware_interrupt, _dispatch_extended_firmware_interrupt
	full_isr _entry_system_interrupt, _trace_and_ack_system_interrupt
	full_isr _entry_trace_interrupt, _trace_interrupt_8023
