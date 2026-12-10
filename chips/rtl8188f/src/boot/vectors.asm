	.area	VECTOR (ABS,CODE)
	.org	0x8000
	ljmp	_rtl8188f_reset_entry
	.org	0x8003
	reti
	.org	0x800b
	reti
	.org	0x8013
	ljmp	_entry_firmware_interrupt
	.org	0x801b
	reti
	.org	0x8023
	ljmp	_entry_trace_interrupt
	.org	0x802b
	reti
	.org	0x8033
	reti
	.org	0x803b
	reti
	.org	0x8043
	ljmp	_entry_system_interrupt
	.org	0x804b
	ljmp	_entry_extended_firmware_interrupt
	.org	0x8053
	reti

	.globl	_rtl8188f_reset_entry
	.globl	_entry_firmware_interrupt
	.globl	_entry_trace_interrupt
	.globl	_entry_system_interrupt
	.globl	_entry_extended_firmware_interrupt
