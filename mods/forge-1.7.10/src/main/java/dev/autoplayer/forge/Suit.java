package dev.autoplayer.forge;

import cpw.mods.fml.common.Loader;
import com.gtnewhorizon.gtnhlib.keybind.IKeyPressedListener;
import dev.autoplayer.core.Command;
import dev.autoplayer.core.Vitals;
import gregtech.api.interfaces.metatileentity.IMetaTileEntity;
import gregtech.api.interfaces.tileentity.IGregTechTileEntity;
import gregtech.api.items.armor.ArmorAction;
import gregtech.api.items.armor.ArmorActionManager;
import gregtech.api.items.armor.ArmorState;
import gregtech.api.metatileentity.MetaTileEntity;
import gregtech.api.util.GTModHandler;
import gregtech.common.items.armor.MechArmorBase;
import ic2.api.item.ElectricItem;
import ic2.api.item.IElectricItem;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.IInventory;
import net.minecraft.inventory.Slot;
import net.minecraft.item.ItemStack;
import net.minecraft.nbt.NBTTagCompound;
import net.minecraft.potion.PotionEffect;
import net.minecraft.tileentity.TileEntity;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import static dev.autoplayer.forge.Names.check;

/** What the player wears, and how it is doing. Armor goes on and off by a shift click, as in the inventory screen. */
final class Suit {
    static final boolean SPACE = Loader.isModLoaded("GalacticraftCore"), THAUM = Loader.isModLoaded("Thaumcraft"), BLOOD = Loader.isModLoaded("AWWayofTime");

    static Map<String,Object> row(Object... pairs) {
        Map<String,Object> m = new LinkedHashMap<>();
        for (int i=0;i<pairs.length;i+=2) m.put((String) pairs[i],pairs[i+1]);
        return m;
    }
    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        switch (c.action) {
            case "wear": return wear(p,c.block);
            case "doff": return doff(p,c.block);
            case "augment": return augment(p,c);
            case "charge": return charge(p,c);
            default: return vitals(p,c);
        }
    }

    // ---- On and off
    /** The screen of Galacticraft has its own slots next to the armor. Their numbers from 36 on are worn things. */
    private static Container screen(EntityPlayerMP p) { return SPACE ? Space.gear(p) : p.inventoryContainer; }
    private static boolean worn(int slot) { return SPACE ? slot>=36 : slot>=5 && slot<9; }
    static Map<String,Object> wear(EntityPlayerMP p,String id) {
        int from = Workshop.find(p,id), before = count(p,id);
        Container screen = screen(p);
        int slot = from>=9 ? SPACE ? from-9 : from : SPACE ? from+27 : from+36;
        // A shift click on something that is not worn would only push it around in the bag.
        boolean fits = false, full = false;
        for (int i=0;i<screen.inventorySlots.size();i++) if (worn(i)) {
            Slot s = (Slot) screen.inventorySlots.get(i);
            if (!s.isItemValid(p.inventory.mainInventory[from])) continue;
            fits = true;
            full |= s.getHasStack();
        }
        check(fits,"Nobody can wear "+id+". Baubles go on with use");
        screen.transferStackInSlot(p,slot);
        p.inventoryContainer.detectAndSendChanges();
        check(count(p,id)==before+1,full ? "The slot is taken. Take the old piece off with doff" : "It did not go on");
        return row("worn",id,"wears",wears(p));
    }
    private static Map<String,Object> doff(EntityPlayerMP p,String id) {
        check(p.inventory.getFirstEmptyStack()>=0,"Need inventory space");
        Container screen = screen(p);
        for (int i=0;i<screen.inventorySlots.size();i++) if (worn(i) && Names.same(((Slot) screen.inventorySlots.get(i)).getStack(),id)) {
            screen.transferStackInSlot(p,i);
            p.inventoryContainer.detectAndSendChanges();
            check(!((Slot) screen.inventorySlots.get(i)).getHasStack(),"It does not come off");
            return row("off",id,"wears",wears(p));
        }
        throw new IllegalArgumentException("Not worn: "+id);
    }
    private static List<ItemStack> pieces(EntityPlayerMP p) {
        List<ItemStack> all = new ArrayList<>();
        Container screen = screen(p);
        for (int i=0;i<screen.inventorySlots.size();i++) if (worn(i)) {
            ItemStack s = ((Slot) screen.inventorySlots.get(i)).getStack();
            if (s!=null) all.add(s);
        }
        return all;
    }
    private static int count(EntityPlayerMP p,String id) { int n = 0; for (ItemStack s : pieces(p)) if (Names.same(s,id)) n++; return n; }
    /** Names of all pieces, and the parts of Mechanical Armor as aug:jetpack. */
    static List<String> wears(EntityPlayerMP p) {
        List<String> all = new ArrayList<>();
        for (ItemStack s : pieces(p)) {
            all.add(Names.of(s));
            if (!(s.getItem() instanceof MechArmorBase) || !s.hasTagCompound()) continue;
            // Kept as augments, row, column. The map in ArmorState needs a library that is not at hand here.
            NBTTagCompound rows = s.getTagCompound().getCompoundTag("augments");
            for (Object row : rows.func_150296_c()) {
                NBTTagCompound cells = rows.getCompoundTag((String) row);
                for (Object cell : cells.func_150296_c()) all.add("aug:"+cells.getString((String) cell));
            }
        }
        return all;
    }

    // ---- Power
    static double charge(ItemStack s) { return ElectricItem.manager==null ? 0 : ElectricItem.manager.getCharge(s); }
    static double most(ItemStack s) { return s.getItem() instanceof IElectricItem ? ((IElectricItem) s.getItem()).getMaxCharge(s) : 0; }

    private static Map<String,Object> charge(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"Machine must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        IMetaTileEntity m = te instanceof IGregTechTileEntity ? ((IGregTechTileEntity) te).getMetaTileEntity() : null;
        check(m instanceof MetaTileEntity && ((MetaTileEntity) m).rechargerSlotCount()>0,"This machine does not charge items");
        MetaTileEntity machine = (MetaTileEntity) m;
        IInventory box = (IInventory) te;
        int first = machine.rechargerSlotStartIndex(), end = first+machine.rechargerSlotCount();
        for (int i=first;i<end;i++) {
            ItemStack s = box.getStackInSlot(i);
            if (!Names.same(s,c.block)) continue;
            Map<String,Object> row = row("item",c.block,"percent",Vitals.percent(charge(s),most(s)),"machine",((IGregTechTileEntity) te).getStoredEU());
            row.put("waiting",charge(s)<most(s)*.999);
            if ((Boolean) row.get("waiting")) return row;
            check(p.inventory.getFirstEmptyStack()>=0,"Need inventory space");
            box.setInventorySlotContents(i,null);
            te.markDirty();
            p.inventory.addItemStackToInventory(s);
            if (c.kind.equals("wear")) row.put("wears",wear(p,c.block).get("wears"));
            return row;
        }
        if (count(p,c.block)>0 && !Loot.bag(p).containsKey(Names.damage(c.block)<0 ? c.block+":0" : c.block)) doff(p,c.block);
        int from = Workshop.find(p,c.block);
        ItemStack s = p.inventory.mainInventory[from];
        check(most(s)>0,"This item holds no charge");
        check(GTModHandler.isElectricItem(s,(byte) machine.getOutputTier()),"This machine has the wrong voltage for "+c.block);
        for (int i=first;i<end;i++) if (box.getStackInSlot(i)==null) {
            box.setInventorySlotContents(i,p.inventory.decrStackSize(from,1));
            te.markDirty();
            return row("item",c.block,"percent",Vitals.percent(charge(s),most(s)),"machine",((IGregTechTileEntity) te).getStoredEU(),"waiting",true);
        }
        throw new IllegalArgumentException("No free slot in the machine");
    }

    // ---- The keys of Mechanical Armor
    private static Map<String,Object> augment(EntityPlayerMP p,Command c) {
        ArmorAction action = ArmorActionManager.getAction(c.note);
        List<String> known = new ArrayList<>();
        for (ArmorAction a : ArmorActionManager.getAllActions()) known.add(a.getId());
        check(action!=null,"Choose one of "+known);
        check(c.kind.equals("press") || action.isToggle(),c.note+" is a step, not a switch. Use press");
        for (ItemStack s : p.inventory.armorInventory) {
            if (s==null || !(s.getItem() instanceof MechArmorBase)) continue;
            ArmorState state = ArmorState.load(s);
            if (!state.hasBehavior(action.getBehaviorName())) continue;
            boolean on = state.isActive(action.getBehaviorName());
            if (c.kind.equals("press") || on!=c.kind.equals("on")) {
                // The same call that the packet of the key makes.
                ((IKeyPressedListener) s.getItem()).onKeyPressed(p,action.getKeybind(),true);
                ((IKeyPressedListener) s.getItem()).onKeyPressed(p,action.getKeybind(),false);
                p.inventoryContainer.detectAndSendChanges();
                on = ArmorState.load(s).isActive(action.getBehaviorName());
                check(c.kind.equals("press") || on==c.kind.equals("on"),"It did not switch. Look at the charge of the armor");
            }
            return row("augment",c.note,"on",on,"piece",Names.of(s));
        }
        throw new IllegalArgumentException("No worn armor has "+c.note);
    }

    // ---- All numbers at once
    private static Map<String,Object> vitals(EntityPlayerMP p,Command c) {
        Map<String,Object> row = row("pos",new int[]{(int) Math.floor(p.posX),(int) Math.floor(p.boundingBox.minY+.2),(int) Math.floor(p.posZ)},
                "dimension",p.dimension,"world",p.worldObj.provider.getDimensionName(),"health",p.getHealth(),"maxHealth",p.getMaxHealth(),"armor",p.getTotalArmorValue(),
                "food",p.getFoodStats().getFoodLevel(),"breath",p.getAir(),"burning",p.isBurning());
        int free = 0;
        for (int i=0;i<36;i++) if (p.inventory.mainInventory[i]==null) free++;
        row.put("free",free);
        List<String> effects = new ArrayList<>();
        for (Object o : p.getActivePotionEffects()) { PotionEffect e = (PotionEffect) o; effects.add(e.getEffectName()+" "+(e.getAmplifier()+1)+" "+e.getDuration()/20+" s"); }
        row.put("effects",effects);
        row.put("wears",wears(p));
        List<Object> power = new ArrayList<>();
        double had = 0, all = 0;
        for (ItemStack s : pieces(p)) if (most(s)>0) {
            had += charge(s);
            all += most(s);
            power.add(row("item",Names.of(s),"percent",Vitals.percent(charge(s),most(s)),"eu",(long) charge(s)));
        }
        if (all>0) { row.put("charge",Vitals.percent(had,all)); row.put("power",power); }
        // One broken mod must not hide the other numbers.
        if (SPACE) part(row,"space",() -> Space.vitals(p));
        if (BLOOD) part(row,"blood",() -> Magic.blood(p));
        if (THAUM) part(row,"thaum",() -> Magic.thaum(p));
        if (c.placed) {
            check(Workshop.reachable(p,c.x,c.y,c.z),"Block must be visible and within reach");
            row.put("block",Magic.look(p,c.x,c.y,c.z));
        }
        return row;
    }
    private interface Part { Object get(); }
    private static void part(Map<String,Object> row,String name,Part part) {
        try { row.put(name,part.get()); }
        catch (LinkageError | RuntimeException e) { AutoPlayer.LOG.error("Could not read "+name,e); row.put(name,"unknown, see the log"); }
    }
}
