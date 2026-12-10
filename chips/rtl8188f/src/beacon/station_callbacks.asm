	.area	STATION_CALLBACK (ABS,CODE)
	.org	0x816d
	ljmp	_reset_beacon_tracking_entry
	.globl	_reset_beacon_tracking_entry
