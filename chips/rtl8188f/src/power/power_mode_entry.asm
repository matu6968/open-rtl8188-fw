	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_apply_power_mode_parameters
	.globl	_handle_power_mode
	.globl	_save_h2c_payload

; Keil native payload argument is tag:high:low in R3:R2:R1.
_apply_native_power_mode_parameters::
	lcall	_save_h2c_payload
	ljmp	_apply_power_mode_parameters

_handle_native_power_mode::
	lcall	_save_h2c_payload
	ljmp	_handle_power_mode

_rom_set_power_parameter::
	mov	r7,0x83
	mov	r5,0x82
	ljmp	ROM_SET_POWER_PARAMETER

_rom_apply_saved_power_mode::
	mov	dptr,#0x93c3
	movx	a,@dptr
	mov	r3,a
	inc	dptr
	movx	a,@dptr
	mov	r2,a
	inc	dptr
	movx	a,@dptr
	mov	r1,a
	ljmp	ROM_APPLY_SAVED_POWER_MODE
