	.area	CSEG (CODE)

_rom_write_xdata_page_zero::
	mov	r7,0x83
	mov	r5,0x82
	ljmp	0x321e

_rom_read_efuse_byte::
	; SDCC: destination in A:B, offset in DPH:DPL.
	; Keil: XDATA pointer in R3:R2:R1, offset in R6:R7.
	mov	r3,#1
	mov	r2,a
	mov	r1,0xf0
	mov	r6,0x83
	mov	r7,0x82
	lcall	0x2b27
	mov	0x82,r7
	ret

	.globl	_rom_reset_mcu_peripheral_sfrs
_rom_reset_mcu_peripheral_sfrs = 0x3277

	.globl	_rom_initialize_controller_tables
_rom_initialize_controller_tables = 0x2da7

_rom_delay::
	mov	r6,0x83
	mov	r7,0x82
	ljmp	0x32aa

_rom_delay_ms::
	mov	r6,0x83
	mov	r7,0x82
	ljmp	0x3206

	.globl	_rom_init_llt
_rom_init_llt = 0x29c5

_rom_read_efuse_to_tx_packet::
	lcall	0x11bd
	mov	0x82,r7
	ret

; 0x2d5c reads into big-endian XDATA 0x85b9–0x85bc.
_rom_read_indirect_register::
	mov	r6,0x83
	mov	r7,0x82
	ljmp	0x2d5c

; 0x2ea2 writes big-endian XDATA 0x85bb–0x85be.
_rom_write_indirect_register::
	mov	r6,0x83
	mov	r7,0x82
	ljmp	0x2ea2

; Use the ROM RF read sequence after its legacy six-bit register mask.
; The v28 I/O offload passes the full register byte to this sequence.
_rom_read_radio_register::
	mov	r6,0x83
	mov	r7,0x82
	mov	dptr,#0x8532
	mov	a,r6
	movx	@dptr,a
	inc	dptr
	mov	a,r7
	movx	@dptr,a
	mov	dptr,#0x8540
	clr	a
	movx	@dptr,a
	ljmp	0x2128

; Factory C51 unsigned division takes R6:R7 / R4:R5.
_rom_divide_by_five::
	mov	r6,0x83
	mov	r7,0x82
	mov	r4,#0
	mov	r5,#5
	lcall	0x2030
	mov	0x82,r7
	ret

; 0x2bed copies IDATA 0x16 bytes between Keil generic pointers. The
; source parameter uses IDATA 0x13–0x15, and R3:R2:R1 carries the destination.
_rom_copy_p2p_control::
	mov	0x13,#1
	mov	0x14,0x83
	mov	0x15,0x82
	mov	0x16,#1
	mov	r3,#1
	mov	r2,#0x81
	mov	r1,#0x41
	ljmp	0x2bed

; Both copy wrappers take the count immediately below the return address.
_rom_copy_xdata::
	mov	r2,a
	mov	r1,0xf0
	mov	r3,#1
	sjmp	rom_copy_setup

_rom_copy_patch_io_bytes::
	mov	r3,#0xfe
	mov	r2,#0x80
	mov	r1,#0x33
rom_copy_setup:
	mov	0x13,#1
	mov	0x14,0x83
	mov	0x15,0x82
	mov	a,sp
	add	a,#-2
	mov	r0,a
	mov	0x16,@r0
	ljmp	0x2bed

_rom_efuse_patch_section::
	mov	dptr,#0x81d4
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	movx	a,@dptr
	mov	r5,a
	lcall	0x31ea
	mov	0x82,r7
	ret

_rom_apply_patch_16bit_phy_value::
	movx	a,@dptr
	mov	r5,a
	inc	dptr
	movx	a,@dptr
	mov	r4,a
	mov	dptr,#0x81ed
	movx	@dptr,a
	inc	dptr
	mov	a,r5
	movx	@dptr,a
	mov	dptr,#0x81e6
	movx	a,@dptr
	mov	r7,a
	ljmp	0x2f96

_rom_apply_patch_32bit_phy_value::
	movx	a,@dptr
	mov	r7,a
	inc	dptr
	movx	a,@dptr
	mov	r6,a
	inc	dptr
	movx	a,@dptr
	mov	r5,a
	inc	dptr
	movx	a,@dptr
	mov	r4,a
	mov	dptr,#0x81e7
	lcall	0x20ce
	mov	dptr,#0x8596
	lcall	0x20ce
	mov	dptr,#0x81eb
	movx	a,@dptr
	mov	r6,a
	inc	dptr
	movx	a,@dptr
	mov	r7,a
	ljmp	0x2ee4

_rom_apply_patch_legacy_phy_value::
	mov	r5,0x82
	mov	r3,0x83
	mov	r7,#0
	ljmp	0x30c7

_rom_apply_patch_phy_value::
	mov	r5,0x82
	mov	r3,0x83
	mov	r7,#0
	ljmp	0x306a
