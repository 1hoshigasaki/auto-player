/*
 * Never run in the game. Every name here was type-checked against the jars of pack 2.9.3, see docs/gtnh-bridge.md.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Command;
import dev.autoplayer.core.Kitchen;
import dev.autoplayer.core.Meal;
import gregtech.api.items.MetaGeneratedTool;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.IInventory;
import net.minecraft.inventory.ISidedInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.item.crafting.FurnaceRecipes;
import net.minecraft.item.crafting.IRecipe;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.tileentity.TileEntityFurnace;
import net.minecraftforge.oredict.OreDictionary;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import static dev.autoplayer.forge.Names.check;

/**
 * Cooks from the bag and one chest, at a workbench and in plain furnaces in reach. Remembers nothing between two calls:
 * while a furnace works the answer is waiting, and the same command goes on from what is there then.
 */
final class Cook {
    private static final int DEEP = 5;
    /** Everything that leads to food, read once from the live recipes. */
    private static Cook book;
    private final Kitchen kitchen;
    private final Map<String,ItemStack> dishes = new TreeMap<>(), raw = new HashMap<>();
    private final Set<String> baked = new HashSet<>();

    private Cook() {
        Map<String,List<Object[]>> makers = new HashMap<>();
        Set<String> next = new HashSet<>(), done = new HashSet<>();
        for (Map.Entry<String,IRecipe> e : Recipes.crafts().entrySet()) note(makers,next,e.getValue().getRecipeOutput(),e.getKey(),e.getValue());
        for (Object o : FurnaceRecipes.smelting().getSmeltingList().entrySet()) {
            Map.Entry<?,?> e = (Map.Entry<?,?>) o;
            ItemStack in = (ItemStack) e.getKey();
            if (in!=null && in.getItem()!=null) note(makers,next,(ItemStack) e.getValue(),"oven:"+Names.of(in),in);
        }
        Map<String,Kitchen.Recipe> all = new LinkedHashMap<>();
        for (int round=0;round<DEEP;round++) {
            Set<String> more = new HashSet<>();
            for (String kind : next) if (done.add(kind)) for (Object[] m : makers.getOrDefault(kind,Collections.<Object[]>emptyList())) {
                Kitchen.Recipe r = recipe((String) m[0],(ItemStack) m[1],m[2]);
                if (r==null || all.put(r.id,r)!=null) continue;
                if (r.oven) { raw.put(r.id,(ItemStack) m[2]); baked.add(r.out); }
                for (Kitchen.Part part : r.parts) for (String id : part.used()) more.add(Names.plain(id));
            }
            next = more;
        }
        kitchen = new Kitchen(all.values());
    }
    private void note(Map<String,List<Object[]>> makers,Set<String> foods,ItemStack out,String id,Object how) {
        if (out==null || out.getItem()==null) return;
        String name = Names.of(out);
        makers.computeIfAbsent(Names.plain(name),k -> new ArrayList<>()).add(new Object[]{id,out,how});
        if (Foods.is(out)) { dishes.putIfAbsent(name,out); foods.add(Names.plain(name)); }
    }
    private static Kitchen.Recipe recipe(String id,ItemStack out,Object how) {
        List<Kitchen.Part> parts = new ArrayList<>();
        if (how instanceof ItemStack) parts.add(part(Collections.singletonList((ItemStack) how),true));
        else for (List<ItemStack> any : Recipes.grid((IRecipe) how).parts) if (any!=null) parts.add(part(any,false));
        return parts.contains(null) ? null : new Kitchen.Recipe(id,Names.of(out),Math.max(1,out.stackSize),how instanceof ItemStack,parts);
    }
    private static Kitchen.Part part(List<ItemStack> any,boolean oven) {
        Map<String,Boolean> all = new LinkedHashMap<>();
        for (ItemStack s : any) if (s!=null && s.getItem()!=null) all.put(Names.of(s),!oven && keeps(s));
        return all.isEmpty() ? null : new Kitchen.Part(all);
    }
    /** A pot or a knife comes back out of the grid. A bucket comes back empty, so its milk is used up. */
    private static boolean keeps(ItemStack s) {
        if (s.getItem() instanceof MetaGeneratedTool) return true;
        try {
            ItemStack left = s.getItem().hasContainerItem(s) ? s.getItem().getContainerItem(s) : null;
            return left!=null && left.getItem()==s.getItem();
        } catch (RuntimeException broken) { return false; }
    }

    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        if (book==null) book = new Cook();
        return c.action.equals("menu") ? book.menu(p,c) : book.cook(p,c);
    }
    private static IInventory chest(EntityPlayerMP p,Command c) {
        if (c.x==0 && c.y==0 && c.z==0) return null;
        check(Workshop.reachable(p,c.x,c.y,c.z),"The chest is out of reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        check(te instanceof IInventory && !(te instanceof ISidedInventory),"There is no chest at this place");
        return (IInventory) te;
    }
    private static Map<String,Integer> stock(EntityPlayerMP p,IInventory chest) {
        Map<String,Integer> all = Loot.bag(p);
        if (chest!=null) for (int i=0;i<chest.getSizeInventory();i++) {
            ItemStack s = chest.getStackInSlot(i);
            if (s!=null && s.getItem()!=null) all.merge(Names.of(s),s.stackSize,Integer::sum);
        }
        return all;
    }
    private List<Kitchen.Plan> plans(EntityPlayerMP p,int count,Map<String,Integer> stock,int most) {
        List<Meal.Food> all = new ArrayList<>();
        for (ItemStack s : dishes.values()) { Meal.Food f = Foods.of(p,s); if (f!=null) all.add(f); }
        return kitchen.menu(all,count,stock,most);
    }
    private Map<String,Object> menu(EntityPlayerMP p,Command c) {
        List<Object> list = new ArrayList<>();
        for (Kitchen.Plan plan : plans(p,8,stock(p,chest(p,c)),16)) {
            Meal.Food f = Foods.of(p,dishes.get(plan.dish));
            Map<String,Object> row = new LinkedHashMap<>();
            row.put("item",plan.dish);
            row.put("name",Names.shown(dishes.get(plan.dish)));
            row.put("count",plan.portions);
            row.put("hunger",f.now);
            row.put("eaten",f.eaten);
            row.put("uses",plan.uses);
            row.put("tools",plan.tools);
            list.add(row);
        }
        return Collections.<String,Object>singletonMap("dishes",list);
    }

    private Map<String,Object> cook(EntityPlayerMP p,Command c) {
        IInventory chest = chest(p,c);
        String wish = c.block.isEmpty() || Names.damage(c.block)>=0 ? c.block : c.block+":0";
        Map<String,Object> row = new LinkedHashMap<>();
        Map<String,Integer> out = new TreeMap<>();
        if (collect(p,out)) { row.put("dish",wish); return waiting(row); }
        for (Map.Entry<String,Integer> e : out.entrySet()) if (wish.isEmpty() ? dishes.containsKey(e.getKey()) : e.getKey().equals(wish)) {
            row.put("dish",e.getKey());
            row.put("count",e.getValue());
            row.put("waiting",false);
            return row;
        }
        Map<String,Integer> stock = stock(p,chest);
        Kitchen.Plan plan = null;
        if (!wish.isEmpty()) {
            plan = kitchen.most(wish,c.count,stock);
            check(plan!=null,"Not enough for "+wish+". Missing "+kitchen.missing(wish,stock));
        } else for (Kitchen.Plan best : plans(p,c.count,stock,1)) plan = best;
        check(plan!=null,"Nothing to cook from what is here");
        row.put("dish",plan.dish);
        Map<String,Integer> need = new LinkedHashMap<>(plan.uses);
        for (String tool : plan.tools) need.putIfAbsent(tool,1);
        if (chest!=null) fetch(p,chest,need);
        int made = 0;
        for (Kitchen.Step step : plan.steps) {
            if (step.recipe.oven) { bake(p,raw.get(step.recipe.id),step.times); return waiting(row); }
            Map<String,Object> done = Workshop.craft(p,step.recipe.id,step.times);
            made = (Integer) done.get("count");
            if ((Integer) done.get("times")<step.times && step!=plan.steps.get(plan.steps.size()-1)) return waiting(row);
        }
        row.put("count",made);
        row.put("waiting",false);
        return row;
    }
    /** The caller should name this dish next time, so that it goes on with the same one. */
    private static Map<String,Object> waiting(Map<String,Object> row) { row.put("count",0); row.put("waiting",true); return row; }

    private static void fetch(EntityPlayerMP p,IInventory chest,Map<String,Integer> need) {
        Map<String,Integer> bag = Loot.bag(p);
        for (Map.Entry<String,Integer> e : need.entrySet()) {
            int left = e.getValue()-bag.getOrDefault(e.getKey(),0);
            for (int i=0;i<chest.getSizeInventory() && left>0;i++) {
                if (!Names.same(chest.getStackInSlot(i),e.getKey())) continue;
                check(p.inventory.getFirstEmptyStack()>=0,"Need inventory space");
                ItemStack part = chest.decrStackSize(i,Math.min(left,chest.getStackInSlot(i).stackSize));
                left -= part.stackSize;
                p.inventory.addItemStackToInventory(part);
            }
        }
        chest.markDirty();
        p.inventoryContainer.detectAndSendChanges();
    }

    // ---- Furnaces
    private static List<TileEntityFurnace> ovens(EntityPlayerMP p) {
        List<TileEntityFurnace> all = new ArrayList<>();
        int fx = (int) Math.floor(p.posX), fy = (int) Math.floor(p.posY), fz = (int) Math.floor(p.posZ);
        for (int dx=-4;dx<=4;dx++) for (int dy=-3;dy<=3;dy++) for (int dz=-4;dz<=4;dz++) {
            TileEntity te = p.worldObj.getTileEntity(fx+dx,fy+dy,fz+dz);
            if (te!=null && te.getClass()==TileEntityFurnace.class && Workshop.reachable(p,fx+dx,fy+dy,fz+dz)) all.add((TileEntityFurnace) te);
        }
        return all;
    }
    /** Takes finished food out. True while some of it is still in the fire. */
    private boolean collect(EntityPlayerMP p,Map<String,Integer> out) {
        boolean busy = false;
        for (TileEntityFurnace oven : ovens(p)) {
            ItemStack in = oven.getStackInSlot(0), made = oven.getStackInSlot(2);
            ItemStack result = in==null ? null : FurnaceRecipes.smelting().getSmeltingResult(in);
            if (result!=null && baked.contains(Names.of(result))) { stoke(p,oven,in.stackSize); busy = true; continue; }
            if (made==null || !baked.contains(Names.of(made)) || p.inventory.getFirstEmptyStack()<0) continue;
            made = made.copy();
            out.merge(Names.of(made),made.stackSize,Integer::sum);
            oven.setInventorySlotContents(2,null);
            oven.markDirty();
            p.inventory.addItemStackToInventory(made);
        }
        return busy;
    }
    private static void stoke(EntityPlayerMP p,TileEntityFurnace oven,int items) {
        if (oven.furnaceBurnTime>0 || oven.getStackInSlot(1)!=null) return;
        for (int i=0;i<36;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s==null || !Names.plain(Names.of(s)).equals("minecraft:coal")) continue;
            oven.setInventorySlotContents(1,p.inventory.decrStackSize(i,Math.min(s.stackSize,(items+7)/8)));
            oven.markDirty();
            return;
        }
        throw new IllegalArgumentException("The furnace needs coal or charcoal from the bag");
    }
    private static void bake(EntityPlayerMP p,ItemStack raw,int count) {
        for (TileEntityFurnace oven : ovens(p)) {
            if (oven.getStackInSlot(0)!=null || oven.getStackInSlot(2)!=null) continue;
            ItemStack load = null;
            for (int i=0;i<36;i++) {
                ItemStack s = p.inventory.mainInventory[i];
                if (s==null || !OreDictionary.itemMatches(raw,s,false) || load!=null && !Names.of(load).equals(Names.of(s))) continue;
                int most = count-(load==null ? 0 : load.stackSize);
                if (most<=0) break;
                if (load==null) stoke(p,oven,count);
                ItemStack part = p.inventory.decrStackSize(i,Math.min(most,s.stackSize));
                if (load==null) load = part; else load.stackSize += part.stackSize;
            }
            check(load!=null,"Missing "+Names.of(raw)+" for the furnace");
            oven.setInventorySlotContents(0,load);
            oven.markDirty();
            p.inventoryContainer.detectAndSendChanges();
            return;
        }
        throw new IllegalArgumentException("Need an empty furnace within reach");
    }
}
