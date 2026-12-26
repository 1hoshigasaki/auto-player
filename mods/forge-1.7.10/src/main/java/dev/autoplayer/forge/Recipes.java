/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Json;
import dev.autoplayer.core.Marks;
import gregtech.api.items.MetaGeneratedTool;
import gregtech.api.recipe.RecipeMap;
import gregtech.api.util.GTRecipe;
import gregtech.api.util.GTRecipeConstants;
import net.minecraft.item.ItemStack;
import net.minecraft.item.crafting.CraftingManager;
import net.minecraft.item.crafting.FurnaceRecipes;
import net.minecraft.item.crafting.IRecipe;
import net.minecraft.item.crafting.ShapedRecipes;
import net.minecraft.item.crafting.ShapelessRecipes;
import net.minecraftforge.fluids.FluidStack;
import net.minecraftforge.oredict.ShapedOreRecipe;
import net.minecraftforge.oredict.ShapelessOreRecipe;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.zip.GZIPOutputStream;

/**
 * Writes the live recipes in the form that planner.py and chain.py read. A few milliseconds in each tick.
 * Recipes have no names in 1.7.10. The ID is a hash of the content, so it stays the same until the recipe changes.
 */
final class Recipes {
    /** What lies where in the grid. Null for an empty place. */
    static final class Grid {
        final int width, height;
        final List<List<ItemStack>> parts = new ArrayList<>();
        Grid(int width,int height) { this.width = width; this.height = height; }
    }
    private static Map<String,IRecipe> crafting;

    private final ByteArrayOutputStream bytes = new ByteArrayOutputStream();
    private final Writer out;
    private final Iterator<Object[]> work;
    /** Display and ore dictionary names of every item seen. */
    private final Map<String,ItemStack> seen = new TreeMap<>();
    private final Set<String> ids = new LinkedHashSet<>();
    private Iterator<Map.Entry<String,ItemStack>> names;
    int count, skipped;

    Recipes() throws IOException {
        out = new OutputStreamWriter(new GZIPOutputStream(bytes),StandardCharsets.UTF_8);
        out.write("{\"recipes\":[");
        work = all().iterator();
    }
    private static List<Object[]> all() {
        List<Object[]> all = new ArrayList<>();
        for (Object r : CraftingManager.getInstance().getRecipeList()) all.add(new Object[]{"minecraft:crafting",r});
        for (Object e : FurnaceRecipes.smelting().getSmeltingList().entrySet()) all.add(new Object[]{"minecraft:smelting",e});
        for (RecipeMap<?> map : RecipeMap.ALL_RECIPE_MAPS.values()) for (GTRecipe r : map.getAllRecipes())
            if (r.mEnabled && !r.mFakeRecipe) all.add(new Object[]{"gregtech:"+map.unlocalizedName,r,map.getAmperage()});
        return all;
    }

    /** Null until everything is written. */
    byte[] step() throws IOException {
        long end = System.nanoTime()+5_000_000L;
        while (System.nanoTime()<end) {
            if (work.hasNext()) {
                Object[] next = work.next();
                Map<String,Object> row = null;
                try { row = read(next); }
                catch (RuntimeException | LinkageError e) { if (skipped<4) AutoPlayer.LOG.warn("Cannot describe a recipe",e); }
                if (row==null) { skipped++; continue; }
                String id = id(row);
                if (!ids.add(id)) continue;  // The same recipe twice.
                Map<String,Object> named = new LinkedHashMap<>();
                named.put("id",id);
                named.putAll(row);
                out.write((count++>0 ? "," : "")+Json.write(named));
                continue;
            }
            if (names==null) {
                names = seen.entrySet().iterator();
                out.write("],\"skipped\":"+skipped+",\"names\":{");
                first = true;
            }
            if (!names.hasNext()) {
                out.write("}}");
                out.close();
                return bytes.toByteArray();
            }
            Map.Entry<String,ItemStack> e = names.next();
            Map<String,Object> about = about(e.getValue());
            out.write((first ? "" : ",")+Json.write(e.getKey())+":"+Json.write(about));
            first = false;
        }
        return null;
    }
    private boolean first;

    static String id(Map<String,Object> row) {
        try {
            byte[] hash = MessageDigest.getInstance("SHA-1").digest(Json.write(row).getBytes(StandardCharsets.UTF_8));
            StringBuilder text = new StringBuilder(row.get("type").equals("minecraft:crafting") ? "craft:" : "recipe:");
            for (int i=0;i<8;i++) text.append(String.format("%02x",hash[i]));
            return text.toString();
        } catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }

    private static String key(ItemStack stack) { return Names.of(stack)+Names.mark(stack); }
    /** The plain item is always listed. One with NBT gets a line of its own. */
    private String[] see(ItemStack stack,boolean exact) {
        String id = Names.of(stack), mark = exact ? Names.mark(stack) : "";
        if (!seen.containsKey(id)) {
            ItemStack bare = stack.copy();
            bare.setTagCompound(null);
            seen.put(id,bare);
        }
        if (!mark.isEmpty()) seen.putIfAbsent(id+mark,stack);
        return new String[]{id,mark};
    }
    private static Map<String,Object> about(ItemStack stack) {
        String keeps = "";
        long uses = 0;
        int max = 64;
        try {
            max = stack.getMaxStackSize();
            ItemStack one = stack.copy(), left = null;
            one.stackSize = 1;
            if (one.getItem().hasContainerItem(one)) left = one.getItem().getContainerItem(one);
            if (left!=null && left.getItem()!=null) {
                keeps = key(left);
                if (stack.getItem() instanceof MetaGeneratedTool) {
                    long wear = MetaGeneratedTool.getToolDamage(left)-MetaGeneratedTool.getToolDamage(stack);
                    if (wear>0) uses = MetaGeneratedTool.getToolMaxDamage(stack)/wear;
                } else if (left.getItem()==stack.getItem() && stack.isItemStackDamageable() && left.getItemDamage()>stack.getItemDamage())
                    uses = stack.getMaxDamage()/(left.getItemDamage()-stack.getItemDamage());
            } else if (stack.getItem() instanceof MetaGeneratedTool) keeps = Names.of(stack);  // Without a material it breaks at once. A real one stays.
        } catch (RuntimeException | LinkageError broken) { keeps = ""; uses = 0; }  // Odd items of other mods. The name still counts.
        return Marks.about(Names.shown(stack),Names.ore(stack),Names.material(stack),max,keeps,uses);
    }
    /** Exact is false where the game does not look at NBT: crafting grids and furnaces. */
    private Map<String,Object> part(List<ItemStack> any,int count,boolean exact) {
        List<String[]> list = new ArrayList<>();
        for (ItemStack s : any) if (s!=null && s.getItem()!=null) list.add(see(s,exact));
        return Marks.part(list,count);
    }
    private Map<String,Object> read(Object[] next) {
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("type",next[0]);
        if (next[1] instanceof IRecipe) return craft(row,(IRecipe) next[1]);
        if (next[1] instanceof Map.Entry) {
            Map.Entry<?,?> e = (Map.Entry<?,?>) next[1];
            ItemStack made = (ItemStack) e.getValue();
            row.put("in",Collections.singletonList(part(Collections.singletonList((ItemStack) e.getKey()),1,false)));
            row.put("out",Collections.singletonList(part(Collections.singletonList(made),made.stackSize,true)));
            row.put("ticks",200);
            return row;
        }
        GTRecipe r = (GTRecipe) next[1];
        List<Object> in = new ArrayList<>(), made = new ArrayList<>();
        ItemStack[][] other = r instanceof GTRecipe.GTRecipe_WithAlt ? ((GTRecipe.GTRecipe_WithAlt) r).mOreDictAlt : null;
        for (int i=0;i<r.mInputs.length;i++) {
            ItemStack s = r.mInputs[i];
            if (s==null) continue;
            List<ItemStack> any = other!=null && i<other.length && other[i]!=null ? java.util.Arrays.asList(other[i]) : Collections.singletonList(s);
            Map<String,Object> part = part(any,Math.max(1,s.stackSize),true);
            // Size 0 stands for a mold, a lens or a circuit number. It has to be there and is not used up.
            chance(part,s.stackSize==0 ? 0 : r.mInputChances==null || i>=r.mInputChances.length ? 10000 : r.mInputChances[i]);
            in.add(part);
        }
        for (FluidStack f : r.mFluidInputs) if (f!=null) in.add(fluid(f));
        for (int i=0;i<r.mOutputs.length;i++) if (r.mOutputs[i]!=null) {
            Map<String,Object> part = part(Collections.singletonList(r.mOutputs[i]),r.mOutputs[i].stackSize,true);
            chance(part,r.getOutputChance(i));
            made.add(part);
        }
        for (int i=0;i<r.mFluidOutputs.length;i++) if (r.mFluidOutputs[i]!=null) {
            Map<String,Object> part = fluid(r.mFluidOutputs[i]);
            if (r.mFluidOutputChances!=null && i<r.mFluidOutputChances.length) chance(part,r.mFluidOutputChances[i]);
            made.add(part);
        }
        row.put("in",in);
        row.put("out",made);
        // Generators have a negative number. Those give power.
        Map<String,Object> power = new LinkedHashMap<>();
        int amps = Math.max(1,(Integer) next[2]);
        power.put("eu",Math.abs((long) r.mEUt)*amps);
        power.put("voltage",Math.abs(r.mEUt));
        power.put("amps",amps);
        row.put("tickIn",r.mEUt>0 ? Collections.singletonList(power) : Collections.emptyList());
        row.put("tickOut",r.mEUt<0 ? Collections.singletonList(power) : Collections.emptyList());
        row.put("ticks",r.mDuration);
        List<String> rules = new ArrayList<>();
        if (Boolean.TRUE.equals(r.getMetadataOrDefault(GTRecipeConstants.CLEANROOM,false))) rules.add("cleanroom");
        if (Boolean.TRUE.equals(r.getMetadataOrDefault(GTRecipeConstants.LOW_GRAVITY,false))) rules.add("low gravity");
        if (!rules.isEmpty()) row.put("conditions",rules);
        Integer heat = r.getMetadataOrDefault(GTRecipeConstants.COIL_HEAT,null), fuel = r.getMetadataOrDefault(GTRecipeConstants.FUEL_VALUE,null);
        if (heat!=null) row.put("heat",heat);
        if (fuel!=null) row.put("fuel",fuel);
        // Its meaning depends on the machine: heat in the blast furnace, fuel value in generators.
        if (r.mSpecialValue!=0) row.put("special",r.mSpecialValue);
        return row;
    }
    private static void chance(Map<String,Object> part,int chance) {
        if (chance==10000) return;
        part.put("chance",chance);
        part.put("maxChance",10000);
    }
    private static Map<String,Object> fluid(FluidStack f) {
        Map<String,Object> part = new LinkedHashMap<>();
        part.put("fluids",Collections.singletonList(Names.of(f)));
        part.put("count",f.amount);
        return part;
    }
    private Map<String,Object> craft(Map<String,Object> row,IRecipe recipe) {
        Grid grid = grid(recipe);
        ItemStack made = recipe.getRecipeOutput();
        if (grid==null || made==null || made.getItem()==null) return null;
        List<Object> in = new ArrayList<>();
        for (List<ItemStack> any : grid.parts) in.add(any==null ? Collections.singletonMap("empty",true) : part(any,1,false));
        row.put("in",in);
        row.put("out",Collections.singletonList(part(Collections.singletonList(made),made.stackSize,true)));
        row.put("width",grid.width);
        row.put("height",grid.height);
        return row;
    }

    /** Null for kinds of recipes that only their own mod understands. They are counted as skipped. */
    static Grid grid(IRecipe recipe) {
        Object[] parts;
        int width, height;
        if (recipe instanceof ShapedRecipes) {
            parts = ((ShapedRecipes) recipe).recipeItems;
            width = ((ShapedRecipes) recipe).recipeWidth;
            height = ((ShapedRecipes) recipe).recipeHeight;
        } else if (recipe instanceof ShapedOreRecipe) {
            parts = ((ShapedOreRecipe) recipe).getInput();
            width = number(recipe,"width");
            height = number(recipe,"height");
        } else {
            if (recipe instanceof ShapelessRecipes) parts = ((ShapelessRecipes) recipe).recipeItems.toArray();
            else if (recipe instanceof ShapelessOreRecipe) parts = ((ShapelessOreRecipe) recipe).getInput().toArray();
            else return null;
            width = parts.length<=4 ? 2 : 3;
            height = (parts.length+width-1)/width;
        }
        if (parts.length==0 || parts.length>9 || width<1 || width>3 || height>3) return null;
        Grid grid = new Grid(width,height);
        for (Object part : parts) {
            if (part==null) { grid.parts.add(null); continue; }
            List<ItemStack> any = new ArrayList<>();
            if (part instanceof ItemStack) any.add((ItemStack) part);
            else if (part instanceof List) for (Object s : (List<?>) part) any.add((ItemStack) s);
            else return null;
            if (any.isEmpty()) return null;  // Nothing in the pack fits, so nobody can craft it.
            grid.parts.add(any);
        }
        return grid;
    }
    /** Private in Forge 1614. GregTech and other mods extend the class, so walk up. */
    private static int number(Object o,String name) {
        for (Class<?> c = o.getClass();c!=null;c = c.getSuperclass()) try {
            Field f = c.getDeclaredField(name);
            f.setAccessible(true);
            return f.getInt(o);
        } catch (NoSuchFieldException up) { continue; }
        catch (IllegalAccessException e) { break; }
        return 0;
    }

    private static Map<String,Object[]> machines, reading;
    private static Iterator<Object[]> rest;
    /** Server thread. Type, recipe and amperage of a machine or furnace recipe. Null while the list is being read, 30 ms in each tick. */
    static Object[] machine(String id) {
        if (machines==null) {
            if (rest==null) { rest = all().iterator(); reading = new HashMap<>(); }
            Recipes reader = new Recipes(true);
            for (long end = System.nanoTime()+30_000_000L;rest.hasNext() && System.nanoTime()<end;) {
                Object[] next = rest.next();
                if (next[1] instanceof IRecipe) continue;
                try { reading.putIfAbsent(id(reader.read(next)),next); }
                catch (RuntimeException | LinkageError broken) { continue; }
            }
            if (rest.hasNext()) return null;
            machines = reading;
            reading = null;
        }
        Object[] found = machines.get(id);
        Names.check(found!=null,"Unknown recipe "+id);
        return found;
    }

    private Recipes(boolean lookup) { out = null; work = null; }
    /** All recipes that a grid can lay, by ID. Server thread. The first call reads the whole list, which may take a second. */
    static Map<String,IRecipe> crafts() {
        if (crafting==null) {
            Map<String,IRecipe> all = new HashMap<>();
            Recipes reader = new Recipes(true);
            for (Object r : CraftingManager.getInstance().getRecipeList()) try {
                Map<String,Object> row = new LinkedHashMap<>();
                row.put("type","minecraft:crafting");
                row = reader.craft(row,(IRecipe) r);
                if (row!=null) all.putIfAbsent(id(row),(IRecipe) r);
            } catch (RuntimeException broken) { continue; }
            crafting = all;
        }
        return crafting;
    }
    static IRecipe crafting(String id) {
        IRecipe found = crafts().get(id);
        Names.check(found!=null,"Unknown recipe "+id);
        return found;
    }
}
