	.include "rom.inc"

	.area	BEACON_TIMING_CALLBACK (ABS,CODE)
	.org	0x8167
	ljmp	native_update_firmware_beacon_timing
	.org	0x816a
	ljmp	_adjust_firmware_beacon_watchdog

	.area	CSEG (CODE)
	.globl	_rom_service_beacon_power_mode
	.globl	_rom_recover_beacon_power_mode
	.globl	_rom_rearm_beacon_window
	.globl	_rom_adjust_beacon_watchdog
	.globl	_adjust_firmware_beacon_watchdog
	.globl	_update_firmware_beacon_timing

_rom_service_beacon_power_mode = ROM_SERVICE_BEACON_POWER_MODE
_rom_recover_beacon_power_mode = ROM_RECOVER_BEACON_POWER_MODE
_rom_rearm_beacon_window = ROM_REARM_BEACON_WINDOW
_rom_adjust_beacon_watchdog = ROM_ADJUST_BEACON_WATCHDOG

native_update_firmware_beacon_timing:
	mov	0x82,r7
	mov	0x83,r5
	mov	0xf0,r3
	clr	a
	ljmp	_update_firmware_beacon_timing

_rom_update_beacon_timing::
	mov	dptr,#0x85d7
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	movx	a,@dptr
	mov	r5,a
	mov	dptr,#0x85de
	movx	a,@dptr
	mov	r3,a
	ljmp	ROM_UPDATE_BEACON_TIMING

_rom_disable_fw_interrupt_bits::
	mov	r7,0x83
	mov	r5,0x82
	ljmp	ROM_DISABLE_FW_INTERRUPT_BITS

_rom_reload_beacon_timeout::
	mov	r3,#0
	mov	r5,#0
	mov	r6,#1
	mov	r7,#0x54
	ljmp	ROM_RELOAD_TIMER

_rom_reload_template_timer::
	mov	r7,0x82
	mov	r3,#0
	mov	r5,#0
	mov	r6,#1
	ljmp	ROM_RELOAD_TIMER

_rom_select_template_slot::
	mov	r7,0x82
	mov	r5,#0
	mov	r4,#0
	lcall	ROM_SELECT_TEMPLATE_SLOT
	mov	0x82,r7
	ret

_rom_program_tx_template::
	mov	dptr,#0x94f6
	movx	a,@dptr
	mov	r4,a
	inc	dptr
	movx	a,@dptr
	mov	r5,a
	mov	dptr,#0x94f4
	movx	a,@dptr
	mov	r7,a
	ljmp	ROM_PROGRAM_TX_TEMPLATE

_rom_program_rx_template::
	mov	dptr,#0x9485
	movx	a,@dptr
	mov	r7,a
	mov	dptr,#0x9482
	movx	a,@dptr
	mov	r4,a
	inc	dptr
	movx	a,@dptr
	mov	r5,a
	ljmp	ROM_PROGRAM_RX_TEMPLATE

_rom_read_template_radio::
	mov	dptr,#0x94be
	movx	a,@dptr
	mov	r7,a
	mov	dptr,#0x94c0
	movx	a,@dptr
	mov	r5,a
	lcall	ROM_READ_TEMPLATE_RADIO
	mov	0x82,r7
	mov	0x83,r6
	mov	0xf0,r5
	mov	a,r4
	ret

_rom_write_template_radio::
	mov	dptr,#0x94be
	movx	a,@dptr
	mov	r7,a
	mov	dptr,#0x94c0
	movx	a,@dptr
	mov	r5,a
	ljmp	ROM_WRITE_TEMPLATE_RADIO

; Read a little-endian TSF word in the stock MMIO order (1, 0, 2, 3).
; Keep the bytes in registers for SDCC's ACC:B:DPH:DPL return.
_read_template_tsf::
	mov	r0,0x82
	mov	r1,0x83
	inc	dptr
	movx	a,@dptr
	mov	r6,a
	mov	0x82,r0
	mov	0x83,r1
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	inc	dptr
	movx	a,@dptr
	mov	0xf0,a
	inc	dptr
	movx	a,@dptr
	mov	0x82,r7
	mov	0x83,r6
	ret

_rom_handle_buffered_beacon::
	mov	r7,0x82
	ljmp	ROM_HANDLE_BUFFERED_BEACON

_rom_enable_fw_interrupt_bits::
	mov	r7,0x83
	mov	r5,0x82
	ljmp	ROM_ENABLE_FW_INTERRUPT_BITS

_rom_enable_extended_interrupt_bits::
	mov	r7,0x83
	mov	r5,0x82
	ljmp	ROM_ENABLE_EXTENDED_INTERRUPT_BITS

_rom_disable_extended_interrupt_bits::
	mov	r7,0x83
	mov	r5,0x82
	ljmp	ROM_DISABLE_EXTENDED_INTERRUPT_BITS
