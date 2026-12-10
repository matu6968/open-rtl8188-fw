	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_rom_initialize_register_table
	.globl	_rom_acknowledge_interrupt_status
	.globl	_rom_clear_interrupt_masks
	.globl	_rom_reset_macid_zero_radio

_rom_initialize_register_table = ROM_INITIALIZE_REGISTER_TABLE
_rom_acknowledge_interrupt_status = ROM_ACKNOWLEDGE_INTERRUPT_STATUS
_rom_clear_interrupt_masks = ROM_CLEAR_INTERRUPT_MASKS
_rom_reset_macid_zero_radio = ROM_RESET_MACID_ZERO_RADIO

_rom_delay_loop::
	mov	r6,0x83
	mov	r7,0x82
	ljmp	ROM_DELAY_LOOP

_rom_read_indirect_register::
	mov	r6,0x83
	mov	r7,0x82
	lcall	ROM_READ_INDIRECT_REGISTER
	; SDCC returns a long in ACC:B:DPH:DPL.
	mov	0x82,r7
	mov	0x83,r6
	mov	0xf0,r5
	mov	a,r4
	ret

_rom_write_indirect_register::
	mov	r6,0x83
	mov	r7,0x82
	ljmp	ROM_WRITE_INDIRECT_REGISTER

_rom_enqueue_firmware_event::
	mov	r3,#1
	mov	r2,0x83
	mov	r1,0x82
	ljmp	ROM_ENQUEUE_FIRMWARE_EVENT

_rom_macid_is_enabled::
	mov	r7,0x82
	lcall	ROM_MACID_IS_ENABLED
	mov	0x82,r7
	ret

_rom_set_macid_media::
	mov	r7,0x83
	mov	r5,0x82
	ljmp	ROM_SET_MACID_MEDIA

_rom_read_xdata_page_zero::
	mov	r7,0x82
	lcall	ROM_READ_XDATA_PAGE_ZERO
	mov	0x82,r7
	ret
