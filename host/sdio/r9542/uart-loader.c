#include <stdint.h>

#define UART ((volatile uint32_t *)0x05000000u)
#define UART_LCR 3
#define UART_LSR 5
#define UART_DR 1u
#define UART_THRE (1u << 5)
#define UART_TEMT (1u << 6)
#define REPORT ((volatile const uint32_t *)0x3f210u)

static void send_byte(uint8_t value)
{
    while (!(UART[UART_LSR] & UART_THRE))
        ;
    UART[0] = value;
}

static uint8_t read_byte(void)
{
    while (!(UART[UART_LSR] & UART_DR))
        ;
    return UART[0];
}

static void send_text(const char *text)
{
    while (*text)
        send_byte(*text++);
}

static void set_divisor(uint32_t divisor)
{
    while (!(UART[UART_LSR] & UART_TEMT))
        ;
    UART[UART_LCR] = 0x83;
    UART[0] = divisor;
    UART[1] = 0;
    UART[UART_LCR] = 0x03;
}

static uint32_t read_word(void)
{
    uint32_t word = 0;

    for (unsigned int shift = 0; shift < 32; shift += 8)
        word |= (uint32_t)read_byte() << shift;

    return word;
}

static void receive_piece(uint8_t *destination, uint32_t maximum_size)
{
    uint32_t size = read_word();
    uint32_t expected = read_word();
    uint32_t checksum = 0xffffffffu;

    if (!size || size > maximum_size) {
        send_byte('!');
        for (;;)
            ;
    }

    send_byte('>');
    for (uint32_t offset = 0; offset < size; ++offset) {
        const uint8_t byte = read_byte();

        destination[offset] = byte;
        checksum ^= byte;
        for (unsigned int bit = 0; bit < 8; ++bit)
            checksum = (checksum >> 1) ^ ((0u - (checksum & 1u)) & 0xedb88320u);
        if ((offset + 1) % 512 == 0 && offset + 1 < size)
            send_byte('~');
    }

    if (~checksum != expected) {
        send_byte('!');
        for (;;)
            ;
    }
    send_byte('+');
}

void receive_linux(void)
{
    if (REPORT[0] != 0x4d415244 || REPORT[1] != 1 ||
        ((REPORT[9] >> 16) & 0x7fff) != 512) {
        send_text("R9542 DDR training failed\r\n");
        for (;;)
            ;
    }

    volatile uint32_t *pins = (volatile uint32_t *)0x0300b028u;

    *pins = (*pins & ~0xf00u) | 0x400u;
    set_divisor(13);
    send_text("R9542 DDR ready. Send U at 115200.\r\n");
    while (read_byte() != 'U')
        ;
    set_divisor(3);
    while (read_byte() != '?')
        ;
    send_byte('R');
    receive_piece((uint8_t *)0x42000000u, 0x7200000);
    receive_piece((uint8_t *)0x49200000u, 0x200000);
    receive_piece((uint8_t *)0x49400000u, 0x1000000);
    while (read_byte() != 'B')
        ;
    set_divisor(13);
    send_text("R9542 UART boot entering Linux\r\n");

    __asm__ volatile ("dsb sy\n\tisb" ::: "memory");
    ((void (*)(uint32_t, uint32_t, uint32_t))0x42000000u)(0, ~0u, 0x49200000u);
    for (;;)
        ;
}
