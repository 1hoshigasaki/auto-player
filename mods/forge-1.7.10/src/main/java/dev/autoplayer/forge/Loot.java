/*
 * Never run in the game. Every name here was type-checked against the jars of pack 2.9.3, see docs/gtnh-bridge.md.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import dev.autoplayer.core.Gain;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.item.ItemStack;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import static dev.autoplayer.forge.Names.check;

/** Opens loot bags with a normal right click and picks up what they throw at the feet. */
final class Loot {
    static Map<String,Object> open(EntityPlayerMP p,Command c) {
        check(c.block.isEmpty() || Gain.bag(c.block),"This is no loot bag");
        Map<String,Integer> before = bag(p);
        Map<String,Object> row = new LinkedHashMap<>();
        Map<String,Integer> floor = new TreeMap<>();
        int opened = 0;
        String stop = "";
        while (opened<c.count) {
            int slot = -1;
            for (int i=0;i<36 && slot<0;i++) {
                ItemStack s = p.inventory.mainInventory[i];
                if (s!=null && s.getItem()!=null && Gain.bag(Names.of(s)) && (c.block.isEmpty() || Names.same(s,c.block))) slot = i;
            }
            if (slot<0) { stop = "No loot bag"; break; }
            String id = Names.of(p.inventory.mainInventory[slot]);
            int free = 0;
            for (ItemStack s : Names.bag(p)) if (s==null) free++;
            if (free<Gain.room(id)) { stop = "Need "+Gain.room(id)+" free slots"; break; }
            int had = count(p,id);
            Set<Object> old = new HashSet<>(near(p));
            ItemStack bag = Workshop.hold(p,slot);
            p.theItemInWorldManager.tryUseItem(p,p.worldObj,bag);
            if (count(p,id)>=had) { stop = "The bag "+id+" did not open"; break; }
            opened++;
            for (Object o : near(p)) {
                EntityItem e = (EntityItem) o;
                if (old.contains(e) || e.isDead) continue;
                ItemStack s = e.getEntityItem();
                String name = Names.of(s);
                if (p.inventory.addItemStackToInventory(s)) e.setDead();
                else floor.merge(name,s.stackSize,Integer::sum);
            }
        }
        check(opened>0,stop);
        p.inventoryContainer.detectAndSendChanges();
        row.put("opened",opened);
        row.put("gained",Gain.of(before,bag(p)));
        row.put("floor",floor);
        row.put("stopped",stop);
        return row;
    }
    private static List<?> near(EntityPlayerMP p) { return p.worldObj.getEntitiesWithinAABB(EntityItem.class,p.boundingBox.expand(3,3,3)); }
    private static int count(EntityPlayerMP p,String id) { return bag(p).getOrDefault(id,0); }
    static Map<String,Integer> bag(EntityPlayerMP p) {
        Map<String,Integer> all = new TreeMap<>();
        for (ItemStack s : Names.bag(p)) if (s!=null && s.getItem()!=null) all.merge(Names.of(s),s.stackSize,Integer::sum);
        return all;
    }
}
