	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_rom_resume_state_14
	.globl	_rom_resume_state_6
	.globl	_rom_resume_state_8
	.globl	_rom_prepare_state_0
	.globl	_rom_prepare_state_2
	.globl	_rom_prepare_state_8
	.globl	_rom_prepare_state_14
	.globl	_request_radio_power_transition

_rom_resume_state_14 = ROM_RESUME_STATE_14
_rom_resume_state_6 = ROM_RESUME_STATE_6
_rom_resume_state_8 = ROM_RESUME_STATE_8
_rom_prepare_state_0 = ROM_PREPARE_STATE_0
_rom_prepare_state_2 = ROM_PREPARE_STATE_2
_rom_prepare_state_8 = ROM_PREPARE_STATE_8
_rom_prepare_state_14 = ROM_PREPARE_STATE_14

_rom_resume_state_0::
	mov	r7,0x82
	ljmp	ROM_RESUME_STATE_0

_rom_prepare_state_6::
	mov	r7,0x82
	ljmp	ROM_PREPARE_STATE_6

_native_request_radio_power_transition::
	mov	0x83,r7
	mov	0x82,r5
	ljmp	_request_radio_power_transition
