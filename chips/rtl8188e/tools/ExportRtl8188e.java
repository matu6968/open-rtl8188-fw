// Disassemble the combined RTL8188EUS image and write one decompiler
// file per firmware function, in the same shape as the RTL8188FTV queue.
//@category WiFiMCU

import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSet;
import ghidra.program.model.address.AddressSpace;
import ghidra.program.model.listing.FlowOverride;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.symbol.SourceType;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.TreeMap;

public class ExportRtl8188e extends GhidraScript {
    private static final int WALKER = 0x4549;
    private static final int ROM_RESET = 0x0226e4;
    private static final int FW_RESET = 0x02459b;

    @Override
    protected void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 4) {
            throw new IllegalArgumentException(
                "usage: ExportRtl8188e.java <outdir> <symbols.tsv> <fw-base> <fw-end>");
        }
        Path out = Path.of(args[0]);
        Path symbols = Path.of(args[1]);
        int fwBase = Integer.decode(args[2]);
        int fwEnd = Integer.decode(args[3]);
        Files.createDirectories(out);

        AddressSpace code = currentProgram.getAddressFactory().getAddressSpace("CODE");
        if (code == null) {
            throw new IllegalStateException("program has no CODE space");
        }
        byte[] reset = new byte[3];
        byte[] fw = new byte[3];
        currentProgram.getMemory().getBytes(code.getAddress(0), reset);
        currentProgram.getMemory().getBytes(code.getAddress(fwBase), fw);
        int resetWord = ((reset[0] & 0xFF) << 16) | ((reset[1] & 0xFF) << 8) | (reset[2] & 0xFF);
        int fwWord = ((fw[0] & 0xFF) << 16) | ((fw[1] & 0xFF) << 8) | (fw[2] & 0xFF);
        if (resetWord != ROM_RESET || fwWord != FW_RESET) {
            throw new IllegalArgumentException(String.format(
                "CODE bytes are %06x / %06x, expected %06x / %06x",
                resetWord, fwWord, ROM_RESET, FW_RESET));
        }

        Set<Integer> seeds = new HashSet<>();
        seeds.add(0);
        seeds.add(fwBase);
        seeds.add(WALKER);
        for (SymbolRow row : readSymbols(symbols)) {
            seeds.add(row.address);
        }
        for (int seed : seeds) {
            disassemble(code.getAddress(seed));
        }

        Set<Integer> tables = new HashSet<>();
        boolean grew = true;
        for (int pass = 0; grew && pass < 30; pass++) {
            monitor.checkCancelled();
            grew = false;
            List<Integer> more = new ArrayList<>();
            Instruction ins = currentProgram.getListing().getInstructions(true).next();
            List<Instruction> all = new ArrayList<>();
            for (Instruction cursor = ins; cursor != null; cursor = cursor.getNext()) {
                all.add(cursor);
            }
            for (Instruction cursor : all) {
                if (!cursor.getAddress().getAddressSpace().equals(code)) {
                    continue;
                }
                for (Address flow : cursor.getFlows()) {
                    if (!flow.getAddressSpace().equals(code)) {
                        continue;
                    }
                    int target = (int) flow.getOffset();
                    if (cursor.getFlowType().isCall() && target == WALKER) {
                        int site = (int) cursor.getAddress().getOffset();
                        if (tables.add(site)) {
                            cursor.setFlowOverride(FlowOverride.CALL_RETURN);
                            more.addAll(parseSwitch(code, cursor.getAddress().add(cursor.getLength())));
                            grew = true;
                        }
                    }
                    if (currentProgram.getListing().getInstructionAt(flow) == null) {
                        more.add(target);
                    }
                    if (cursor.getFlowType().isCall()
                            && currentProgram.getFunctionManager().getFunctionContaining(flow) == null) {
                        more.add(target);
                    }
                }
            }
            for (int target : more) {
                Address address = code.getAddress(target);
                if (currentProgram.getMemory().getBlock(address) == null) {
                    continue;
                }
                if (currentProgram.getListing().getInstructionAt(address) == null) {
                    disassemble(address);
                    grew = true;
                }
                if (currentProgram.getFunctionManager().getFunctionContaining(address) == null) {
                    createFunction(address, null);
                    grew = true;
                }
            }
        }

        for (SymbolRow row : readSymbols(symbols)) {
            Address address = code.getAddress(row.address);
            if (currentProgram.getListing().getInstructionAt(address) == null) {
                disassemble(address);
            }
            Function function = getFunctionAt(address);
            if (function == null && getFunctionContaining(address) == null) {
                function = createFunction(address, row.name);
            }
            if (function == null) {
                println("Review function boundary: " + address + " " + row.name);
                continue;
            }
            if (function.getEntryPoint().equals(address)
                    && !function.getName().equals(row.name)) {
                function.setName(row.name, SourceType.USER_DEFINED);
            }
            println(address + " " + function.getName());
        }

        analyzeAll(currentProgram);

        DecompInterface decomp = new DecompInterface();
        decomp.openProgram(currentProgram);
        int exported = 0;
        int failed = 0;
        List<String> failures = new ArrayList<>();
        try {
            TreeMap<Integer, Function> firmware = new TreeMap<>();
            for (Function function : currentProgram.getFunctionManager().getFunctions(true)) {
                Address entry = function.getEntryPoint();
                if (!entry.getAddressSpace().equals(code)) {
                    continue;
                }
                int offset = (int) entry.getOffset();
                if (offset >= fwBase && offset < fwEnd) {
                    firmware.put(offset, function);
                }
            }
            for (var item : firmware.entrySet()) {
                monitor.checkCancelled();
                Function function = item.getValue();
                DecompileResults result = decomp.decompileFunction(function, 30, monitor);
                String name = function.getName();
                int entry = item.getKey();
                if (!result.decompileCompleted() || result.getDecompiledFunction() == null) {
                    failed++;
                    String message = result.getErrorMessage() == null
                        ? "decompile failed" : result.getErrorMessage().replace('\n', ' ');
                    failures.add(String.format("%04x\t%s\t%s", entry, name, message));
                    continue;
                }
                String signature = result.getDecompiledFunction().getSignature();
                String body = result.getDecompiledFunction().getC();
                String text = "/* Ghidra decompiler output, not the readable source.\n"
                    + String.format(" * entry 0x%04X\n", entry)
                    + " * " + signature + "\n"
                    + " */\n\n"
                    + body
                    + (body.endsWith("\n") ? "" : "\n");
                Files.writeString(out.resolve(String.format("%04x.c", entry)), text,
                    StandardCharsets.UTF_8);
                exported++;
            }
        } finally {
            decomp.dispose();
        }
        if (!failures.isEmpty()) {
            Files.writeString(out.resolve("FAILURES.txt"),
                String.join("\n", failures) + "\n", StandardCharsets.UTF_8);
        }
        println("exported " + exported + " firmware functions, failed " + failed);
    }

    private List<Integer> parseSwitch(AddressSpace code, Address table) throws Exception {
        List<Integer> targets = new ArrayList<>();
        Address cursor = table;
        for (int row = 0; row < 128; row++) {
            int hi = getByte(cursor) & 0xFF;
            int lo = getByte(cursor.add(1)) & 0xFF;
            if (hi == 0 && lo == 0) {
                int def = ((getByte(cursor.add(2)) & 0xFF) << 8) | (getByte(cursor.add(3)) & 0xFF);
                clearListing(new AddressSet(table, cursor.add(3)));
                targets.add(def);
                return targets;
            }
            targets.add((hi << 8) | lo);
            cursor = cursor.add(3);
        }
        println("switch table at " + table + " has no terminator");
        return targets;
    }

    private static List<SymbolRow> readSymbols(Path path) throws Exception {
        List<SymbolRow> rows = new ArrayList<>();
        boolean header = true;
        for (String line : Files.readAllLines(path)) {
            if (header) {
                header = false;
                continue;
            }
            if (line.isBlank()) {
                continue;
            }
            String[] fields = line.split("\t", 4);
            rows.add(new SymbolRow(Integer.parseInt(fields[0], 16), fields[1]));
        }
        return rows;
    }

    private record SymbolRow(int address, String name) {}
}
