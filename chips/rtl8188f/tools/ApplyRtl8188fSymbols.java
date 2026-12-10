// Apply the checked RTL8188FTV code address map.
//@category WiFiMCU

import ghidra.app.script.GhidraScript;
import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSet;
import ghidra.program.model.address.AddressSpace;
import ghidra.program.model.listing.FlowOverride;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.symbol.SourceType;

import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Set;

public class ApplyRtl8188fSymbols extends GhidraScript {
    private static final String STOCK_CODE_SHA256 =
        "fa9314d94a6218dadbbefaa9d78528962ae959a374ba9bbe674444d33ae3db33";
    private static final Set<String> PREVIOUS_NAMES =
        Set.of("RomStartup", "FwVectorReset", "FwReset", "ApplyInitTable", "fw_isr_c856",
               "enable_tx_template_registers");

    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 1) {
            throw new IllegalArgumentException("usage: ApplyRtl8188fSymbols.java <symbols.tsv>");
        }
        AddressSpace code = currentProgram.getAddressFactory().getAddressSpace("CODE");
        byte[] image = new byte[0xd1fc];
        if (code == null || currentProgram.getMemory().getBytes(code.getAddress(0), image) != image.length ||
            !HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(image)).equals(STOCK_CODE_SHA256)) {
            throw new IllegalArgumentException("program CODE bytes differ from the RTL8188FTV reference image");
        }

        Address dispatcher = code.getAddress(0x8ad9);
        Address call = code.getAddress(0x8ae4);
        new DisassembleCommand(dispatcher, new AddressSet(dispatcher, code.getAddress(0x8ae6)), false)
            .applyTo(currentProgram, monitor);
        Instruction jumpViaTable = getInstructionAt(call);
        if (jumpViaTable == null) {
            throw new IllegalStateException("could not disassemble the inline-table call at " + call);
        }
        jumpViaTable.setFlowOverride(FlowOverride.CALL_RETURN);

        for (String line : Files.readAllLines(Path.of(args[0])).stream().skip(1).toList()) {
            if (line.isBlank()) continue;
            monitor.checkCancelled();
            String[] symbol = line.split("\t", 4);
            Address address = code.getAddress(Integer.parseInt(symbol[0], 16));
            Function function = getFunctionAt(address);
            if (function == null && getFunctionContaining(address) == null) {
                disassemble(address);
                function = createFunction(address, symbol[1]);
            }
            if (function == null) {
                println("Review function boundary: " + address + " " + symbol[1]);
                continue;
            }
            String previousName = function.getName();
            if (!previousName.equals(symbol[1])) {
                if (function.getSymbol().getSource() == SourceType.USER_DEFINED &&
                    !PREVIOUS_NAMES.contains(previousName)) {
                    println("Preserved existing label: " + address + " " + previousName);
                    continue;
                }
                function.setName(symbol[1], SourceType.USER_DEFINED);
            }
            println(address + " " + function.getName());
        }
    }
}
