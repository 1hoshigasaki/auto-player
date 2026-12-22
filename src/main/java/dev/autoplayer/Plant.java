package dev.autoplayer;

import com.gregtechceu.gtceu.api.item.tool.GTToolType;
import com.gregtechceu.gtceu.api.item.tool.ToolHelper;
import com.gregtechceu.gtceu.api.machine.MetaMachine;
import com.gregtechceu.gtceu.api.machine.feature.IAutoOutputFluid;
import com.gregtechceu.gtceu.api.machine.feature.IAutoOutputItem;
import com.gregtechceu.gtceu.api.machine.trait.NotifiableItemStackHandler;
import com.gregtechceu.gtceu.api.pipenet.IPipeNode;
import com.gregtechceu.gtceu.common.item.IntCircuitBehaviour;
import com.gregtechceu.gtceu.config.ConfigHolder;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.item.ItemStack;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import static dev.autoplayer.Workshop.*;

/** Settings a player makes on machines and cables by hand, and the pack's trash can. */
final class Plant {
    /** Nothing outside these lists is ever destroyed, whatever the script asks for. */
    private static final Set<String> TRASH = Set.of("minecraft:cobblestone","minecraft:stone","minecraft:dirt","minecraft:coarse_dirt",
            "minecraft:rooted_dirt","minecraft:gravel","minecraft:sand","minecraft:red_sand","minecraft:granite","minecraft:diorite",
            "minecraft:andesite","minecraft:tuff","minecraft:calcite","minecraft:deepslate","minecraft:cobbled_deepslate","minecraft:basalt",
            "minecraft:smooth_basalt","minecraft:blackstone","minecraft:netherrack","minecraft:mud","minecraft:snowball",
            "minecraft:wheat_seeds","minecraft:rotten_flesh","minecraft:poisonous_potato","minecraft:spider_eye",
            "minecraft:sandstone","minecraft:soul_soil","minecraft:mangrove_roots","minecraft:oak_sapling","gtceu:rubber_sapling",
            "gtceu:tiny_dark_ash_dust","gtceu:netherrack_dust");
    private static final Pattern ROCK = Pattern.compile("gtceu:(marble|red_granite|basalt)(_cobblestone)?"
            +"|gtceu:((small|tiny)_)?(stone|granite|diorite|andesite|tuff|basalt|marble|red_granite|deepslate)_dust");

    static boolean disposable(String id) { return TRASH.contains(id) || ROCK.matcher(id).matches(); }

    /** The same result as putting plain stacks in the /trashcan screen of FTB Essentials, and only while the server offers it. */
    static Map<String,Object> trash(ServerPlayer p,Command c) {
        check(disposable(c.block()),"Not on the trash list");
        var node = p.server.getCommands().getDispatcher().getRoot().getChild("trashcan");
        check(node!=null && node.canUse(p.createCommandSourceStack()),"This server has no trash can");
        var item = item(c.block());
        int left = c.count();
        for (int i=0;i<36 && left>0;i++) {
            var stack = p.getInventory().getItem(i);
            if (stack.is(item) && !stack.hasTag()) left -= stack.split(Math.min(left,stack.getCount())).getCount();
        }
        check(left<c.count(),"Nothing to throw away");
        return Map.of("discarded",c.count()-left,"item",c.block());
    }

    private static ItemStack tool(ServerPlayer p,GTToolType type) {
        for (int i=0;i<36;i++) {
            var stack = p.getInventory().getItem(i);
            if (ToolHelper.is(stack,type)) return stack;
        }
        throw new IllegalArgumentException("Need a "+type.name);
    }

    static Map<String,Object> run(ServerPlayer p,Command c) {
        var pos = new BlockPos(c.x(),c.y(),c.z());
        check(reachable(p,pos),"Machine must be visible and within reach");
        var side = Direction.byName(c.side());
        if (c.action().equals("connect")) return connect(p,pos,side);
        var machine = MetaMachine.getMachine(p.serverLevel(),pos);
        check(machine!=null,"No GregTech machine here");
        switch (c.action()) {
            case "circuit" -> {
                check(ConfigHolder.INSTANCE.machines.ghostCircuit,"This pack needs a real programmed circuit");
                check(Machines.call(machine,"getCircuitInventory") instanceof NotifiableItemStackHandler,"No circuit slot");
                var slot = (NotifiableItemStackHandler) Machines.call(machine,"getCircuitInventory");
                check(slot.getSlots()==1,"No circuit slot");
                slot.setStackInSlot(0,c.count()==0 ? ItemStack.EMPTY : IntCircuitBehaviour.stack(c.count()));
                return Map.of("circuit",c.count());
            }
            case "output_items" -> {
                check(machine instanceof IAutoOutputItem out && out.hasAutoOutputItem(),"No item output");
                check(side!=machine.getFrontFacing(),"The front cannot be an output");
                var wrench = tool(p,GTToolType.WRENCH);
                var out = (IAutoOutputItem) machine;
                out.setOutputFacingItems(side);
                out.setAutoOutputItems(true);
                ToolHelper.damageItem(wrench,p);
                return Map.of("side",c.side());
            }
            default -> {
                check(machine instanceof IAutoOutputFluid out && out.hasAutoOutputFluid(),"No fluid output");
                check(side!=machine.getFrontFacing(),"The front cannot be an output");
                var wrench = tool(p,GTToolType.WRENCH);
                var out = (IAutoOutputFluid) machine;
                out.setOutputFacingFluids(side);
                out.setAutoOutputFluids(true);
                ToolHelper.damageItem(wrench,p);
                return Map.of("side",c.side());
            }
        }
    }

    /** Open one side of a cable or pipe with the tool a player would use. This pack does not open them by itself. */
    @SuppressWarnings({"rawtypes","unchecked"})
    private static Map<String,Object> connect(ServerPlayer p,BlockPos pos,Direction side) {
        check(p.serverLevel().getBlockEntity(pos) instanceof IPipeNode,"No cable or pipe here");
        var node = (IPipeNode) p.serverLevel().getBlockEntity(pos);
        if (!node.isConnected(side)) {
            var block = node.getPipeBlock();
            check(block.canConnect(node,side),"Nothing to connect on this side");
            var tool = tool(p,block.getPipeTuneTool());
            node.setConnection(side,true,false);
            check(node.isConnected(side),"The cable did not connect");
            ToolHelper.damageItem(tool,p);
        }
        return Map.of("connected",side.getName(),"pos",xyz(pos));
    }
}
