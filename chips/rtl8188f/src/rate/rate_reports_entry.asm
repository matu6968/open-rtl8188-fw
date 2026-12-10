	.include "rom.inc"

	.area	RATE_REPORT_CALLBACKS (ABS,CODE)
	.org	0x8080
	ljmp	_signal_secondary_work_entry

	.area	CSEG (CODE)
	.globl	_signal_secondary_work

_signal_secondary_work_entry::
	mov	0x82,r7
	ljmp	_signal_secondary_work

_rom_queue_macid_rate_report::
	mov	r3,0x82
	clr	a
	mov	r5,a
	mov	r7,a
	ljmp	ROM_QUEUE_MACID_RATE_REPORT
