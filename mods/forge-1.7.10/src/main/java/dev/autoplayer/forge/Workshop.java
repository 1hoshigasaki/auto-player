/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import dev.autoplayer.core.GridWords;
import net.minecraft.block.Block;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.init.Blocks;
import net.minecraft.init.Items;
import net.minecraft.inventory.ContainerWorkbench;
import net.minecraft.inventory.Slot;
import net.minecraft.item.ItemBlock;
import net.minecraft.item.ItemStack;
import net.minecraft.item.crafting.CraftingManager;
import net.minecraft.item.crafting.IRecipe;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.util.MovingObjectPosition;
import net.minecraft.util.Vec3;
import net.minecraft.world.World;
import net.minecraftforge.common.util.ForgeDirection;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import static dev.autoplayer.forge.Names.check;

/** Works for the real player with real items, tools and distances. Nothing is made from nothing. */
final class Workshop {
    static final Set<String> ACTIONS = new HashSet<>(Arrays.asList("craft","equip","build","place","bucket","discard","inspect","insert","extract","fill","drain",
            "circuit","toggle","connect","output_items","output_fluids","trash","loadout","lava","cast","ignite","pour","unbuild","maintain","cover","uncover","face","loot","cook","menu","tinker"));
    static { ACTIONS.addAll(GridWords.STOCK); ACTIONS.addAll(GridWords.BUILD); ACTIONS.addAll(GridWords.BEES);
        ACTIONS.addAll(GridWords.SUIT); ACTIONS.addAll(GridWords.SPACE); ACTIONS.addAll(GridWords.MAGIC); }
    /** Only plain rock may be thrown away, whatever the script asks for. */
    private static final Set<String> RUBBLE = new HashSet<>(Arrays.asList("minecraft:cobblestone:0","minecraft:dirt:0","minecraft:gravel:0","minecraft:sand:0","minecraft:netherrack:0"));

    /** Null when it needs more ticks. The host then asks again. */
    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        if (GridWords.BEES.contains(c.action)) return Apiary.run(p,c);
        if (GridWords.SUIT.contains(c.action)) return Suit.run(p,c);
        if (GridWords.SPACE.contains(c.action)) { check(Suit.SPACE,"Galacticraft is not in this pack"); return Space.run(p,c); }
        if (GridWords.MAGIC.contains(c.action)) return Magic.run(p,c);
        if (GridWords.STOCK.contains(c.action)) return Network.run(p,c);
        if (GridWords.BUILD.contains(c.action)) return Wiring.run(p,c);
        switch (c.action) {
            case "craft": return craft(p,c.block,Math.max(1,c.count));
            case "equip": equip(p,c.block); return Collections.<String,Object>singletonMap("equipped",c.block);
            case "build": case "place": return place(p,c);
            case "bucket": return bucket(p);
            case "discard": return discard(p,c);
            case "loot": return Loot.open(p,c);
            case "cook": case "menu": return Cook.run(p,c);
            case "tinker": return Tools.run(p,c);
            case "lava": case "cast": case "ignite": case "pour": return Pails.run(p,c);
            case "trash": case "loadout": case "unbuild": case "maintain": case "cover": case "uncover": case "face": return Fitter.run(p,c);
            default: return Machines.run(p,c);
        }
    }

    private static Vec3 eye(EntityPlayerMP p) { return Vec3.createVectorHelper(p.posX,p.posY+p.getEyeHeight(),p.posZ); }
    /** In reach, and at least one side can be seen. */
    static boolean reachable(EntityPlayerMP p,int x,int y,int z) {
        double[][] spots = {{.5,.5,.5},{.01,.5,.5},{.99,.5,.5},{.5,.01,.5},{.5,.99,.5},{.5,.5,.01},{.5,.5,.99}};
        double reach = p.theItemInWorldManager.getBlockReachDistance();
        if (!p.worldObj.blockExists(x,y,z)) return false;
        for (double[] s : spots) {
            Vec3 to = Vec3.createVectorHelper(x+s[0],y+s[1],z+s[2]);
            if (eye(p).distanceTo(to)>reach) continue;
            MovingObjectPosition hit = p.worldObj.rayTraceBlocks(eye(p),to);
            if (hit==null || hit.blockX==x && hit.blockY==y && hit.blockZ==z) return true;
        }
        return false;
    }
    static int find(EntityPlayerMP p,String id) {
        for (int i=0;i<36;i++) if (Names.same(p.inventory.mainInventory[i],id)) return i;
        throw new IllegalArgumentException("Missing "+id);
    }
    static ItemStack equip(EntityPlayerMP p,String id) { return hold(p,find(p,id)); }
    /** Swaps the slot into the hand, like the number keys do. */
    static ItemStack hold(EntityPlayerMP p,int slot) {
        ItemStack[] bag = p.inventory.mainInventory;
        int hand = p.inventory.currentItem;
        ItemStack old = bag[hand];
        bag[hand] = bag[slot];
        if (slot!=hand) bag[slot] = old;
        p.inventoryContainer.detectAndSendChanges();
        return bag[hand];
    }
    /** A normal right click with what is in the hand. */
    static boolean click(EntityPlayerMP p,int x,int y,int z,int side,float hx,float hy,float hz,boolean sneak) {
        boolean before = p.isSneaking();
        p.setSneaking(sneak);
        try { return p.theItemInWorldManager.activateBlockOrUseItem(p,p.worldObj,p.inventory.getCurrentItem(),x,y,z,side,hx,hy,hz); }
        finally {
            ItemStack left = p.inventory.getCurrentItem();
            if (left!=null && left.stackSize<=0) p.inventory.mainInventory[p.inventory.currentItem] = null;
            p.setSneaking(before);
        }
    }

    private static boolean clear(EntityPlayerMP p,int x,int y,int z) {
        World w = p.worldObj;
        Block b = w.getBlock(x,y,z);
        return y>0 && y<w.getHeight() && w.blockExists(x,y,z) && !b.getMaterial().isLiquid() && (b.isAir(w,x,y,z) || b.isReplaceable(w,x,y,z))
                && !p.boundingBox.intersectsWith(AxisAlignedBB.getBoundingBox(x,y,z,x+1,y+1,z+1));
    }
    private static Map<String,Object> place(EntityPlayerMP p,Command c) {
        World w = p.worldObj;
        int x = c.x, y = c.y, z = c.z;
        check(p.inventory.mainInventory[find(p,c.block)].getItem() instanceof ItemBlock,"Only block items can be placed");
        if (c.action.equals("build")) {
            int[] best = null;
            int fx = (int) Math.floor(p.posX), fy = (int) Math.floor(p.posY+.2), fz = (int) Math.floor(p.posZ), least = 99;
            for (int dx=-3;dx<=3;dx++) for (int dz=-3;dz<=3;dz++) for (int dy=-1;dy<=1;dy++) {
                int gap = Math.abs(dx)+Math.abs(dy)+Math.abs(dz);
                if (gap<least && clear(p,fx+dx,fy+dy,fz+dz) && w.getTileEntity(fx+dx,fy+dy-1,fz+dz)==null
                        && w.isSideSolid(fx+dx,fy+dy-1,fz+dz,ForgeDirection.UP) && reachable(p,fx+dx,fy+dy-1,fz+dz)) { least = gap; best = new int[]{fx+dx,fy+dy,fz+dz}; }
            }
            check(best!=null,"No clear supported site within reach");
            x = best[0]; y = best[1]; z = best[2];
        }
        // The side says where the new block sits on its neighbour. Up means on top of the block below.
        ForgeDirection side = side(c.side);
        int nx = x-side.offsetX, ny = y-side.offsetY, nz = z-side.offsetZ;
        check(clear(p,x,y,z),"Placement requires clear air");
        check(!w.isAirBlock(nx,ny,nz) && reachable(p,nx,ny,nz),"Need a reachable block to place against");
        equip(p,c.block);
        look(p,x+.5,y+.5,z+.5);  // Machines take their front from where the player looks.
        click(p,nx,ny,nz,side.ordinal(),.5f+.5f*side.offsetX,.5f+.5f*side.offsetY,.5f+.5f*side.offsetZ,true);
        check(!w.isAirBlock(x,y,z),"Placement refused");
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("placed",Machines.name(w,x,y,z));
        done.put("pos",new int[]{x,y,z});
        return done;
    }
    static ForgeDirection side(String name) { return ForgeDirection.valueOf(name.toUpperCase(java.util.Locale.ROOT)); }
    static void look(EntityPlayerMP p,double x,double y,double z) {
        double dx = x-p.posX, dy = y-p.posY-p.getEyeHeight(), dz = z-p.posZ;
        p.rotationYaw = (float) Math.toDegrees(Math.atan2(-dx,dz));
        p.rotationPitch = (float) -Math.toDegrees(Math.atan2(dy,Math.hypot(dx,dz)));
    }

    /** One held bucket from visible still water. For a bucket of water in a recipe, not for boilers. */
    private static Map<String,Object> bucket(EntityPlayerMP p) {
        int fx = (int) Math.floor(p.posX), fy = (int) Math.floor(p.posY), fz = (int) Math.floor(p.posZ);
        find(p,"minecraft:bucket:0");
        for (int dx=-4;dx<=4;dx++) for (int dy=-3;dy<=3;dy++) for (int dz=-4;dz<=4;dz++) {
            int x = fx+dx, y = fy+dy, z = fz+dz;
            if (p.worldObj.getBlock(x,y,z)!=Blocks.water || p.worldObj.getBlockMetadata(x,y,z)!=0) continue;
            Vec3 to = Vec3.createVectorHelper(x+.5,y+.5,z+.5);
            MovingObjectPosition hit = p.worldObj.rayTraceBlocks(eye(p),to,true);
            if (hit==null || hit.blockX!=x || hit.blockY!=y || hit.blockZ!=z || eye(p).distanceTo(to)>4.5) continue;
            equip(p,"minecraft:bucket:0");
            look(p,x+.5,y+.5,z+.5);
            p.theItemInWorldManager.tryUseItem(p,p.worldObj,p.inventory.getCurrentItem());
            check(p.inventory.hasItem(Items.water_bucket),"Bucket did not fill");
            Map<String,Object> done = new LinkedHashMap<>();
            done.put("filled","minecraft:water_bucket:0");
            done.put("pos",new int[]{x,y,z});
            return done;
        }
        throw new IllegalArgumentException("No visible water source within reach");
    }

    private static Map<String,Object> discard(EntityPlayerMP p,Command c) {
        check(RUBBLE.contains(Names.damage(c.block)<0 ? c.block+":0" : c.block),"Not on the rubble list");
        int left = c.count;
        for (int i=0;i<36 && left>0;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (!Names.same(s,c.block)) continue;
            ItemStack part = p.inventory.decrStackSize(i,Math.min(left,s.stackSize));
            left -= part.stackSize;
            EntityItem thrown = p.dropPlayerItemWithRandomChoice(part,false);
            if (thrown!=null) thrown.delayBeforeCanPickup = 6000;
        }
        check(left<c.count,"Nothing to throw away");
        Map<String,Object> done = new LinkedHashMap<>();
        done.put("discarded",c.count-left);
        done.put("item",c.block);
        return done;
    }

    static Map<String,Object> craft(EntityPlayerMP p,String id,int times) {
        long end = System.nanoTime()+25_000_000L;
        IRecipe recipe = Recipes.crafting(id);
        Recipes.Grid grid = Recipes.grid(recipe);
        check(grid!=null,"Unknown recipe "+id);
        int made = 0, done = 0;
        String what = null;
        do {
            try {
                ItemStack out = once(p,recipe,grid,id);
                what = Names.of(out);
                made += out.stackSize;
                done++;
            } catch (IllegalArgumentException empty) { if (done==0) throw empty; break; }
        } while (done<times && System.nanoTime()<end);
        Map<String,Object> result = new LinkedHashMap<>();
        result.put("crafted",what);
        result.put("count",made);
        result.put("times",done);
        result.put("recipe",id);
        return result;
    }
    /** Lays the grid of a real workbench from the bag and takes the result out of its slot, so tools wear and buckets come back. */
    private static ItemStack once(EntityPlayerMP p,IRecipe recipe,Recipes.Grid grid,String id) {
        int[] slots = new int[grid.parts.size()], used = new int[36];
        check(assign(p,grid.parts,0,slots,used,new int[]{4096}),"Missing ingredients for "+id);
        boolean table = grid.width>2 || grid.height>2;
        int[] bench = table ? bench(p) : new int[]{(int) p.posX,(int) p.posY,(int) p.posZ};
        ContainerWorkbench menu = new ContainerWorkbench(p.inventory,p.worldObj,bench[0],bench[1],bench[2]);
        try {
            for (int i=0;i<slots.length;i++) if (slots[i]>=0)
                menu.craftMatrix.setInventorySlotContents(i/grid.width*3+i%grid.width,p.inventory.decrStackSize(slots[i],1));
            Slot out = menu.getSlot(0);
            ItemStack got = out.getStack(), want = recipe.getRecipeOutput();
            check(got!=null && want!=null && got.getItem()==want.getItem() && got.getItemDamage()==want.getItemDamage() && got.stackSize==want.stackSize,"Live grid refused recipe "+id);
            check(Names.material(got).equals(Names.material(want)),"The grid gives a tool of "+Names.material(got));
            check(p.inventory.getFirstEmptyStack()>=0,"Need inventory space");
            got = got.copy();
            out.onPickupFromSlot(p,got);
            ItemStack kept = got.copy();
            if (!p.inventory.addItemStackToInventory(got)) p.dropPlayerItemWithRandomChoice(got,false);
            return kept;
        } finally {
            for (int i=0;i<9;i++) {
                ItemStack rest = menu.craftMatrix.getStackInSlotOnClosing(i);
                if (rest!=null && !p.inventory.addItemStackToInventory(rest)) p.dropPlayerItemWithRandomChoice(rest,false);
            }
        }
    }
    private static boolean assign(EntityPlayerMP p,List<List<ItemStack>> parts,int at,int[] slots,int[] used,int[] budget) {
        if (at==slots.length) return true;
        if (--budget[0]<0) return false;
        List<ItemStack> any = parts.get(at);
        if (any==null) { slots[at] = -1; return assign(p,parts,at+1,slots,used,budget); }
        for (int i=0;i<36;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s==null || s.stackSize<=used[i]) continue;
            boolean fits = false;
            for (ItemStack a : any) fits |= net.minecraftforge.oredict.OreDictionary.itemMatches(a,s,false);
            if (!fits) continue;
            slots[at] = i;
            used[i]++;
            if (assign(p,parts,at+1,slots,used,budget)) return true;
            used[i]--;
        }
        return false;
    }
    private static int[] bench(EntityPlayerMP p) {
        int fx = (int) Math.floor(p.posX), fy = (int) Math.floor(p.posY), fz = (int) Math.floor(p.posZ);
        for (int dx=-4;dx<=4;dx++) for (int dy=-3;dy<=3;dy++) for (int dz=-4;dz<=4;dz++)
            if (p.worldObj.getBlock(fx+dx,fy+dy,fz+dz)==Blocks.crafting_table && reachable(p,fx+dx,fy+dy,fz+dz)) return new int[]{fx+dx,fy+dy,fz+dz};
        throw new IllegalArgumentException("Need a reachable crafting table");
    }
}
