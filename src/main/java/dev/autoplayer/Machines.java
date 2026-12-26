package dev.autoplayer;

import com.gregtechceu.gtceu.api.machine.MetaMachine;
import com.gregtechceu.gtceu.api.machine.WorkableTieredMachine;
import com.gregtechceu.gtceu.api.pipenet.IPipeNode;
import com.gregtechceu.gtceu.api.machine.steam.SimpleSteamMachine;
import com.gregtechceu.gtceu.common.machine.steam.SteamSolidBoilerMachine;
import com.gregtechceu.gtceu.common.machine.steam.SteamMinerMachine;
import com.gregtechceu.gtceu.common.machine.multiblock.part.ItemBusPartMachine;
import com.gregtechceu.gtceu.common.machine.multiblock.primitive.PrimitiveWorkableMachine;
import net.minecraft.core.*;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.item.*;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraftforge.common.capabilities.ForgeCapabilities;
import net.minecraftforge.fluids.FluidUtil;
import net.minecraftforge.items.*;
import net.minecraftforge.items.wrapper.PlayerMainInvWrapper;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.*;
import static dev.autoplayer.Workshop.*;

final class Machines {
    static Map<String,Object> run(ServerPlayer p, Command cmd) {
        var pos = new BlockPos(cmd.x(),cmd.y(),cmd.z());
        check(reachable(p,pos),"Machine must be visible and within reach");
        var side = Direction.byName(cmd.side());
        var be = p.serverLevel().getBlockEntity(pos);
        check(be!=null,"No block entity here");
        if (cmd.action().startsWith("ae_")) return Network.run(p,cmd,pos,side);
        var inv = be.getCapability(ForgeCapabilities.ITEM_HANDLER,side).resolve().orElse(null);
        // Primitive multiblocks expose no ports. Use the same slots as their screen. Up is input, other sides output.
        var machine=MetaMachine.getMachine(p.serverLevel(),pos);
        if (machine instanceof PrimitiveWorkableMachine primitive)
            inv = side==Direction.UP ? primitive.importItems.storage : primitive.exportItems.storage;
        // Use reachable screen slots for catalyst recovery as well. Sided automation cannot pull a mold back.
        if (machine instanceof SimpleSteamMachine steam && (side==Direction.UP || side==Direction.DOWN))
            inv = side==Direction.UP ? steam.importItems.storage : steam.exportItems.storage;
        var fluids = be.getCapability(ForgeCapabilities.FLUID_HANDLER,side).resolve().orElse(null);
        if (machine instanceof PrimitiveWorkableMachine primitive)
            fluids = side==Direction.UP ? primitive.importFluids : primitive.exportFluids;
        if (machine instanceof SteamSolidBoilerMachine boiler && side==Direction.UP) {
            inv=boiler.fuelHandler.storage;
            fluids=boiler.waterTank;
        }
        // Electric machines work the same way. Up is what goes in, down is what comes out.
        if (machine instanceof WorkableTieredMachine electric && (side==Direction.UP || side==Direction.DOWN)) {
            inv = side==Direction.UP ? electric.importItems.storage : electric.exportItems.storage;
            fluids = side==Direction.UP ? electric.importFluids : electric.exportFluids;
        }
        // The screen of an input bus gives things back too. Pipes cannot take them, and 60 loads that nobody wanted kept a furnace busy.
        if (machine!=null && machine.getClass()==ItemBusPartMachine.class && side==Direction.UP)
            inv=((ItemBusPartMachine)machine).getInventory().storage;
        if (machine instanceof SimpleSteamMachine steam && cmd.action().equals("inspect"))
            fluids=steam.steamTank;
        if (machine instanceof SteamMinerMachine miner && side==Direction.DOWN) {
            check(!cmd.action().equals("insert"),"Miner output is read-only");
            inv=miner.exportItems.storage;
            if (cmd.action().equals("inspect")) fluids=miner.steamTank;
        }
        if (machine instanceof SteamSolidBoilerMachine boiler && cmd.action().equals("fill")
                && boiler.waterTank.getFluidInTank(0).isEmpty() && boiler.getCurrentTemperature()>=90)
            throw new IllegalArgumentException("Refusing to refill a hot dry boiler");
        if (machine instanceof SteamSolidBoilerMachine && cmd.action().equals("drain"))
            throw new IllegalArgumentException("Do not drain the boiler water reserve");
        if (cmd.action().equals("insert") && ((side==Direction.DOWN && (machine instanceof SimpleSteamMachine || machine instanceof WorkableTieredMachine))
                || (side!=Direction.UP && machine instanceof PrimitiveWorkableMachine)))
            throw new IllegalArgumentException("Output slots are read-only");
        if (cmd.action().equals("inspect")) {
            Map<String,Object> info = new LinkedHashMap<>();
            info.put("pos",xyz(pos));
            info.put("side",cmd.side());
            info.put("block",String.valueOf(ForgeRegistries.BLOCKS.getKey(be.getBlockState().getBlock())));
            List<Object> slots = new ArrayList<>(), tanks = new ArrayList<>();
            if (inv!=null) {
                info.put("slots",inv.getSlots());
                for (int i=0;i<Math.min(128,inv.getSlots());i++) {
                    var stack = inv.getStackInSlot(i);
                    if (!stack.isEmpty()) slots.add(Map.of("slot",i,"item",Catalog.id(stack),"count",stack.getCount(),
                            "nbt",stack.hasTag() && Catalog.id(stack).equals("gtceu:programmed_circuit") ? stack.getTag().toString() : "",
                            "extractable",!inv.extractItem(i,1,true).isEmpty()));
                }
            }
            if (fluids!=null) for (int i=0;i<Math.min(64,fluids.getTanks());i++) {
                var f=fluids.getFluidInTank(i);
                tanks.add(Map.of("tank",i,"fluid",String.valueOf(ForgeRegistries.FLUIDS.getKey(f.getFluid())),
                        "amount",f.getAmount(),"capacity",fluids.getTankCapacity(i)));
            }
            info.put("items",slots);
            info.put("tanks",tanks);
            describeGT(info,be);
            if (machine instanceof SteamSolidBoilerMachine boiler) info.put("steam",boiler.steamTank.getFluidInTank(0).getAmount());
            if (be instanceof IPipeNode<?,?> pipe)
                info.put("connected",Arrays.stream(Direction.values()).filter(pipe::isConnected).map(Direction::getName).toList());
            return info;
        }
        Item type = item(cmd.block());
        if (machine instanceof SteamSolidBoilerMachine && cmd.action().equals("insert"))
            check(type==Items.COAL || type==Items.CHARCOAL,"Use coal or charcoal for the boiler");
        int moved = 0;
        if (cmd.action().equals("fill") || cmd.action().equals("drain")) {
            check(fluids!=null,"No fluid port on this side");
            // A player can click a container on the tank of the screen. That also empties an input tank, unlike automation.
            if (cmd.action().equals("drain") && side==Direction.UP && machine instanceof WorkableTieredMachine electric)
                fluids = Arrays.stream(electric.importFluids.getStorages()).filter(t -> !t.getFluid().isEmpty()).findFirst()
                        .orElseThrow(() -> new IllegalArgumentException("The input tank is empty"));
            int i = cmd.count()>0 ? cmd.count()-1 : find(p,type);
            var hand = p.getInventory().getItem(i);
            check(hand.is(type),"That slot holds something else");
            var bag = new PlayerMainInvWrapper(p.getInventory());
            var result = cmd.action().equals("fill")
                    ? FluidUtil.tryEmptyContainerAndStow(hand,fluids,bag,Integer.MAX_VALUE,p,true)
                    : FluidUtil.tryFillContainerAndStow(hand,fluids,bag,Integer.MAX_VALUE,p,true);
            check(result.isSuccess(),"Fluid transfer refused");
            p.getInventory().setItem(i,result.getResult());
            return Map.of("container",Catalog.id(result.getResult()),"operation",cmd.action());
        }
        check(inv!=null,"No item port on this side");
        if (cmd.action().equals("insert")) {
            for (int i=0;i<36 && moved<cmd.count();i++) {
                var stack=p.getInventory().getItem(i);
                if (!stack.is(type) || filled(stack)) continue;
                var part=stack.copyWithCount(Math.min(cmd.count()-moved,stack.getCount()));
                int sent=part.getCount();
                var left=ItemHandlerHelper.insertItemStacked(inv,part,false);
                int accepted=sent-left.getCount();
                stack.shrink(accepted);
                moved+=accepted;
            }
        } else {
            check(cmd.action().equals("extract"),"Unknown machine action");
            for (int i=0;i<Math.min(128,inv.getSlots()) && moved<cmd.count();i++) {
                var stack=inv.extractItem(i,cmd.count()-moved,true);
                if (!stack.is(type)) continue;
                check(p.getInventory().getFreeSlot()>=0,"Need an empty inventory slot");
                var got=inv.extractItem(i,Math.min(stack.getCount(),stack.getMaxStackSize()),false);
                moved+=got.getCount();
                p.getInventory().placeItemBackInInventory(got);
            }
        }
        check(moved>0,"Port refused transfer or item unavailable");
        return Map.of("moved",moved,"item",cmd.block(),"operation",cmd.action());
    }

    // GT exposes different methods for boilers, generators, single machines and multiblocks.
    static Object call(Object object,String method) {
        if (object==null) return null;
        try { return object.getClass().getMethod(method).invoke(object); }
        catch (ReflectiveOperationException | LinkageError ignored) { return null; }
    }
    private static void describeGT(Map<String,Object> info, BlockEntity be) {
        Object machine=call(be,"getMetaMachine");
        if (machine==null) return;
        Object logic=call(machine,"getRecipeLogic");
        for (String name : List.of("getTier","getFrontFacing","isFormed","getCurrentTemperature","getOverclockVoltage",
                "getRecipeType","getOutputFacingItems","getOutputFacingFluids","isAutoOutputItems","isAutoOutputFluids","isVentingBlocked","getVentingDirection","hasMaintenanceProblems","getCoilTier",
                "getStored","getCapacity","getInputPerSec","getOutputPerSec")) {
            Object value=call(machine,name);
            if (value!=null) info.put(name,String.valueOf(value));
        }
        if (call(machine,"getCircuitInventory") instanceof IItemHandler slot && slot.getSlots()==1)
            info.put("circuit",com.gregtechceu.gtceu.common.item.IntCircuitBehaviour.getCircuitConfiguration(slot.getStackInSlot(0)));
        for (String name : List.of("getStatus","getProgress","getDuration","isWorkingEnabled",
                "isDone","isInventoryFull","getCurrentRadius","getPipeLength","getMineY")) {
            Object value=call(logic,name);
            if (value!=null) info.put(name,String.valueOf(value));
        }
        try {
            Object energy = machine.getClass().getField("energyContainer").get(machine);
            for (String name : List.of("getEnergyStored","getEnergyCapacity","getInputVoltage","getOutputVoltage",
                    "getInputAmperage","getOutputAmperage")) {
                Object value=call(energy,name);
                if (value!=null) info.put(name,value);
            }
        } catch (ReflectiveOperationException | LinkageError ignored) {}
    }
}
