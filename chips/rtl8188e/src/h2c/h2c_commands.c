#include "mcs51_access.h"
#include "mailboxes.h"
#include "rom.h"
#include "runtime.h"
#include "station.h"

/* v28 command 0x00, stock 0x7355. Offsets are relative to the beacon queue. */
void set_reserved_pages(const volatile __xdata unsigned char *parameters)
{
    unsigned char i;
    unsigned char boundary = XDATA(0x0209);

    IDATA(0x54) = boundary;
    for (i = 0; i < 7; ++i)
        XDATA(0x8044u + i) = boundary + parameters[i];
}

/* v28 command 0x12, stock 0x6f8a. A value of one requests five eFuse bytes. */
void request_efuse_report(const volatile __xdata unsigned char *parameters)
{
    static const __code unsigned char offsets[] = {0xf5, 0xf6, 0xf4, 0xf3, 0xf2};
    unsigned char i;

    XDATA(0x8137) = parameters[0];
    if (XDATA(0x8137) != 1)
        return;

    for (i = 0; i < sizeof(offsets); ++i) {
        if (rom_read_efuse_byte(0x823b0000ul | offsets[i]) == 1)
            XDATA(0x823cu + i) = XDATA(0x823b);
    }
    XDATA(0x8244) = XDATA(0x823f);
    XDATA(0x8245) = XDATA(0x8240);
    XDATA(0x8246) = 0x12;
    XDATA(0x8254) = sizeof(offsets);
    for (i = 0; i < sizeof(offsets); ++i)
        XDATA(0x8248u + i) = XDATA(0x823cu + i);

    queue_controller_event((const volatile __xdata unsigned char *)0x8246);
    XDATA(0x82a9) = HOST_WORK_C2H;
    signal_scheduler_task(2);
    XDATA(HOST_WORK_FLAGS) |= XDATA(0x82a9);
    XDATA(0x8137) = 0;
}

/* Stock 0x7423 and 0x7432. These commands update station control bytes. */
void set_station_control_flag(const volatile __xdata unsigned char *parameters)
{
    unsigned char value = parameters[0] & 1;
    XDATA(0x81be) = (XDATA(0x81be) & 0xfe) | value;
}

void set_station_option(const volatile __xdata unsigned char *parameters)
{
    XDATA(0x81ae) = parameters[0];
}

/* v28 command 0xc0, stock 0x67a2. Store the two TSF reset request bytes. */
void set_tsf_reset_request(const volatile __xdata unsigned char *parameters)
{
    XDATA(0x81bc) = parameters[0];
    XDATA(0x81bd) = parameters[1];
}

/* Stock 0x66e7. Keep the stock generic-pointer scratch for adjacent handlers. */
void dispatch_host_command(const volatile __xdata unsigned char *entry)
{
    const volatile __xdata unsigned char *parameters = entry + 1;
    unsigned int address = (unsigned int)parameters;
    unsigned char command = entry[0];

    XDATA(0x8238) = 1;
    XDATA(0x8239) = (unsigned char)(address >> 8);
    XDATA(0x823a) = (unsigned char)address;
    XDATA(0x8237) = command;

    switch (command) {
    case 0x00:
        set_reserved_pages(parameters);
        break;
    case 0x01:
        apply_media_status(parameters);
        break;
    case 0x12:
        request_efuse_report(parameters);
        break;
    case 0x14:
        set_station_control_flag(parameters);
        break;
    case 0x20:
        apply_power_mode(parameters);
        break;
    case 0x24:
        configure_p2p_offload(parameters);
        break;
    case 0x25:
        set_station_option(parameters);
        break;
    case 0x26:
        configure_beacon_template(parameters);
        break;
    case 0x27:
        configure_template_schedule(parameters);
        break;
    case 0xc0:
        set_tsf_reset_request(parameters);
        break;
    default:
        XDATA(0x01c0) |= 1;
        XDATA(0x01c2) = XDATA(0x8237);
        break;
    }
}
