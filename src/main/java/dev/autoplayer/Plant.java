package dev.autoplayer;

import com.gregtechceu.gtceu.api.capability.IControllable;
import com.gregtechceu.gtceu.api.cover.CoverDefinition;
import com.gregtechceu.gtceu.api.item.IComponentItem;
import com.gregtechceu.gtceu.api.item.tool.GTToolType;
import com.gregtechceu.gtceu.api.item.tool.ToolHelper;
import com.gregtechceu.gtceu.api.machine.MetaMachine;
import com.gregtechceu.gtceu.api.machine.feature.IAutoOutputFluid;
import com.gregtechceu.gtceu.api.machine.feature.IAutoOutputItem;
import com.gregtechceu.gtceu.api.machine.feature.multiblock.IMaintenanceMachine;
import com.gregtechceu.gtceu.api.machine.trait.NotifiableItemStackHandler;
import com.gregtechceu.gtceu.api.pipenet.IPipeNode;
import com.gregtechceu.gtceu.common.cover.ConveyorCover;
import com.gregtechceu.gtceu.common.item.CoverPlaceBehavior;
import com.gregtechceu.gtceu.common.item.IntCircuitBehaviour;
import com.gregtechceu.gtceu.config.ConfigHolder;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.item.ItemStack;
import java.util.ArrayList;
import java.util.List;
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
    /** A GregTech tool with too few uses left for even one craft. The bot counts those as gone. */
    private static boolean spent(ItemStack stack) {
        return stack.getItem() instanceof com.gregtechceu.gtceu.api.item.IGTTool && stack.isDamageableItem()
                && stack.getMaxDamage()-stack.getDamageValue()<8;
    }
    static Map<String,Object> trash(ServerPlayer p,Command c) {
        check(disposable(c.block()) || c.block().startsWith("gtceu:"),"Not on the trash list");
        var node = p.server.getCommands().getDispatcher().getRoot().getChild("trashcan");
        check(node!=null && node.canUse(p.createCommandSourceStack()),"This server has no trash can");
        var item = item(c.block());
        int left = c.count();
        for (int i=0;i<36 && left>0;i++) {
            var stack = p.getInventory().getItem(i);
            if (stack.is(item) && (disposable(c.block()) ? !stack.hasTag() : spent(stack))) left -= stack.split(Math.min(left,stack.getCount())).getCount();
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

    /** A screwdriver lets a machine take goods in where it puts them out. */
    private static boolean both(ServerPlayer p,boolean already) {
        if (!already) ToolHelper.damageItem(tool(p,GTToolType.SCREWDRIVER),p);
        return true;
    }

    static Map<String,Object> run(ServerPlayer p,Command c) {
        var pos = new BlockPos(c.x(),c.y(),c.z());
        check(reachable(p,pos),"Machine must be visible and within reach");
        var side = Direction.byName(c.side());
        if (c.action().equals("connect")) return connect(p,pos,side);
        if (c.action().equals("shutter")) return shutter(p,pos,side);
        var machine = MetaMachine.getMachine(p.serverLevel(),pos);
        check(machine!=null,"No GregTech machine here");
        switch (c.action()) {
            case "face" -> {  // What a wrench does on the matching part of the grid.
                if (machine.getFrontFacing()!=side) {
                    check(machine.isFacingValid(side),"This block cannot face that way");
                    var wrench = tool(p,GTToolType.WRENCH);
                    machine.setFrontFacing(side);
                    check(machine.getFrontFacing()==side,"The block did not turn");
                    ToolHelper.damageItem(wrench,p);
                }
                // Placed from above, a controller lies on its back and stays upside down when its front turns. Then it never forms.
                if (side.getAxis().isHorizontal() && machine instanceof com.gregtechceu.gtceu.api.machine.multiblock.MultiblockControllerMachine heart
                        && heart.getUpwardsFacing()!=Direction.NORTH) {
                    tool(p,GTToolType.WRENCH);
                    heart.setUpwardsFacing(Direction.NORTH);
                }
                return Map.of("front",side.getName(),"pos",xyz(pos));
            }
            case "maintain" -> { return maintain(p,machine); }
            case "cover" -> { return cover(p,machine,side,item(c.block())); }
            case "uncover" -> {
                if (machine.getCoverContainer().getCoverAtSide(side)!=null) {
                    var crowbar = tool(p,GTToolType.CROWBAR);
                    check(machine.getCoverContainer().removeCover(side,p),"The cover does not come off");
                    ToolHelper.damageItem(crowbar,p);
                }
                return Map.of("side",side.getName(),"pos",xyz(pos));
            }
            case "toggle" -> {  // What a soft mallet does. A paused machine keeps its progress.
                check(machine instanceof IControllable,"This block has no switch");
                var control = (IControllable) machine;
                if (control.isWorkingEnabled()!=(c.count()>0)) {
                    var mallet = tool(p,GTToolType.SOFT_MALLET);
                    control.setWorkingEnabled(c.count()>0);
                    ToolHelper.damageItem(mallet,p);
                }
                return Map.of("on",control.isWorkingEnabled());
            }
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
                if (Wiring.feeds(p.serverLevel(),pos,side)) out.setAllowInputFromOutputSideItems(both(p,out.isAllowInputFromOutputSideItems()));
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
                if (Wiring.feeds(p.serverLevel(),pos,side)) out.setAllowInputFromOutputSideFluids(both(p,out.isAllowInputFromOutputSideFluids()));
                ToolHelper.damageItem(wrench,p);
                return Map.of("side",c.side());
            }
        }
    }

    /** Put a cover from the bag on one side, like a click on the matching part of the grid. A conveyor starts out exporting. */
    private static Map<String,Object> cover(ServerPlayer p,MetaMachine machine,Direction side,net.minecraft.world.item.Item item) {
        var covers = machine.getCoverContainer();
        CoverDefinition kind = null;
        if (item instanceof IComponentItem parts) for (var part : parts.getComponents())
            if (part instanceof CoverPlaceBehavior behavior) kind = behavior.coverDefinition();
        check(kind!=null,"Not a cover");
        var there = covers.getCoverAtSide(side);
        if (there==null) {
            ItemStack stack = ItemStack.EMPTY;
            for (int i=0;i<36 && stack.isEmpty();i++) if (p.getInventory().getItem(i).is(item)) stack = p.getInventory().getItem(i);
            check(!stack.isEmpty(),"No such cover in the bag");
            check(covers.canPlaceCoverOnSide(kind,side) && covers.placeCoverOnSide(side,stack,kind,p),"The cover does not fit there");
            stack.shrink(1);
            there = covers.getCoverAtSide(side);
        }
        check(there!=null && there.coverDefinition==kind,"Another cover sits there");
        return Map.of("side",side.getName(),"mode",there instanceof ConveyorCover c ? c.getIo().name() : "","pos",xyz(machine.getPos()));
    }

    /** Clears each problem that the bag has the right tool for, like the button on the hatch. */
    private static Map<String,Object> maintain(ServerPlayer p,MetaMachine machine) {
        check(machine instanceof IMaintenanceMachine,"No maintenance hatch here");
        var hatch = (IMaintenanceMachine) machine;
        var missing = new ArrayList<String>();
        // The order of the bits that a maintenance hatch keeps. A set bit is in order.
        var order = List.of(GTToolType.WRENCH,GTToolType.SCREWDRIVER,GTToolType.SOFT_MALLET,
                GTToolType.HARD_HAMMER,GTToolType.WIRE_CUTTER,GTToolType.CROWBAR);
        for (int i=0;i<order.size();i++) {
            if ((hatch.getMaintenanceProblems()>>i & 1)==1) continue;
            ItemStack tool = null;
            for (int k=0;k<36 && tool==null;k++) if (ToolHelper.is(p.getInventory().getItem(k),order.get(i))) tool = p.getInventory().getItem(k);
            if (tool==null) {
                missing.add(order.get(i).name);
                continue;
            }
            hatch.setMaintenanceFixed(i);
            ToolHelper.damageItem(tool,p);
        }
        return Map.of("left",hatch.getNumMaintenanceProblems(),"missing",missing);
    }

    /** Make one side of a pipe one-way, like sneaking with a wrench. It still gives, but takes nothing back. */
    private static Map<String,Object> shutter(ServerPlayer p,BlockPos pos,Direction side) {
        check(p.serverLevel().getBlockEntity(pos) instanceof IPipeNode,"No pipe here");
        var node = (IPipeNode<?,?>) p.serverLevel().getBlockEntity(pos);
        check(node.canHaveBlockedFaces(),"This kind of pipe has no shutters");
        check(node.isConnected(side),"Connect this side first");
        if (!node.isBlocked(side)) {
            var tool = tool(p,node.getPipeBlock().getPipeTuneTool());
            node.setBlocked(side,true);
            check(node.isBlocked(side),"The side did not close");
            ToolHelper.damageItem(tool,p);
        }
        return Map.of("shuttered",side.getName(),"pos",xyz(pos));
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
