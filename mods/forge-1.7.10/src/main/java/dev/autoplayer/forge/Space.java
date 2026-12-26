package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import dev.autoplayer.core.Flight;
import dev.autoplayer.core.Gain;
import dev.autoplayer.core.Vitals;
import micdoodle8.mods.galacticraft.api.prefab.entity.EntitySpaceshipBase.EnumLaunchPhase;
import micdoodle8.mods.galacticraft.api.prefab.entity.EntityTieredRocket;
import micdoodle8.mods.galacticraft.core.entities.EntityLanderBase;
import micdoodle8.mods.galacticraft.core.entities.player.GCPlayerStats;
import micdoodle8.mods.galacticraft.core.inventory.ContainerExtendedInventory;
import micdoodle8.mods.galacticraft.core.inventory.ContainerParaChest;
import micdoodle8.mods.galacticraft.core.items.ItemOxygenTank;
import micdoodle8.mods.galacticraft.core.tile.TileEntityFuelLoader;
import micdoodle8.mods.galacticraft.core.tile.TileEntityLandingPad;
import micdoodle8.mods.galacticraft.core.util.ConfigManagerCore;
import micdoodle8.mods.galacticraft.core.util.OxygenUtil;
import micdoodle8.mods.galacticraft.core.util.WorldUtil;
import net.minecraft.entity.Entity;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.IInventory;
import net.minecraft.inventory.Slot;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.util.AxisAlignedBB;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import static dev.autoplayer.forge.Names.check;
import static dev.autoplayer.forge.Suit.row;

/** Galacticraft on the server. Loaded only when the mod is there. */
final class Space {
    /** Air for the way down and the first steps. */
    private static final int AIR = 300;
    private static final double HAND = 6;

    static Container gear(EntityPlayerMP p) { return new ContainerExtendedInventory(p,GCPlayerStats.get(p).extendedInventory); }

    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        switch (c.action) {
            case "launch": return launch(p,c);
            case "board": return board(p);
            case "unload": return unload(p);
            default: return refuel(p,c);
        }
    }

    private static int tank(EntityPlayerMP p,int slot) {
        ItemStack s = GCPlayerStats.get(p).extendedInventory.getStackInSlot(slot);
        return s!=null && s.getItem() instanceof ItemOxygenTank ? s.getMaxDamage()-s.getItemDamage() : 0;
    }
    static Object vitals(EntityPlayerMP p) {
        GCPlayerStats stats = GCPlayerStats.get(p);
        boolean breathes = OxygenUtil.isAABBInBreathableAirBlock(p);
        return row("air",Vitals.seconds(tank(p,2),tank(p,3)),"units",new int[]{tank(p,2),tank(p,3)},"setup",OxygenUtil.hasValidOxygenSetup(p),"breathes",breathes,
                "heat",stats.thermalLevel,"riding",p.ridingEntity==null ? "" : p.ridingEntity.getClass().getSimpleName());
    }
    /** What a world without air still needs. Armor may bring its own air. */
    private static List<String> missing(EntityPlayerMP p) {
        GCPlayerStats stats = GCPlayerStats.get(p);
        int a = tank(p,2), b = tank(p,3);
        if (OxygenUtil.hasValidOxygenSetup(p)) return stats.extendedInventory.getStackInSlot(2)==null && stats.extendedInventory.getStackInSlot(3)==null
                ? Collections.<String>emptyList() : Vitals.missing(true,true,a,b,AIR);
        return Vitals.missing(stats.extendedInventory.getStackInSlot(0)!=null,stats.extendedInventory.getStackInSlot(1)!=null,a,b,AIR);
    }

    // ---- Start
    private static Map<String,Object> launch(EntityPlayerMP p,Command c) {
        check(p.ridingEntity==null || p.ridingEntity instanceof EntityTieredRocket,"Get out of the vehicle first");
        TileEntityLandingPad pad = null;
        for (int dx=-1;dx<=1;dx++) for (int dz=-1;dz<=1;dz++) {
            TileEntity te = p.worldObj.getTileEntity(c.x+dx,c.y,c.z+dz);
            if (te instanceof TileEntityLandingPad) pad = (TileEntityLandingPad) te;
        }
        check(pad!=null,"No full landing pad here");
        check(p.getDistanceSq(pad.xCoord+.5,pad.yCoord+.5,pad.zCoord+.5)<=HAND*HAND,"The pad is out of reach");
        EntityTieredRocket rocket = rocket(p,pad);
        if (rocket==null && !c.block.isEmpty()) {
            Workshop.equip(p,c.block);
            Workshop.look(p,pad.xCoord+.5,pad.yCoord+.2,pad.zCoord+.5);
            Workshop.click(p,pad.xCoord,pad.yCoord,pad.zCoord,1,.5f,.2f,.5f,false);
            rocket = rocket(p,pad);
            check(rocket!=null,"The pad did not take "+c.block);
        }
        check(rocket!=null,"No rocket on the pad. Give one as item");
        int fuel = rocket.fuelTank.getFluidAmount(), room = rocket.fuelTank.getCapacity();
        Map<String,Integer> ways = new TreeMap<>();
        // Names with a star are not reachable. Names with $ are stations, which the screen lists in another way.
        for (Map.Entry<String,Integer> e : WorldUtil.getArrayOfPossibleDimensions(rocket.getRocketTier(),p).entrySet())
            if (!e.getKey().endsWith("*") && e.getKey().indexOf('$')<0) ways.put(e.getKey(),e.getValue());
        List<String> missing = missing(p);
        boolean sky = sky(p,pad);
        Map<String,Object> row = row("rocket",rocket.getClass().getSimpleName(),"tier",rocket.getRocketTier(),"fuel",fuel,"most",room,"percent",Vitals.percent(fuel,room),
                "planets",ways.keySet(),"missing",missing,"sky",sky,"started",false);
        if (c.note.isEmpty()) return row;
        Integer to = null;
        for (Map.Entry<String,Integer> e : ways.entrySet()) if (Flight.means(e.getKey(),c.note)) to = e.getValue();
        check(to!=null,"This rocket does not reach "+c.note+". It reaches "+ways.keySet());
        check(Vitals.percent(fuel,room)>=95,"The rocket has only "+fuel+" of "+room+" fuel");
        check(sky,"Something is in the way above the pad");
        check(to==ConfigManagerCore.idDimensionOverworld || missing.isEmpty(),"Missing for "+c.note+": "+missing);
        check(rocket.launchPhase==EnumLaunchPhase.UNIGNITED.ordinal(),"The rocket is starting already");
        if (p.ridingEntity!=rocket) {
            check(rocket.riddenByEntity==null,"Somebody else sits in the rocket");
            p.interactWith(rocket);
            check(p.ridingEntity==rocket,"Could not get into the rocket");
        }
        row.put("started",true);
        return row;
    }
    private static EntityTieredRocket rocket(EntityPlayerMP p,TileEntityLandingPad pad) {
        if (pad.getDockedEntity() instanceof EntityTieredRocket) return (EntityTieredRocket) pad.getDockedEntity();
        AxisAlignedBB box = AxisAlignedBB.getBoundingBox(pad.xCoord-1,pad.yCoord,pad.zCoord-1,pad.xCoord+2,pad.yCoord+3,pad.zCoord+2);
        for (Object o : p.worldObj.getEntitiesWithinAABB(EntityTieredRocket.class,box)) if (!((Entity) o).isDead) return (EntityTieredRocket) o;
        return null;
    }
    private static boolean sky(EntityPlayerMP p,TileEntityLandingPad pad) {
        for (int dx=-1;dx<=1;dx++) for (int dz=-1;dz<=1;dz++) for (int y=pad.yCoord+1;y<p.worldObj.getHeight();y++)
            if (!p.worldObj.isAirBlock(pad.xCoord+dx,y,pad.zCoord+dz)) return false;
        return true;
    }
    /** Nobody needs air in a rocket. A lander takes nobody back in, its click opens the chest. */
    private static Map<String,Object> board(EntityPlayerMP p) {
        EntityTieredRocket best = null;
        double least = HAND*HAND;
        for (Object o : p.worldObj.getEntitiesWithinAABB(EntityTieredRocket.class,p.boundingBox.expand(HAND,HAND,HAND))) {
            EntityTieredRocket r = (EntityTieredRocket) o;
            if (r.isDead || r.riddenByEntity!=null || r.launchPhase!=EnumLaunchPhase.UNIGNITED.ordinal()) continue;
            double gap = p.getDistanceSqToEntity(r);
            if (gap<least) { least = gap; best = r; }
        }
        check(best!=null,"No free rocket within reach");
        p.interactWith(best);
        check(p.ridingEntity==best,"Could not get into the rocket");
        return row("aboard",best.getClass().getSimpleName(),"fuel",best.fuelTank.getFluidAmount(),"most",best.fuelTank.getCapacity());
    }

    // ---- After the landing
    private static Map<String,Object> unload(EntityPlayerMP p) {
        check(p.ridingEntity==null,"Get out first");
        EntityLanderBase best = null;
        double least = HAND*HAND;
        for (Object o : p.worldObj.getEntitiesWithinAABB(EntityLanderBase.class,p.boundingBox.expand(HAND,HAND,HAND))) {
            EntityLanderBase l = (EntityLanderBase) o;
            double gap = p.getDistanceSqToEntity(l);
            if (!l.isDead && l.riddenByEntity==null && gap<least) { least = gap; best = l; }
        }
        if (best==null) return row("lander",false,"moved",Collections.emptyMap(),"left",0);
        Map<String,Integer> before = Loot.bag(p);
        int left = 0;
        ContainerParaChest chest = new ContainerParaChest(p.inventory,best);
        try {
            for (int i=0;i<chest.inventorySlots.size();i++) {
                Slot s = (Slot) chest.inventorySlots.get(i);
                if (s.inventory!=best || !s.getHasStack()) continue;
                chest.transferStackInSlot(p,i);
                if (s.getHasStack()) left++;
            }
        } finally { chest.onContainerClosed(p); }
        return row("lander",true,"moved",Gain.of(before,Loot.bag(p)),"left",left,"fuel",best.fuelTank.getFluidAmount());
    }

    private static Map<String,Object> refuel(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"Machine must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        check(te instanceof TileEntityFuelLoader,"No fuel loader here");
        TileEntityFuelLoader loader = (TileEntityFuelLoader) te;
        if (!c.block.isEmpty()) {
            int from = Workshop.find(p,c.block);
            IInventory box = (IInventory) te;
            check(box.isItemValidForSlot(1,p.inventory.mainInventory[from]),"The loader does not take "+c.block);
            ItemStack old = box.getStackInSlot(1);
            check(old==null || p.inventory.getFirstEmptyStack()>=0,"Need inventory space");
            box.setInventorySlotContents(1,p.inventory.decrStackSize(from,1));
            if (old!=null) p.inventory.addItemStackToInventory(old);
            te.markDirty();
        }
        ItemStack in = ((IInventory) te).getStackInSlot(1);
        int has = loader.fuelTank.getFluidAmount();
        Map<String,Object> row = row("fuel",has,"most",loader.fuelTank.getCapacity(),"power",loader.hasEnoughEnergyToRun,"on",!loader.disabled,"container",in==null ? "" : Names.of(in));
        EntityTieredRocket rocket = loader.attachedFuelable instanceof TileEntityLandingPad ? rocket(p,(TileEntityLandingPad) loader.attachedFuelable) : null;
        row.put("pad",loader.attachedFuelable!=null);
        row.put("rocket",rocket==null ? -1 : rocket.fuelTank.getFluidAmount());
        row.put("rocketMost",rocket==null ? -1 : rocket.fuelTank.getCapacity());
        row.put("waiting",rocket!=null && rocket.fuelTank.getFluidAmount()<rocket.fuelTank.getCapacity() && has>0);
        return row;
    }
}
