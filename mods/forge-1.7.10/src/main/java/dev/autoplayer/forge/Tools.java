/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import dev.autoplayer.core.GridWords;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.IInventory;
import net.minecraft.inventory.Slot;
import net.minecraft.item.ItemStack;
import net.minecraft.nbt.NBTTagCompound;
import net.minecraft.tileentity.TileEntity;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import static dev.autoplayer.forge.Names.check;

/** Tools of Tinkers' Construct: what one is worth, and the tool station, tool forge and part builder. */
final class Tools {
    private static final String TAG = "InfiTool";
    /** Only its tools have this tag, so nothing here needs the mod. */
    static boolean is(ItemStack s) { return s!=null && s.hasTagCompound() && s.getTagCompound().hasKey(TAG); }
    private static NBTTagCompound tag(ItemStack s) { return s.getTagCompound().getCompoundTag(TAG); }
    static boolean broken(ItemStack s) { return is(s) && tag(s).getBoolean("Broken"); }
    static double attack(ItemStack s) { return tag(s).getInteger("Attack"); }

    /** What upgrades and repairs depend on, or null. The numbers of lapis and redstone say how much is in. */
    static Map<String,Object> facts(ItemStack s) {
        if (!is(s)) return null;
        NBTTagCompound t = tag(s);
        Map<String,Object> row = new LinkedHashMap<>();
        int most = t.getInteger("TotalDurability");
        row.put("kind",s.getItem().getClass().getSimpleName());
        row.put("left",broken(s) ? 0 : Math.max(0,most-t.getInteger("Damage")));
        row.put("most",most);
        row.put("free",t.getInteger("Modifiers"));
        row.put("level",t.getInteger("ToolLevel"));
        row.put("mines",t.getInteger("HarvestLevel"));
        row.put("speed",t.getInteger("MiningSpeed")/100.0);
        row.put("attack",t.getInteger("Attack"));
        row.put("parts",new int[]{t.getInteger("Head"),t.getInteger("Handle"),t.getInteger("Accessory"),t.getInteger("Extra")});
        for (String add : new String[]{"Lapis","Redstone","ModAttack"}) {
            int[] n = t.getIntArray(add);
            if (n.length>0) row.put(add.toLowerCase(java.util.Locale.ROOT),n[0]);
        }
        for (String add : new String[]{"Moss","Unbreaking","Necrotic","Beheading"}) if (t.getInteger(add)>0) row.put(add.toLowerCase(java.util.Locale.ROOT),t.getInteger(add));
        for (String add : new String[]{"Lava","Silk Touch"}) if (t.getBoolean(add)) row.put(add.toLowerCase(java.util.Locale.ROOT).replace(' ','_'),true);
        return row;
    }

    /**
     * Puts the thing named first and its parts into a station and takes what comes out. With a tool in the first place this repairs it, changes a part
     * or adds something, else it builds a new one. A part builder takes a pattern and its material. All of it moves by the slots of the real screen.
     */
    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"The station must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        boolean builder = te instanceof tconstruct.tools.logic.PartBuilderLogic;
        check(builder || te instanceof tconstruct.tools.logic.ToolStationLogic,"No tool station, tool forge or part builder here");
        IInventory box = (IInventory) te;
        List<String> names = GridWords.split(c.block);
        // Places of the part builder: 0 and 1 for patterns, 2 and 3 for materials, 4 to 7 for what comes out. Of the others: 0 comes out, the rest goes in.
        int[] in = builder ? new int[]{0,2} : te instanceof tconstruct.tools.logic.ToolForgeLogic ? new int[]{1,2,3,4} : new int[]{1,2,3};
        check(names.size()<=in.length,builder ? "Give the pattern and its material" : "This station takes "+in.length+" things. More need a tool forge");
        for (int i=0;i<box.getSizeInventory();i++) check(!builder && i==0 || box.getStackInSlot(i)==null || i>=8,"Something lies in the station. Take it out first");
        check(p.inventory.getItemStack()==null,"Something hangs on the mouse");
        int free = 0;
        for (int i=0;i<36;i++) if (p.inventory.mainInventory[i]==null) free++;
        check(free>=2,"Need two free slots in the bag");
        int[] from = new int[names.size()];
        List<Integer> used = new ArrayList<>();
        for (int i=0;i<from.length;i++) { from[i] = find(p,names.get(i),used); used.add(from[i]); }
        String was = String.valueOf(facts(p.inventory.mainInventory[from[0]]));
        boolean changes = is(p.inventory.mainInventory[from[0]]);
        Container screen = ((mantle.blocks.abstracts.InventoryLogic) te).getGuiContainer(p.inventory,p.worldObj,c.x,c.y,c.z);
        int out = -1;
        try {
            for (int[] order : orders(from.length,changes || builder)) {
                for (int i=0;i<from.length;i++) box.setInventorySlotContents(in[i],null);
                for (int i=0;i<from.length;i++) box.setInventorySlotContents(in[i],p.inventory.mainInventory[from[order[i]]].copy());
                out = result(box,builder);
                // A tool that comes out as it went in is no result.
                if (out>=0 && changes && String.valueOf(facts(box.getStackInSlot(out))).equals(was)) out = -1;
                if (out>=0) break;
            }
            check(out>=0,changes ? "This does nothing to the tool. It may lack a free modifier, not be repaired in full, or have it already" : "These parts give nothing here");
        } catch (RuntimeException e) {
            for (int at : in) box.setInventorySlotContents(at,null);
            if (!builder) box.setInventorySlotContents(0,null);
            throw e;
        }
        // From here on the things are in the station and no longer in the bag.
        for (int slot : from) p.inventory.mainInventory[slot] = null;
        List<Object> made = new ArrayList<>();
        for (int n=0;n<8 && out>=0;n++) {
            Slot slot = null;
            for (Object o : screen.inventorySlots) if (((Slot) o).inventory==box && ((Slot) o).getSlotIndex()==out) slot = (Slot) o;
            if (slot==null) break;
            screen.slotClick(slot.slotNumber,0,0,p);
            ItemStack got = p.inventory.getItemStack();
            if (got==null) break;
            p.inventory.setItemStack(null);
            Map<String,Object> row = new LinkedHashMap<>();
            row.put("item",Names.of(got));
            row.put("name",Names.shown(got));
            row.put("count",got.stackSize);
            Map<String,Object> facts = facts(got);
            if (facts!=null) row.put("tool",facts);
            made.add(row);
            Wiring.give(p,got);
            out = builder ? result(box,true) : -1;
        }
        for (int at : in) {
            ItemStack left = box.getStackInSlot(at);
            box.setInventorySlotContents(at,null);
            if (left!=null && left.stackSize>0) Wiring.give(p,left);
        }
        if (!builder) box.setInventorySlotContents(0,null);
        te.markDirty();
        p.inventoryContainer.detectAndSendChanges();
        check(!made.isEmpty(),"Nothing could be taken out");
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("made",made);
        return done;
    }
    private static int result(IInventory box,boolean builder) {
        if (!builder) return box.getStackInSlot(0)==null ? -1 : 0;
        for (int i=4;i<8;i++) if (box.getStackInSlot(i)!=null) return i;
        return -1;
    }
    /** By name. For a tool the damage does not count, since it changes with every block. Two different things of one name are a question, not a guess. */
    private static int find(EntityPlayerMP p,String id,List<Integer> used) {
        int at = -1;
        for (int i=0;i<36;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s==null || used.contains(i) || !(is(s) ? Names.plain(Names.of(s)).equals(Names.damage(id)<0 ? id : Names.plain(id)) : Names.same(s,id))) continue;
            check(at<0 || ItemStack.areItemStackTagsEqual(s,p.inventory.mainInventory[at]),"Two different "+id+" in the bag. Put one away");
            if (at<0 || s.stackSize>p.inventory.mainInventory[at].stackSize) at = i;
        }
        check(at>=0,"Missing "+id);
        return at;
    }
    /** For a new tool the order of the parts does not have to be known. */
    private static List<int[]> orders(int n,boolean fixed) {
        List<int[]> all = new ArrayList<>();
        int[] now = new int[n];
        for (int i=0;i<n;i++) now[i] = i;
        if (fixed) all.add(now); else mix(now,0,all);
        return all;
    }
    private static void mix(int[] now,int at,List<int[]> all) {
        if (at==now.length) { all.add(now.clone()); return; }
        for (int i=at;i<now.length;i++) {
            int t = now[at]; now[at] = now[i]; now[i] = t;
            mix(now,at+1,all);
            t = now[at]; now[at] = now[i]; now[i] = t;
        }
    }
}
