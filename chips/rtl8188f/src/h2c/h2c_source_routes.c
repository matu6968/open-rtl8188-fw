#include "mcs51_access.h"
#include "regs.h"

#include "h2c.h"
#include "power.h"
#include "rate.h"
#include "station.h"
#include "wowlan.h"

typedef void (*command_entry)(void);

static void report_unknown_command(void)
{
    XDATA(REG_MCUTST1) |= 1;
    XDATA(REG_MCUTST1 + 2) = XDATA(0x93bf);
}

static void return_without_handler(void)
{
    /* Stock opcodes 0x15 and 0x47 dispatch to the RET at 0x8ba9. */
}

/* Entries consume the native Keil pointer restored by the dispatch bridge. */
#ifdef FW_PROFILE_WOWLAN
command_entry h2c_route(unsigned char opcode)
{
    switch (opcode) {
    case 0x00: return handle_reserved_pages;
    case 0x01: return handle_native_media_status;
    case 0x03: return rom_h2c_keep_alive;
    case 0x04: return handle_link_check_entry;
    case 0x20: return handle_native_power_mode;
    case 0x25: return h2c_store_parameter_25_entry;
    case 0x27: return handle_inactive_power;
    case 0x40:
    case 0x42: return return_without_handler;
    case 0x80: return handle_wowlan_control_entry;
    case 0x81: return handle_remote_wake_entry;
    case 0x82: return rom_h2c_cipher_info;
    case 0x83: return rom_h2c_offload_pages;
    case 0x84: return rom_h2c_offload_pages_2;
    case 0x88: return handle_wowlan_pages_entry;
    default: return report_unknown_command;
    }
}
#else
command_entry h2c_route(unsigned char opcode)
{
#ifdef FW_PROFILE_POWER_SAVE
    if (opcode == 0x00)
        return handle_reserved_pages;
    if (opcode == 0x27)
        return handle_inactive_power;
#endif
    switch (opcode) {
    case 0x01: return handle_native_media_status;
    case 0x14: return h2c_update_option_entry;
#ifndef FW_PROFILE_POWER_SAVE
    case 0x15: return return_without_handler;
#endif
    case 0x20: return handle_native_power_mode;
    case 0x25: return h2c_store_parameter_25_entry;
    case 0x40: return configure_native_macid_rate;
    case 0x42: return handle_rom_rssi_command;
#ifdef FW_PROFILE_POWER_SAVE
    case 0x15:
#endif
    case 0x47: return return_without_handler;
    case 0x49: return h2c_store_parameter_49_entry;
    default: return report_unknown_command;
    }
}
#endif
