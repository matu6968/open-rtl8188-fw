	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_save_h2c_payload
	.globl	_configure_macid_rate

_configure_native_macid_rate::
	lcall	_save_h2c_payload
	ljmp	_configure_macid_rate

_rom_apply_macid_rate::
	mov	r7,0x82
	ljmp	ROM_APPLY_MACID_RATE
