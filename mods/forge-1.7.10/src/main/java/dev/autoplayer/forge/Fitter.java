/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import dev.autoplayer.core.Junk;
import dev.autoplayer.core.Loadout;
import dev.autoplayer.core.Upkeep;
import gregtech.api.GregTechAPI;
import gregtech.api.covers.CoverRegistry;
import gregtech.api.interfaces.metatileentity.IMetaTileEntity;
import gregtech.api.interfaces.tileentity.IGregTechTileEntity;
import gregtech.api.metatileentity.implementations.MTEBasicMachine;
import gregtech.api.metatileentity.implementations.MTEHatchMaintenance;
import gregtech.api.metatileentity.implementations.MTEMultiBlockBase;
import gregtech.api.objects.GTItemStack;
import gregtech.api.util.GTUtility;
import net.minecraft.block.Block;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.init.Blocks;
import net.minecraft.inventory.IInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.world.World;
import net.minecraftforge.common.ForgeHooks;
import net.minecraftforge.common.util.ForgeDirection;
import net.minecraftforge.fluids.FluidTankInfo;
import net.minecraftforge.fluids.IFluidHandler;
import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import static dev.autoplayer.forge.Names.check;

/** Looks after machines: which way they stand, covers, maintenance, taking them down. Also the order of the bag. */
final class Fitter {
    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        if (c.action.equals("loadout")) return loadout(p);
        if (c.action.equals("trash")) return trash(p,c);
        if (c.action.equals("unbuild")) return unbuild(p,c);
        check(Workshop.reachable(p,c.x,c.y,c.z),"Machine must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        IMetaTileEntity machine = te instanceof IGregTechTileEntity ? ((IGregTechTileEntity) te).getMetaTileEntity() : null;
        check(machine!=null,"No GregTech machine here");
        IGregTechTileEntity base = (IGregTechTileEntity) te;
        ForgeDirection side = Workshop.side(c.side);
        Map<String,Object> done = new LinkedHashMap<>();
        switch (c.action) {
            case "face": {
                // The front of a basic machine is its output side. Its face is the side with the screen, set by a sneaking click.
                boolean basic = machine instanceof MTEBasicMachine;
                if (facing(base,machine)!=side) {
                    Machines.tool(p,GregTechAPI.sWrenchList,"wrench");
                    Machines.click(p,c,side,basic);
                    check(facing(base,machine)==side,"The block did not turn");
                }
                done.put("front",c.side);
                break;
            }
            case "cover": {
                ItemStack there = base.getCoverItemAtSide(side);
                if (!base.hasCoverAtSide(side)) {
                    int slot = Workshop.find(p,c.block);
                    check(CoverRegistry.isCover(p.inventory.mainInventory[slot]),"Not a cover");
                    Workshop.hold(p,slot);
                    Machines.click(p,c,side,true);
                    there = base.getCoverItemAtSide(side);
                    check(base.hasCoverAtSide(side),"The cover does not fit there");
                }
                check(Names.same(there,c.block),"Another cover sits there");
                done.put("side",c.side);
                done.put("mode","");  // A screwdriver changes it. Not done here.
                break;
            }
            case "uncover": {
                if (base.hasCoverAtSide(side)) {
                    check(p.inventory.getFirstEmptyStack()>=0,"Need an empty inventory slot");
                    Machines.tool(p,GregTechAPI.sCrowbarList,"crowbar");
                    Machines.click(p,c,side,true);
                    check(!base.hasCoverAtSide(side),"The cover does not come off");
                    gather(p,c.x,c.y,c.z,1.5);
                }
                done.put("side",c.side);
                break;
            }
            default: return maintain(p,c,base,machine);
        }
        done.put("pos",new int[]{c.x,c.y,c.z});
        return done;
    }
    private static ForgeDirection facing(IGregTechTileEntity base,IMetaTileEntity machine) {
        return machine instanceof MTEBasicMachine ? ((MTEBasicMachine) machine).mMainFacing : base.getFrontFacing();
    }

    // ---- Maintenance
    private static final List<Collection<GTItemStack>> LISTS = java.util.Arrays.asList(GregTechAPI.sWrenchList,GregTechAPI.sScrewdriverList,
            GregTechAPI.sSoftMalletList,GregTechAPI.sHardHammerList,GregTechAPI.sSolderingToolList,GregTechAPI.sCrowbarList);
    private static int slot(EntityPlayerMP p,Collection<GTItemStack> list) {
        for (int i=0;i<36;i++) if (p.inventory.mainInventory[i]!=null && GTUtility.isStackInList(p.inventory.mainInventory[i],list)) return i;
        return -1;
    }
    /** Only the controller knows what is broken. The hatch only keeps a repair until the controller asks for it. */
    private static MTEMultiBlockBase controller(World w,Command c,IMetaTileEntity hatch) {
        for (Object o : w.loadedTileEntityList) {
            if (!(o instanceof IGregTechTileEntity)) continue;
            TileEntity te = (TileEntity) o;
            if (Math.abs(te.xCoord-c.x)>32 || Math.abs(te.yCoord-c.y)>32 || Math.abs(te.zCoord-c.z)>32) continue;
            IMetaTileEntity m = ((IGregTechTileEntity) o).getMetaTileEntity();
            if (m instanceof MTEMultiBlockBase && ((MTEMultiBlockBase) m).mMaintenanceHatches.contains(hatch)) return (MTEMultiBlockBase) m;
        }
        return null;
    }
    private static Map<String,Object> maintain(EntityPlayerMP p,Command c,IGregTechTileEntity base,IMetaTileEntity machine) {
        check(machine instanceof MTEHatchMaintenance,"No maintenance hatch here");
        MTEHatchMaintenance hatch = (MTEHatchMaintenance) machine;
        MTEMultiBlockBase main = controller(p.worldObj,c,machine);
        check(main!=null,"This hatch belongs to no finished multiblock");
        boolean[] good = {main.mWrench || hatch.mWrench,main.mScrewdriver || hatch.mScrewdriver,main.mSoftMallet || hatch.mSoftMallet,
                main.mHardHammer || hatch.mHardHammer,main.mSolderingTool || hatch.mSolderingTool,main.mCrowbar || hatch.mCrowbar};
        List<String> broken = new ArrayList<>(), held = new ArrayList<>();
        int tape = -1;
        for (int i=0;i<6;i++) {
            if (!good[i]) broken.add(Upkeep.TOOLS.get(i));
            if (slot(p,LISTS.get(i))>=0) held.add(Upkeep.TOOLS.get(i));
        }
        for (int i=0;i<36 && tape<0;i++) if (p.inventory.mainInventory[i]!=null && Names.ore(p.inventory.mainInventory[i]).contains("craftingDuctTape")) tape = i;
        Upkeep plan = new Upkeep(broken,held,tape>=0);
        if (plan.tape) {
            int before = p.inventory.mainInventory[tape].stackSize;
            ItemStack roll = Workshop.hold(p,tape);
            Machines.click(p,c,base.getFrontFacing(),false);
            if (p.openContainer!=p.inventoryContainer) p.closeScreen();
            check(roll.stackSize<before,"The tape was not taken");
        }
        // The same call as a click in the hatch's screen. It wears the tool and uses up solder.
        for (String tool : plan.use) hatch.onToolClick(Workshop.hold(p,slot(p,LISTS.get(Upkeep.TOOLS.indexOf(tool)))),p);
        p.inventoryContainer.detectAndSendChanges();
        boolean[] now = {hatch.mWrench,hatch.mScrewdriver,hatch.mSoftMallet,hatch.mHardHammer,hatch.mSolderingTool,hatch.mCrowbar};
        List<String> missing = new ArrayList<>();
        for (int i=0;i<6;i++) if (!good[i] && !now[i]) missing.add(Upkeep.TOOLS.get(i));
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("left",missing.size());
        done.put("missing",missing);
        return done;
    }

    // ---- Bag
    private static Map<String,Object> loadout(EntityPlayerMP p) {
        ItemStack[] bag = p.inventory.mainInventory;
        Loadout.Tool[] tools = new Loadout.Tool[bag.length];
        for (int i=0;i<bag.length;i++) if (bag[i]!=null)
            tools[i] = new Loadout.Tool(Names.of(bag[i]),speed(bag[i],Blocks.stone),speed(bag[i],Blocks.dirt),speed(bag[i],Blocks.log),Names.broad(bag[i]),Names.same(bag[i],"minecraft:ladder"));
        Loadout plan = new Loadout(tools);
        for (int[] s : plan.swaps) { ItemStack t = bag[s[0]]; bag[s[0]] = bag[s[1]]; bag[s[1]] = t; }
        p.inventoryContainer.detectAndSendChanges();
        return plan.held;
    }
    /** 0 unless it is a tool for this. A sword is a little faster on wood, and no axe. */
    private static double speed(ItemStack s,Block on) {
        double v = s.getItem().getDigSpeed(s,on,0);
        return v>1.5 ? v : 0;
    }

    private static final Set<String> ALLOWED = Junk.list(System.getProperty("autoplayer.trash",""));
    /** Into a trash can within reach. Without one it is thrown on the ground like any item. */
    private static Map<String,Object> trash(EntityPlayerMP p,Command c) {
        int left = c.count;
        boolean listed = false;
        IInventory can = can(p);
        for (int i=0;i<36 && left>0;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            // A name or an enchantment makes it something special.
            if (!Names.same(s,c.block) || s.hasTagCompound()) continue;
            check(Junk.disposable(Names.of(s),Names.ore(s),ALLOWED),"Not on the trash list");
            listed = true;
            ItemStack part = p.inventory.decrStackSize(i,Math.min(left,s.stackSize));
            left -= part.stackSize;
            if (can!=null) for (int k=0;k<can.getSizeInventory() && part!=null;k++)
                if (can.getStackInSlot(k)==null && can.isItemValidForSlot(k,part)) { can.setInventorySlotContents(k,part); part = null; }
            if (part==null) continue;
            EntityItem thrown = p.dropPlayerItemWithRandomChoice(part,false);
            if (thrown!=null) thrown.delayBeforeCanPickup = 6000;
        }
        check(listed,"Nothing to throw away");
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("discarded",c.count-left);
        done.put("item",c.block);
        return done;
    }
    private static IInventory can(EntityPlayerMP p) {
        int fx = (int) Math.floor(p.posX), fy = (int) Math.floor(p.posY), fz = (int) Math.floor(p.posZ);
        for (int dx=-4;dx<=4;dx++) for (int dy=-2;dy<=4;dy++) for (int dz=-4;dz<=4;dz++) {
            int x = fx+dx, y = fy+dy, z = fz+dz;
            if (p.worldObj.blockExists(x,y,z) && Names.of(p.worldObj.getBlock(x,y,z),0).equals("ExtraUtilities:trashcan:0")
                    && p.worldObj.getTileEntity(x,y,z) instanceof IInventory && Workshop.reachable(p,x,y,z)) return (IInventory) p.worldObj.getTileEntity(x,y,z);
        }
        return null;
    }

    // ---- Taking down
    private static Map<String,Object> unbuild(EntityPlayerMP p,Command c) {
        World w = p.worldObj;
        int x = c.x, y = c.y, z = c.z;
        String id = Junk.full(c.block);
        check(Junk.movable(id),"Not a part that may be taken down");
        Map<String,Object> done = new LinkedHashMap<>();
        if (w.blockExists(x,y,z) && w.isAirBlock(x,y,z)) {
            done.put("removed",false);
            done.put("empty",true);
            return done;
        }
        check(Workshop.reachable(p,x,y,z),"Block must be visible and within reach");
        TileEntity te = w.getTileEntity(x,y,z);
        Block block = w.getBlock(x,y,z);
        int meta = w.getBlockMetadata(x,y,z);
        // Chests and ladders keep in the damage number which way they stand.
        boolean plain = id.startsWith("minecraft:") && Names.of(block,0).equals(id);
        check(plain || Machines.name(w,x,y,z).equals(id),"Another block stands here");
        if (Junk.machine(id)) {
            check(te instanceof IGregTechTileEntity && p.getUniqueID().equals(((IGregTechTileEntity) te).getOwnerUuid()),"This machine is not yours");
            check(!((IGregTechTileEntity) te).isActive(),"This machine is running");
        }
        if (te instanceof IInventory) for (int i=0;i<((IInventory) te).getSizeInventory();i++) {
            ItemStack s = ((IInventory) te).getStackInSlot(i);
            check(s==null || s.stackSize<=0,"Take out what is in it first");  // A ghost circuit has size 0.
        }
        if (te instanceof IFluidHandler) for (ForgeDirection d : ForgeDirection.values()) {
            FluidTankInfo[] tanks = ((IFluidHandler) te).getTankInfo(d);
            if (tanks!=null) for (FluidTankInfo t : tanks) check(t==null || t.fluid==null || t.fluid.amount<=0,"Drain it first");
        }
        check(p.inventory.getFirstEmptyStack()>=0,"Need an empty inventory slot");
        int slot = -1;
        for (int i=0;i<36 && slot<0;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s!=null && s.isItemStackDamageable() && !Names.broad(s) && ForgeHooks.canToolHarvestBlock(block,meta,s)) slot = i;
        }
        if (slot<0 && Junk.machine(id)) slot = slot(p,GregTechAPI.sWrenchList);
        check(slot>=0 || block.getMaterial().isToolNotRequired(),"Missing a tool that fits this block");
        if (slot>=0) Workshop.hold(p,slot);
        // No sneaking: then covers and colour stay on the machine.
        p.theItemInWorldManager.tryHarvestBlock(x,y,z);
        gather(p,x,y,z,1);
        done.put("removed",w.isAirBlock(x,y,z));
        done.put("empty",false);
        return done;
    }
    private static void gather(EntityPlayerMP p,int x,int y,int z,double wide) {
        for (Object o : new ArrayList<Object>(p.worldObj.getEntitiesWithinAABB(EntityItem.class,AxisAlignedBB.getBoundingBox(x,y,z,x+1,y+1,z+1).expand(wide,wide,wide)))) {
            EntityItem drop = (EntityItem) o;
            if (drop.ticksExisted>1) continue;  // Only what just came out.
            drop.delayBeforeCanPickup = 0;
            drop.onCollideWithPlayer(p);
        }
    }
}
