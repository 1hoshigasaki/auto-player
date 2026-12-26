/*
 * NOT RUN YET. It compiles against Forge, Forestry, Binnie's mods and GregTech of pack 2.9.3. docs/gtnh-bees.md lists what to check in the game.
 */
package dev.autoplayer.forge;

import binnie.genetics.machine.analyser.Analyser;
import dev.autoplayer.core.Bees;
import dev.autoplayer.core.GridWords;
import dev.autoplayer.core.Bees.Bee;
import dev.autoplayer.core.Bees.House;
import dev.autoplayer.core.Bees.Role;
import dev.autoplayer.core.Command;
import forestry.api.apiculture.BeeManager;
import forestry.api.apiculture.EnumBeeType;
import forestry.api.apiculture.IBee;
import forestry.api.apiculture.IBeeHousing;
import forestry.api.apiculture.IHiveFrame;
import forestry.api.core.IErrorState;
import forestry.api.genetics.IBreedingTracker;
import forestry.api.genetics.IChromosome;
import forestry.apiculture.tiles.TileApiary;
import forestry.apiculture.tiles.TileBeeHousingBase;
import gregtech.api.interfaces.metatileentity.IMetaTileEntity;
import gregtech.api.interfaces.tileentity.IGregTechTileEntity;
import gregtech.common.tileentities.machines.basic.MTEIndustrialApiary;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.IInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.nbt.NBTTagCompound;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.world.World;
import net.minecraftforge.common.ForgeHooks;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import static dev.autoplayer.forge.Names.check;

/** Bees for the real player: read, scoop, breed, take and scan. All rules are in core/Bees. */
final class Apiary {
    static final Set<String> ACTIONS = GridWords.BEES;
    private static final String KIT = "BinnieCore:fieldKit:0", PAPER = "minecraft:paper:0", ALYZER = "Forestry:beealyzer:0";
    private static final List<String> HONEY = Arrays.asList("Forestry:honeyDrop:0","Forestry:honeydew:0");
    /** How far to look for another princess of the same species, in blocks. */
    private static final int NEAR = 16;

    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        switch (c.action) {
            case "bee_bag": return bag(p);
            case "bee_scan": return scan(p,c.count-1);
            case "bee_scoop": return scoop(p,c);
            default:
        }
        check(Workshop.reachable(p,c.x,c.y,c.z),"Block must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        check(te instanceof IInventory && ((IInventory) te).isUseableByPlayer(p),"No housing or chest here that you may use");
        switch (c.action) {
            case "bee_read": return read(te);
            case "bee_put": return put(p,te,c);
            case "bee_take": return take(p,te);
            case "bee_fetch": return fetch(p,(IInventory) te,c.count-1);
            default: throw new IllegalArgumentException("Unknown bee action");
        }
    }

    // ---- Reading
    private static Role role(ItemStack s) {
        EnumBeeType type = BeeManager.beeRoot.getType(s);
        if (type==EnumBeeType.PRINCESS) return Role.PRINCESS;
        if (type==EnumBeeType.DRONE) return Role.DRONE;
        if (type==EnumBeeType.QUEEN) return Role.QUEEN;
        return s.getItem() instanceof IHiveFrame ? Role.FRAME : Role.OTHER;
    }
    /** Null for anything that is not a princess, drone or queen. */
    private static Bee bee(ItemStack s) {
        if (s==null) return null;
        Role role = role(s);
        if (role==Role.FRAME || role==Role.OTHER) return null;
        IBee one = BeeManager.beeRoot.getMember(s);
        if (one==null) return null;
        Bee bee = new Bee(role,one.isAnalyzed());
        IChromosome[] all = one.getGenome().getChromosomes();
        for (int i=0;i<all.length;i++) if (all[i]!=null && all[i].getPrimaryAllele()!=null && all[i].getSecondaryAllele()!=null)
            bee.gene(i,all[i].getPrimaryAllele().getUID(),all[i].getSecondaryAllele().getUID());
        return bee;
    }
    private static Map<String,Object> row(int slot,ItemStack s) {
        Bee bee = bee(s);
        Map<String,Object> all = bee==null ? new LinkedHashMap<String,Object>() : bee.row();
        all.put("slot",slot);
        all.put("item",Names.of(s));
        all.put("count",s.stackSize);
        if (bee==null && role(s)==Role.FRAME) all.put("role","frame");
        if (s.isItemStackDamageable()) all.put("worn",s.getItemDamage());
        return all;
    }
    private static Map<String,Object> bag(EntityPlayerMP p) {
        List<Object> rows = new ArrayList<>();
        for (int i=0;i<36;i++) if (bee(p.inventory.mainInventory[i])!=null) rows.add(row(i,p.inventory.mainInventory[i]));
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("bees",rows);
        done.put("suit",suit(p));
        return done;
    }
    private static int suit(EntityPlayerMP p) { return BeeManager.armorApiaristHelper.wearsItems(p,"autoplayer.bees",false); }

    private static MTEIndustrialApiary machine(TileEntity te) {
        IMetaTileEntity m = te instanceof IGregTechTileEntity ? ((IGregTechTileEntity) te).getMetaTileEntity() : null;
        return m instanceof MTEIndustrialApiary ? (MTEIndustrialApiary) m : null;
    }
    /** Null for a chest. An alveary is refused, it is a multiblock and the bot does not build one. */
    private static House house(TileEntity te) {
        if (machine(te)!=null) return House.INDUSTRIAL;
        if (te instanceof TileApiary) return House.APIARY;
        if (te instanceof TileBeeHousingBase) return House.BEE_HOUSE;
        check(!(te instanceof IBeeHousing),"This kind of housing is not supported");
        return null;
    }
    private static Map<String,Object> read(TileEntity te) {
        House house = house(te);
        IInventory box = (IInventory) te;
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("house",house==null ? "none" : house.name().toLowerCase(java.util.Locale.ROOT));
        List<Object> rows = new ArrayList<>();
        for (int i=0;i<box.getSizeInventory();i++) {
            ItemStack s = box.getStackInSlot(i);
            if (s!=null && s.stackSize>0 && (house!=null || bee(s)!=null)) rows.add(row(i,s));
        }
        done.put("items",rows);
        if (house==null) return done;
        IBeeHousing home = house==House.INDUSTRIAL ? machine(te) : (TileBeeHousingBase) te;
        List<String> errors = new ArrayList<>();
        for (IErrorState e : home.getErrorLogic().getErrorStates()) errors.add(e.getUniqueName());
        done.put("errors",Bees.errors(errors));
        done.put("temperature",home.getTemperature().name());
        done.put("humidity",home.getHumidity().name());
        ItemStack queen = home.getBeeInventory().getQueen();
        done.put("breeding",queen!=null && role(queen)==Role.QUEEN);
        if (house!=House.INDUSTRIAL) done.put("progress",home.getBeekeepingLogic().getBeeProgressPercent());
        else done.put("speed",machine(te).getSpeed());
        return done;
    }

    // ---- Scooping
    private static Map<String,Object> scoop(EntityPlayerMP p,Command c) {
        World w = p.worldObj;
        check(Workshop.reachable(p,c.x,c.y,c.z),"Block must be visible and within reach");
        net.minecraft.block.Block block = w.getBlock(c.x,c.y,c.z);
        int meta = w.getBlockMetadata(c.x,c.y,c.z);
        String name = Names.of(block,meta);
        check(Bees.hive(name),"No beehive here");
        int free = 0, tool = -1;
        for (int i=0;i<36;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s==null) free++;
            else if (tool<0 && s.isItemStackDamageable() && ForgeHooks.canToolHarvestBlock(block,meta,s)) tool = i;
        }
        // Bare hands or another tool would destroy the hive and give nothing.
        check(tool>=0,"Need a scoop");
        check(free>=4,"Need 4 empty inventory slots");
        Workshop.hold(p,tool);
        p.theItemInWorldManager.tryHarvestBlock(c.x,c.y,c.z);
        check(w.isAirBlock(c.x,c.y,c.z),"The hive did not break");
        for (Object o : new ArrayList<Object>(w.getEntitiesWithinAABB(EntityItem.class,AxisAlignedBB.getBoundingBox(c.x,c.y,c.z,c.x+1,c.y+1,c.z+1).expand(1,1,1)))) {
            EntityItem drop = (EntityItem) o;
            if (drop.ticksExisted>1) continue;
            drop.delayBeforeCanPickup = 0;
            drop.onCollideWithPlayer(p);
        }
        Map<String,Object> done = bag(p);
        done.put("scooped",name);
        return done;
    }

    // ---- Housing
    private static List<Bee> nearby(EntityPlayerMP p,int slot) {
        List<Bee> all = new ArrayList<>();
        for (int i=0;i<36;i++) if (i!=slot) add(all,p.inventory.mainInventory[i]);
        for (Object o : p.worldObj.loadedTileEntityList) {
            TileEntity te = (TileEntity) o;
            if (!(te instanceof IInventory) || p.getDistanceSq(te.xCoord+.5,te.yCoord+.5,te.zCoord+.5)>NEAR*NEAR) continue;
            for (int i=0;i<((IInventory) te).getSizeInventory();i++) add(all,((IInventory) te).getStackInSlot(i));
        }
        return all;
    }
    private static void add(List<Bee> all,ItemStack s) {
        Bee bee = bee(s);
        if (bee!=null && bee.role!=Role.DRONE) all.add(bee);
    }
    /** One item from a slot of the bag. The drone goes in first, so that the pair is known when the princess follows. */
    private static Map<String,Object> put(EntityPlayerMP p,TileEntity te,Command c) {
        int from = c.count-1;
        check(from>=0,"Name a slot");
        ItemStack s = p.inventory.mainInventory[from];
        check(s!=null,"This slot is empty");
        Role role = role(s);
        Bee bee = bee(s);
        House house = house(te);
        IInventory box = (IInventory) te;
        Map<String,Object> done = new LinkedHashMap<>();
        if (house==null) {
            check(bee!=null || role==Role.FRAME,"Only bees and frames");
            int most = s.stackSize;
            for (int i=0;i<box.getSizeInventory() && s.stackSize>0;i++) {
                ItemStack there = box.getStackInSlot(i);
                if (!box.isItemValidForSlot(i,s)) continue;
                if (there==null) { box.setInventorySlotContents(i,s.splitStack(s.stackSize)); continue; }
                if (!there.isItemEqual(s) || !ItemStack.areItemStackTagsEqual(there,s)) continue;
                int part = Math.min(s.stackSize,Math.min(there.getMaxStackSize(),box.getInventoryStackLimit())-there.stackSize);
                if (part>0) { there.stackSize += part; s.stackSize -= part; }
            }
            done.put("moved",most-s.stackSize);
        } else {
            int size = box.getSizeInventory();
            boolean[] taken = new boolean[size];
            for (int i=0;i<size;i++) taken[i] = box.getStackInSlot(i)!=null;
            int slot = Bees.slot(house,role,taken);
            check(slot>=0,"No free place for this in the housing");
            IBeeHousing home = house==House.INDUSTRIAL ? machine(te) : (TileBeeHousingBase) te;
            if (role==Role.PRINCESS || role==Role.QUEEN) {
                String bad = Bees.danger(bee,suit(p));
                if (bad==null && !c.side.equals("down")) bad = Bees.risk(bee,bee(home.getBeeInventory().getDrone()),nearby(p,from));
                check(bad==null,bad);
            } else if (role==Role.DRONE) {
                // Its genes come out in the daughters, and a princess may already wait.
                String bad = Bees.danger(bee,suit(p));
                Bee queen = bee(home.getBeeInventory().getQueen());
                if (bad==null && queen!=null && !c.side.equals("down")) bad = Bees.risk(queen,bee,others(p,te));
                check(bad==null,bad);
            }
            box.setInventorySlotContents(slot,s.splitStack(1));
            done.put("moved",1);
            done.put("slot",slot);
        }
        if (s.stackSize<=0) p.inventory.mainInventory[from] = null;
        box.markDirty();
        p.inventoryContainer.detectAndSendChanges();
        return done;
    }
    /** All princesses nearby but the one in this housing. */
    private static List<Bee> others(EntityPlayerMP p,TileEntity te) {
        List<Bee> all = nearby(p,-1);
        List<Bee> here = new ArrayList<>();
        for (int i=0;i<((IInventory) te).getSizeInventory();i++) add(here,((IInventory) te).getStackInSlot(i));
        for (Bee mine : here) for (int i=0;i<all.size();i++) if (all.get(i).role==mine.role && all.get(i).species().equals(mine.species()) && all.get(i).pure()==mine.pure()) { all.remove(i); break; }
        return all;
    }

    private static int move(EntityPlayerMP p,IInventory box,int slot) {
        ItemStack s = box.getStackInSlot(slot);
        if (s==null || s.stackSize<=0) return 0;
        ItemStack part = s.copy();
        p.inventory.addItemStackToInventory(part);  // Leaves in the stack what did not fit.
        int moved = s.stackSize-part.stackSize;
        if (moved>0) box.setInventorySlotContents(slot,part.stackSize>0 ? part : null);
        return moved;
    }
    private static Map<String,Object> take(EntityPlayerMP p,TileEntity te) {
        House house = house(te);
        check(house!=null,"No housing here. Use bee_fetch for a chest");
        IInventory box = (IInventory) te;
        int moved = 0, left = 0, first = 0, last = box.getSizeInventory();
        if (house==House.INDUSTRIAL) {
            first = machine(te).getOutputSlot();
            last = first+machine(te).mOutputItems.length;
        }
        for (int i=first;i<last;i++) if (house==House.INDUSTRIAL || Bees.result(house,i)) {
            moved += move(p,box,i);
            if (box.getStackInSlot(i)!=null) left += box.getStackInSlot(i).stackSize;
        }
        box.markDirty();
        Map<String,Object> done = bag(p);
        done.put("moved",moved);
        done.put("left",left);
        p.inventoryContainer.detectAndSendChanges();
        return done;
    }
    /** The whole stack of one chest slot. Bees with other genes share a name, so only the slot tells them apart. */
    private static Map<String,Object> fetch(EntityPlayerMP p,IInventory box,int slot) {
        check(!(box instanceof TileEntity) || house((TileEntity) box)==null,"Use bee_take for a housing");
        check(slot<box.getSizeInventory(),"The chest has no such slot");
        check(bee(box.getStackInSlot(slot))!=null || box.getStackInSlot(slot)!=null && role(box.getStackInSlot(slot))==Role.FRAME,"No bee or frame in this slot");
        int moved = move(p,box,slot);
        check(moved>0,"No room in the inventory");
        box.markDirty();
        Map<String,Object> done = bag(p);
        done.put("moved",moved);
        p.inventoryContainer.detectAndSendChanges();
        return done;
    }

    // ---- Scanning
    private static int have(EntityPlayerMP p,String id) {
        for (int i=0;i<36;i++) if (Names.same(p.inventory.mainInventory[i],id)) return i;
        return -1;
    }
    private static void pay(EntityPlayerMP p,int slot,int count) { p.inventory.decrStackSize(slot,count); }
    /** Does what the window of the tool does, with the same cost, for one stack. */
    private static Map<String,Object> scan(EntityPlayerMP p,int slot) {
        check(slot>=0,"Name a slot");
        ItemStack s = p.inventory.mainInventory[slot];
        Bee bee = bee(s);
        check(bee!=null,"No bee in this slot");
        Map<String,Object> done = new LinkedHashMap<>();
        if (!bee.analyzed) {
            int kit = have(p,KIT), paper = have(p,PAPER), alyzer = have(p,ALYZER), honey = -1;
            for (String h : HONEY) if (honey<0) honey = have(p,h);
            ItemStack[] in = p.inventory.mainInventory;
            int charge = kit<0 ? 0 : in[kit].getMaxDamage()-in[kit].getItemDamage(), sheets = paper<0 ? 0 : in[paper].stackSize;
            String how = Bees.scanner(kit>=0,charge,sheets,alyzer>=0,honey<0 ? 0 : in[honey].stackSize);
            check(how!=null,"Need a field kit with paper or a beealyzer with honey drops");
            if (how.equals("kit")) {
                int more = Bees.refill(charge,sheets);
                if (more>0) pay(p,paper,more);
                in[kit].setItemDamage(in[kit].getMaxDamage()-charge-more+1);
                ItemStack read = Analyser.analyse(s);
                check(read!=null,"The analysis failed");
                in[slot] = read;
            } else {
                pay(p,honey,1);
                IBee one = BeeManager.beeRoot.getMember(s);
                one.analyze();
                IBreedingTracker book = BeeManager.beeRoot.getBreedingTracker(p.worldObj,p.getGameProfile());
                book.registerSpecies(one.getGenome().getPrimary());
                book.registerSpecies(one.getGenome().getSecondary());
                NBTTagCompound tag = new NBTTagCompound();
                one.writeToNBT(tag);
                s.setTagCompound(tag);
            }
            done.put("with",how);
            p.inventoryContainer.detectAndSendChanges();
        }
        done.put("bee",row(slot,p.inventory.mainInventory[slot]));
        return done;
    }
    private Apiary() {}
}
