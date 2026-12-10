	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_reset_beacon_tracking
	.globl	_rom_reset_work_queues
	.globl	_rom_initialize_macid_rate_state

_rom_reset_work_queues = ROM_RESET_WORK_QUEUES
_rom_initialize_macid_rate_state = ROM_INITIALIZE_MACID_RATE_STATE

; Factory ROM 0x6933 tail-calls this fixed firmware address.
_reset_beacon_tracking_entry::
	mov	0x82,r7
	ljmp	_reset_beacon_tracking

_rom_reset_beacon_tracking::
	mov	r7,0x82
	ljmp	ROM_RESET_BEACON_TRACKING

_rom_read_efuse_byte::
	; SDCC passes destination:offset in B:DPH:DPL.
	mov	r1,0x83
	mov	r2,0xf0
	mov	r3,#1
	mov	r6,#0
	mov	r7,0x82
	lcall	ROM_READ_EFUSE_BYTE
	mov	0x82,r7
	ret
