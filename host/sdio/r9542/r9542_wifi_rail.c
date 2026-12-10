// SPDX-License-Identifier: GPL-2.0-only
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/of.h>

#define RSB_BASE 0x07083000
#define RSB_GATE 0x070101bc
#define RSB_CTRL 0x00
#define RSB_INTE 0x08
#define RSB_INTS 0x0c
#define RSB_ADDR 0x10
#define RSB_DATA 0x1c
#define RSB_CMD  0x2c
#define RSB_DAR  0x30
#define RSB_START BIT(7)
#define RSB_RESULT_BITS 0x7
#define RSB_SUCCESS BIT(0)
#define RSB_PMIC858_ADDR (0x2d << 16)
#define RSB_READ8 0x8b
#define RSB_WRITE8 0x4e
#define PMIC_ID 0x03
#define PMIC_OUTPUT_ENABLE 0x10
#define PMIC_DCDC6_VOLTAGE 0x18
#define DCDC6_ENABLE BIT(5)
#define DCDC6_SELECTOR_MASK 0x1f
#define DCDC6_3300_MV_SELECTOR 28

static bool enable_wifi_rail;
module_param(enable_wifi_rail, bool, 0444);
MODULE_PARM_DESC(enable_wifi_rail, "Enable the R9542 Wi-Fi rail at its stock 3.3 V");

static int pmic_transfer(void __iomem *rsb, u8 reg, u8 *value, bool write)
{
	u32 control, status;
	int ret;

	ret = readl_poll_timeout(rsb + RSB_CTRL, control,
				 !(control & RSB_START), 10, 20000);
	if (ret)
		return ret;

	writel(readl(rsb + RSB_INTS), rsb + RSB_INTS);
	writel(reg, rsb + RSB_ADDR);
	writel(RSB_PMIC858_ADDR, rsb + RSB_DAR);
	if (write)
		writel(*value, rsb + RSB_DATA);
	writel(write ? RSB_WRITE8 : RSB_READ8, rsb + RSB_CMD);
	writel(RSB_START, rsb + RSB_CTRL);

	ret = readl_poll_timeout(rsb + RSB_INTS, status,
				 status & RSB_RESULT_BITS, 10, 20000);
	if (ret)
		return ret;

	writel(status, rsb + RSB_INTS);
	if ((status & RSB_RESULT_BITS) != RSB_SUCCESS)
		return -EIO;
	if (!write)
		*value = readl(rsb + RSB_DATA);
	return 0;
}

static int __init r9542_wifi_rail_init(void)
{
	struct device_node *root;
	const char *model;
	void __iomem *gate, *rsb;
	u8 chip, outputs, selector;
	int ret;

	root = of_find_node_by_path("/");
	ret = of_property_read_string(root, "model", &model);
	if (ret || strcmp(model, "Dreame R9542 SDIO diagnostic"))
		ret = -ENODEV;
	of_node_put(root);
	if (ret)
		return ret;

	gate = ioremap(RSB_GATE, sizeof(u32));
	if (!gate)
		return -ENOMEM;
	/* FES1 leaves the RSB clock enabled and the bus initialized. */
	ret = (readl(gate) & (BIT(0) | BIT(16))) == (BIT(0) | BIT(16)) ? 0 : -ENODEV;
	iounmap(gate);
	if (ret)
		return ret;

	rsb = ioremap(RSB_BASE, 0x100);
	if (!rsb)
		return -ENOMEM;
	ret = pmic_transfer(rsb, PMIC_ID, &chip, false);
	if (ret || (chip & 0xcf) != 0x44) {
		ret = ret ?: -ENODEV;
		goto unmap;
	}
	ret = pmic_transfer(rsb, PMIC_OUTPUT_ENABLE, &outputs, false);
	if (ret)
		goto unmap;
	ret = pmic_transfer(rsb, PMIC_DCDC6_VOLTAGE, &selector, false);
	if (ret)
		goto unmap;
	pr_info("r9542-wifi-rail: AXP858 %#x DCDC6 enabled=%u selector=%u\n",
		chip, !!(outputs & DCDC6_ENABLE), selector & DCDC6_SELECTOR_MASK);
	if (!enable_wifi_rail)
		goto unmap;
	if (outputs & DCDC6_ENABLE) {
		if ((selector & DCDC6_SELECTOR_MASK) != DCDC6_3300_MV_SELECTOR)
			ret = -ERANGE;
		goto unmap;
	}

	selector = (selector & ~DCDC6_SELECTOR_MASK) | DCDC6_3300_MV_SELECTOR;
	ret = pmic_transfer(rsb, PMIC_DCDC6_VOLTAGE, &selector, true);
	if (ret)
		goto unmap;
	outputs |= DCDC6_ENABLE;
	ret = pmic_transfer(rsb, PMIC_OUTPUT_ENABLE, &outputs, true);
	if (!ret)
		pr_info("r9542-wifi-rail: enabled DCDC6 at 3.3 V\n");

unmap:
	iounmap(rsb);
	return ret;
}

static void __exit r9542_wifi_rail_exit(void)
{
}

module_init(r9542_wifi_rail_init);
module_exit(r9542_wifi_rail_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("R9542 RAM diagnostic Wi-Fi regulator");
