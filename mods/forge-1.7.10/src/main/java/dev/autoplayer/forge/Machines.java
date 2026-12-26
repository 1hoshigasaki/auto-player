/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import gregtech.api.GregTechAPI;
import gregtech.api.enums.ItemList;
import gregtech.api.interfaces.IConfigurationCircuitSupport;
import gregtech.api.interfaces.metatileentity.IMetaTileEntity;
import gregtech.api.interfaces.tileentity.IGregTechTileEntity;
import gregtech.api.metatileentity.MetaPipeEntity;
import gregtech.api.metatileentity.implementations.MTEBasicMachine;
import gregtech.api.metatileentity.implementations.MTEMultiBlockBase;
import gregtech.api.objects.GTItemStack;
import gregtech.api.util.GTUtility;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.IInventory;
import net.minecraft.inventory.ISidedInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.world.World;
import net.minecraftforge.common.util.ForgeDirection;
import net.minecraftforge.fluids.FluidContainerRegistry;
import net.minecraftforge.fluids.FluidStack;
import net.minecraftforge.fluids.FluidTankInfo;
import net.minecraftforge.fluids.IFluidContainerItem;
import net.minecraftforge.fluids.IFluidHandler;
import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import static dev.autoplayer.forge.Names.check;
import static dev.autoplayer.forge.Workshop.reachable;

/** Chests, furnaces and GregTech machines. Up means what goes in, down means what comes out, as in the 1.20.1 bridge. */
final class Machines {
    /** GregTech machines are all one block. The tile entity knows which one, the number in the world does not. */
    static String name(World w,int x,int y,int z) {
        TileEntity te = w.getTileEntity(x,y,z);
        if (te instanceof IGregTechTileEntity) return "gregtech:gt.blockmachines:"+((IGregTechTileEntity) te).getMetaTileID();
        return Names.of(w.getBlock(x,y,z),w.getBlockMetadata(x,y,z));
    }
    private static Map<String,Object> row(Object... pairs) {
        Map<String,Object> m = new LinkedHashMap<>();
        for (int i=0;i<pairs.length;i+=2) m.put((String) pairs[i],pairs[i+1]);
        return m;
    }

    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        check(reachable(p,c.x,c.y,c.z),"Machine must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        check(te!=null,"No block entity here");
        ForgeDirection side = Workshop.side(c.side);
        IMetaTileEntity machine = te instanceof IGregTechTileEntity ? ((IGregTechTileEntity) te).getMetaTileEntity() : null;
        switch (c.action) {
            case "inspect": return inspect(p,te,machine,c,side);
            case "insert": return insert(p,te,machine,c,side);
            case "extract": return extract(p,te,machine,c,side);
            case "fill": case "drain": return pour(p,te,c,side);
            case "circuit": {
                check(machine instanceof IConfigurationCircuitSupport && ((IConfigurationCircuitSupport) machine).allowSelectCircuit(),"No circuit slot");
                // The slot in the machine's own screen takes a ghost circuit, so nothing is used up.
                ((IInventory) te).setInventorySlotContents(((IConfigurationCircuitSupport) machine).getCircuitSlot(),
                        c.count==0 ? null : ItemList.Circuit_Integrated.getWithDamage(0,c.count));
                te.markDirty();
                return row("circuit",c.count);
            }
            case "toggle": {
                check(machine!=null,"No GregTech machine here");
                IGregTechTileEntity base = (IGregTechTileEntity) te;
                if (base.isAllowedToWork()!=c.count>0) {
                    tool(p,GregTechAPI.sSoftMalletList,"soft mallet");
                    click(p,c,ForgeDirection.UP);
                    check(base.isAllowedToWork()==c.count>0,"The switch did not move");
                }
                return row("on",base.isAllowedToWork());
            }
            case "connect": {
                check(machine instanceof MetaPipeEntity,"No cable or pipe here");
                MetaPipeEntity pipe = (MetaPipeEntity) machine;
                if (!pipe.isConnectedAtSide(side)) {
                    // Cables take a wire cutter or a soldering iron, pipes a wrench.
                    boolean cable = machine.getClass().getSimpleName().contains("Cable");
                    tool(p,cable ? GregTechAPI.sWireCutterList : GregTechAPI.sWrenchList,cable ? "wire cutter" : "wrench");
                    click(p,c,side);
                    check(pipe.isConnectedAtSide(side),"The cable did not connect");
                }
                return row("connected",c.side,"pos",new int[]{c.x,c.y,c.z});
            }
            case "output_items": case "output_fluids": {
                check(machine instanceof MTEBasicMachine,"No machine with an output side");
                MTEBasicMachine basic = (MTEBasicMachine) machine;
                IGregTechTileEntity base = (IGregTechTileEntity) te;
                // One side for both, and it is the front of the block. The screen is on the main side.
                if (base.getFrontFacing()!=side) {
                    check(side!=basic.mMainFacing,"The front cannot be an output");
                    tool(p,GregTechAPI.sWrenchList,"wrench");
                    click(p,c,side);
                    check(base.getFrontFacing()==side,"The machine did not turn");
                }
                if (c.action.equals("output_items")) basic.mItemTransfer = true;  // The button in its screen.
                else basic.mFluidTransfer = true;
                te.markDirty();
                return row("side",c.side);
            }
            default: throw new IllegalArgumentException("This bridge cannot do "+c.action+" yet");
        }
    }
    static void tool(EntityPlayerMP p,Collection<GTItemStack> list,String name) {
        for (int i=0;i<36;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s!=null && GTUtility.isStackInList(s,list)) { Workshop.hold(p,i); return; }
        }
        throw new IllegalArgumentException("Need a "+name);
    }
    /** The middle of a side means that side itself in GregTech's grid of nine. */
    private static void click(EntityPlayerMP p,Command c,ForgeDirection side) { click(p,c,side,false); }
    static void click(EntityPlayerMP p,Command c,ForgeDirection side,boolean sneak) {
        Workshop.click(p,c.x,c.y,c.z,side.ordinal(),.5f+.5f*side.offsetX,.5f+.5f*side.offsetY,.5f+.5f*side.offsetZ,sneak);
    }

    /** Slots for this side. A GregTech machine opens its input at the top and its output at the bottom, whatever way it stands. */
    private static int[] slots(TileEntity te,IMetaTileEntity machine,ForgeDirection side) {
        check(te instanceof IInventory,"No item port on this side");
        if (machine instanceof MTEBasicMachine) {
            MTEBasicMachine m = (MTEBasicMachine) machine;
            boolean out = side==ForgeDirection.DOWN;
            check(out || side==ForgeDirection.UP,"Use up for the input and down for the output");
            return range(out ? m.getOutputSlot() : m.getInputSlot(),out ? m.mOutputItems.length : m.mInputSlotCount);
        }
        if (te instanceof ISidedInventory && machine==null) return ((ISidedInventory) te).getAccessibleSlotsFromSide(side.ordinal());
        return range(0,((IInventory) te).getSizeInventory());
    }
    private static int[] range(int from,int count) {
        int[] all = new int[count];
        for (int i=0;i<count;i++) all[i] = from+i;
        return all;
    }

    private static Map<String,Object> insert(EntityPlayerMP p,TileEntity te,IMetaTileEntity machine,Command c,ForgeDirection side) {
        int[] slots = slots(te,machine,side);
        check(!(side==ForgeDirection.DOWN && machine instanceof MTEBasicMachine),"Output slots are read-only");
        IInventory inv = (IInventory) te;
        int moved = 0;
        for (int i=0;i<36 && moved<c.count;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (!Names.same(s,c.block)) continue;
            for (int slot : slots) {
                if (s==null || moved>=c.count) break;
                if (!inv.isItemValidForSlot(slot,s)) continue;
                ItemStack there = inv.getStackInSlot(slot);
                if (there!=null && !(there.isItemEqual(s) && ItemStack.areItemStackTagsEqual(there,s))) continue;
                int room = Math.min(inv.getInventoryStackLimit(),s.getMaxStackSize())-(there==null ? 0 : there.stackSize);
                int n = Math.min(Math.min(room,s.stackSize),c.count-moved);
                if (n<=0) continue;
                ItemStack part = p.inventory.decrStackSize(i,n);
                if (there!=null) part.stackSize += there.stackSize;
                inv.setInventorySlotContents(slot,part);
                moved += n;
                s = p.inventory.mainInventory[i];
            }
        }
        inv.markDirty();
        check(moved>0,"Port refused transfer or item unavailable");
        return row("moved",moved,"item",c.block,"operation","insert");
    }
    private static Map<String,Object> extract(EntityPlayerMP p,TileEntity te,IMetaTileEntity machine,Command c,ForgeDirection side) {
        IInventory inv = (IInventory) te;
        int moved = 0;
        for (int slot : slots(te,machine,side)) {
            ItemStack there = inv.getStackInSlot(slot);
            if (moved>=c.count || !Names.same(there,c.block)) continue;
            // A ghost circuit has size 0 and must stay.
            int n = Math.min(there.stackSize,c.count-moved);
            if (n<=0) continue;
            check(p.inventory.getFirstEmptyStack()>=0,"Need an empty inventory slot");
            ItemStack part = inv.decrStackSize(slot,n);
            moved += part.stackSize;
            p.inventory.addItemStackToInventory(part);
        }
        inv.markDirty();
        check(moved>0,"Port refused transfer or item unavailable");
        return row("moved",moved,"item",c.block,"operation","extract");
    }

    /** Moves one held container into or out of a tank. */
    private static Map<String,Object> pour(EntityPlayerMP p,TileEntity te,Command c,ForgeDirection side) {
        check(te instanceof IFluidHandler,"No fluid port on this side");
        IFluidHandler tank = (IFluidHandler) te;
        int slot = c.count>0 ? c.count-1 : Workshop.find(p,c.block);
        ItemStack s = p.inventory.mainInventory[slot];
        check(Names.same(s,c.block),"That slot holds something else");
        check(p.inventory.getFirstEmptyStack()>=0,"Need an empty inventory slot");
        ItemStack one = s.copy(), after;
        one.stackSize = 1;
        if (one.getItem() instanceof IFluidContainerItem) {
            IFluidContainerItem cell = (IFluidContainerItem) one.getItem();
            if (c.action.equals("fill")) {
                FluidStack held = cell.getFluid(one);
                check(held!=null,"The container is empty");
                int n = tank.fill(side,held,true);
                check(n>0,"Fluid transfer refused");
                cell.drain(one,n,true);
            } else {
                FluidStack there = tank.drain(side,cell.getCapacity(one),false);
                check(there!=null && there.amount>0,"Fluid transfer refused");
                int n = cell.fill(one,there,true);
                check(n>0,"Fluid transfer refused");
                tank.drain(side,n,true);
            }
            after = one;
        } else if (c.action.equals("fill")) {
            FluidStack held = FluidContainerRegistry.getFluidForFilledItem(one);
            check(held!=null && tank.fill(side,held,false)==held.amount,"Fluid transfer refused");
            tank.fill(side,held,true);
            after = FluidContainerRegistry.drainFluidContainer(one);
        } else {
            FluidStack there = tank.drain(side,Integer.MAX_VALUE,false);
            check(there!=null,"Fluid transfer refused");
            after = FluidContainerRegistry.fillFluidContainer(there,one);
            check(after!=null,"This container does not take that");
            tank.drain(side,FluidContainerRegistry.getFluidForFilledItem(after).amount,true);
        }
        p.inventory.decrStackSize(slot,1);
        if (after!=null && !p.inventory.addItemStackToInventory(after)) p.dropPlayerItemWithRandomChoice(after,false);
        return row("container",after==null ? "" : Names.of(after),"operation",c.action);
    }

    private static Map<String,Object> inspect(EntityPlayerMP p,TileEntity te,IMetaTileEntity machine,Command c,ForgeDirection side) {
        Map<String,Object> info = row("pos",new int[]{c.x,c.y,c.z},"side",c.side,"block",name(p.worldObj,c.x,c.y,c.z));
        List<Object> items = new ArrayList<>(), tanks = new ArrayList<>();
        if (te instanceof IInventory) {
            int[] slots = machine instanceof MTEBasicMachine && side!=ForgeDirection.UP && side!=ForgeDirection.DOWN ? new int[0] : slots(te,machine,side);
            info.put("slots",slots.length);
            for (int slot : slots) {
                ItemStack s = ((IInventory) te).getStackInSlot(slot);
                if (s!=null && items.size()<128) items.add(row("slot",slot,"item",Names.of(s),"name",Names.shown(s),"count",s.stackSize,"nbt","","extractable",s.stackSize>0));
            }
        }
        if (te instanceof IFluidHandler) {
            FluidTankInfo[] all = ((IFluidHandler) te).getTankInfo(side);
            if (all!=null) for (int i=0;i<all.length;i++) if (all[i].fluid!=null)
                tanks.add(row("tank",i,"fluid",Names.of(all[i].fluid),"amount",all[i].fluid.amount,"capacity",all[i].capacity));
        }
        info.put("items",items);
        info.put("tanks",tanks);
        if (machine==null) return info;
        IGregTechTileEntity base = (IGregTechTileEntity) te;
        info.put("name",machine.getLocalName());
        // The same words as in the 1.20.1 bridge, so the Python side reads both.
        info.put("getStatus",base.isActive() ? "WORKING" : base.isAllowedToWork() ? "IDLE" : "SUSPEND");
        info.put("isWorkingEnabled",String.valueOf(base.isAllowedToWork()));
        info.put("getProgress",String.valueOf(base.getProgress()));
        info.put("getDuration",String.valueOf(base.getMaxProgress()));
        info.put("getFrontFacing",base.getFrontFacing().name().toLowerCase(java.util.Locale.ROOT));
        info.put("getEnergyStored",base.getStoredEU());
        info.put("getEnergyCapacity",base.getEUCapacity());
        info.put("getInputVoltage",base.getInputVoltage());
        info.put("getOutputVoltage",base.getOutputVoltage());
        info.put("steam",base.getStoredSteam());
        if (machine instanceof MTEBasicMachine) {
            MTEBasicMachine m = (MTEBasicMachine) machine;
            info.put("isAutoOutputItems",String.valueOf(m.mItemTransfer));
            info.put("isAutoOutputFluids",String.valueOf(m.mFluidTransfer));
            if (m.allowSelectCircuit()) {
                ItemStack circuit = ((IInventory) te).getStackInSlot(m.getCircuitSlot());
                info.put("circuit",circuit==null ? 0 : circuit.getItemDamage()&255);
            }
        }
        if (machine instanceof MTEMultiBlockBase) {
            MTEMultiBlockBase m = (MTEMultiBlockBase) machine;
            info.put("isFormed",String.valueOf(m.mMachine));
            info.put("hasMaintenanceProblems",String.valueOf(m.getRepairStatus()<m.getIdealStatus()));
            info.put("efficiency",m.mEfficiency);
            List<String> need = new ArrayList<>();
            if (!m.mWrench) need.add("wrench");
            if (!m.mScrewdriver) need.add("screwdriver");
            if (!m.mSoftMallet) need.add("soft mallet");
            if (!m.mHardHammer) need.add("hard hammer");
            if (!m.mSolderingTool) need.add("soldering iron");
            if (!m.mCrowbar) need.add("crowbar");
            info.put("repairs",need);
        }
        if (machine instanceof MetaPipeEntity) {
            List<String> open = new ArrayList<>();
            for (ForgeDirection d : ForgeDirection.VALID_DIRECTIONS) if (((MetaPipeEntity) machine).isConnectedAtSide(d)) open.add(d.name().toLowerCase(java.util.Locale.ROOT));
            info.put("connected",open);
        }
        return info;
    }
}
