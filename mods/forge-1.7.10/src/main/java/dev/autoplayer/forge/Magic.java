package dev.autoplayer.forge;

import WayofTime.alchemicalWizardry.api.soulNetwork.SoulNetworkHandler;
import WayofTime.alchemicalWizardry.common.tileEntity.TEAltar;
import dev.autoplayer.core.Command;
import dev.autoplayer.core.Toss;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.IInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import thaumcraft.api.aspects.Aspect;
import thaumcraft.api.aspects.AspectList;
import thaumcraft.api.aspects.IAspectContainer;
import thaumcraft.common.Thaumcraft;
import thaumcraft.common.items.wands.ItemWandCasting;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import static dev.autoplayer.forge.Names.check;
import static dev.autoplayer.forge.Suit.row;

/** Thaumcraft and Blood Magic. Each method touches only one of them, so either may be missing. */
final class Magic {
    static Map<String,Object> run(EntityPlayerMP p,Command c) { return c.action.equals("toss") ? toss(p,c) : pedestal(p,c); }

    /** One item on a pedestal or a blood altar, or off it with an empty hand. */
    private static Map<String,Object> pedestal(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"Block must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        check(te instanceof IInventory && ((IInventory) te).getSizeInventory()==1,"No pedestal or altar here");
        IInventory box = (IInventory) te;
        ItemStack there = box.getStackInSlot(0);
        if (c.block.isEmpty()) {
            check(there!=null,"Nothing on it");
            int free = -1;
            for (int i=0;i<36 && free<0;i++) if (p.inventory.mainInventory[i]==null) free = i;
            check(free>=0,"Need inventory space");
            String id = Names.of(there);
            Workshop.hold(p,free);
            Workshop.click(p,c.x,c.y,c.z,1,.5f,1,.5f,false);
            check(box.getStackInSlot(0)==null,"It did not come off");
            return row("off",id);  // Thaumcraft drops it at the feet, and it comes into the bag a moment later.
        }
        check(there==null,"There is something on it already: "+(there==null ? "" : Names.of(there)));
        Workshop.equip(p,c.block);
        Workshop.click(p,c.x,c.y,c.z,1,.5f,1,.5f,false);
        check(Names.same(box.getStackInSlot(0),c.block),"It did not go on");
        return row("on",c.block);
    }

    /** Throws items onto a block, for rituals and crucibles. */
    private static Map<String,Object> toss(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"Block must be visible and within reach");
        double dx = c.x+.5-p.posX, dz = c.z+.5-p.posZ;
        Double pitch = Toss.pitch(Math.hypot(dx,dz),p.posY-.3+p.getEyeHeight()-(c.y+1));
        check(pitch!=null,"Stand 1 to 3 blocks away and not below it");
        int left = c.count;
        for (;left>0;left--) {
            int slot = -1;
            for (int i=0;i<36 && slot<0;i++) if (Names.same(p.inventory.mainInventory[i],c.block)) slot = i;
            if (slot<0) break;
            p.rotationYaw = (float) Math.toDegrees(Math.atan2(-dx,dz));
            p.rotationPitch = pitch.floatValue();
            EntityItem thrown = p.dropPlayerItemWithRandomChoice(p.inventory.decrStackSize(slot,1),false);
            if (thrown!=null) thrown.delayBeforeCanPickup = 40;
        }
        check(left<c.count,"Missing "+c.block);
        return row("thrown",c.count-left,"item",c.block);
    }

    // ---- Numbers
    static Object blood(EntityPlayerMP p) {
        String name = SoulNetworkHandler.getUsername(p);
        return row("lp",SoulNetworkHandler.getCurrentEssence(name),"most",SoulNetworkHandler.getMaximumForOrbTier(SoulNetworkHandler.getCurrentMaxOrb(name)));
    }
    static Object thaum(EntityPlayerMP p) {
        String name = p.getCommandSenderName();
        Map<String,Object> row = row("warp",Thaumcraft.proxy.getPlayerKnowledge().getWarpPerm(name),"sticky",Thaumcraft.proxy.getPlayerKnowledge().getWarpSticky(name),
                "temporary",Thaumcraft.proxy.getPlayerKnowledge().getWarpTemp(name));
        List<Object> wands = new ArrayList<>();
        for (int i=0;i<36;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s==null || !(s.getItem() instanceof ItemWandCasting)) continue;
            ItemWandCasting wand = (ItemWandCasting) s.getItem();
            // The wand counts in hundredths.
            Map<String,Integer> vis = new TreeMap<>();
            for (Aspect a : Aspect.getPrimalAspects()) vis.put(a.getTag(),wand.getVis(s,a)/100);
            wands.add(row("slot",i,"most",wand.getMaxVis(s)/100,"vis",vis));
        }
        row.put("wands",wands);
        return row;
    }
    /** Essentia or vis in a jar, a node and the like, or the blood in an altar. */
    static Object look(EntityPlayerMP p,int x,int y,int z) {
        TileEntity te = p.worldObj.getTileEntity(x,y,z);
        Map<String,Object> row = row("block",Machines.name(p.worldObj,x,y,z));
        if (Suit.THAUM) aspects(te,row);
        if (Suit.BLOOD) altar(te,row);
        return row;
    }
    private static void aspects(TileEntity te,Map<String,Object> row) {
        if (!(te instanceof IAspectContainer)) return;
        AspectList list = ((IAspectContainer) te).getAspects();
        Map<String,Integer> all = new TreeMap<>();
        if (list!=null) for (Aspect a : list.getAspects()) if (a!=null) all.put(a.getTag(),list.getAmount(a));
        row.put("aspects",all);
    }
    private static void altar(TileEntity te,Map<String,Object> row) {
        if (!(te instanceof TEAltar)) return;
        TEAltar altar = (TEAltar) te;
        row.put("blood",altar.getCurrentBlood());
        row.put("most",altar.getCapacity());
        row.put("tier",altar.getTier());
        row.put("progress",altar.getProgress());
    }
}
