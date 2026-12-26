/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import cpw.mods.fml.relauncher.ReflectionHelper;
import dev.autoplayer.core.Marks;
import net.minecraft.nbt.NBTBase;
import net.minecraft.nbt.NBTTagByteArray;
import net.minecraft.nbt.NBTTagCompound;
import net.minecraft.nbt.NBTTagIntArray;
import net.minecraft.nbt.NBTTagList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;
import net.minecraft.block.Block;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraftforge.fluids.FluidStack;
import net.minecraftforge.oredict.OreDictionary;
import java.util.ArrayList;
import java.util.List;

/** Names that hold for every world. Number IDs of blocks and items change from world to world and never leave the game. */
final class Names {
    static void check(boolean ok,String why) { if (!ok) throw new IllegalArgumentException(why); }

    /** The 36 slots of the bag. Backhand puts a slot for the other hand behind them, which must not count as free room. */
    static List<ItemStack> bag(net.minecraft.entity.player.EntityPlayer p) { return Arrays.asList(p.inventory.mainInventory).subList(0,36); }
    /** Name and damage. For things that wear out the damage is no part of the name. */
    static String of(ItemStack stack) {
        return Item.itemRegistry.getNameForObject(stack.getItem())+":"+(stack.isItemStackDamageable() ? 0 : stack.getItemDamage());
    }
    static String of(Block block,int meta) { return Block.blockRegistry.getNameForObject(block)+":"+meta; }
    static String of(FluidStack fluid) { return "fluid:"+fluid.getFluid().getName(); }
    static String shown(ItemStack stack) {
        try { return stack.getDisplayName().replaceAll("(?i)\u00a7[0-9A-FK-OR]",""); }
        catch (RuntimeException broken) { return of(stack); }  // Some mods fail on odd damage numbers.
    }
    /** Ore dictionary names, such as ingotRedAlloy. */
    static List<String> ore(ItemStack stack) {
        List<String> all = new ArrayList<>();
        for (int id : OreDictionary.getOreIDs(stack)) all.add(OreDictionary.getOreName(id));
        return all;
    }
    /** A short text for the NBT of an item, empty without any. */
    static String mark(ItemStack stack) { return stack.hasTagCompound() ? Marks.of(tree(stack.getTagCompound())) : ""; }
    private static Map<String,Object> tree(NBTTagCompound tag) {
        Map<String,Object> all = new HashMap<>();
        for (Object key : tag.func_150296_c()) all.put((String) key,value(tag.getTag((String) key)));
        return all;
    }
    private static Object value(NBTBase tag) {
        if (tag instanceof NBTTagCompound) return tree((NBTTagCompound) tag);
        // The text of these two only tells their length.
        if (tag instanceof NBTTagByteArray) return Arrays.toString(((NBTTagByteArray) tag).func_150292_c());
        if (tag instanceof NBTTagIntArray) return Arrays.toString(((NBTTagIntArray) tag).func_150302_c());
        if (!(tag instanceof NBTTagList)) return tag.toString();
        List<Object> all = new ArrayList<>();
        // A list has no way to hand out parts of any kind on a server, so read its field.
        List<?> parts = ReflectionHelper.getPrivateValue(NBTTagList.class,(NBTTagList) tag,"tagList","field_74747_a");
        for (Object part : parts) all.add(value((NBTBase) part));
        return all;
    }
    /** What the head of a GregTech tool is made of, such as Diamond. Empty for everything else. */
    static String material(ItemStack stack) {
        return stack.hasTagCompound() ? stack.getTagCompound().getCompoundTag("GT.ToolStats").getString("PrimaryMaterial") : "";
    }
    /** A tool that takes 3 by 3. Tinkers' Construct hammers do it without a switch, so use a pickaxe for single blocks. */
    static boolean broad(ItemStack tool) {
        if (tool==null) return false;
        String kind = tool.getItem().getClass().getSimpleName();
        return kind.equals("Hammer") || kind.equals("Excavator") || kind.equals("LumberAxe");
    }
    static String plain(String id) {
        int first = id.indexOf(':'), last = id.lastIndexOf(':');
        return first==last ? id : id.substring(0,last);
    }
    /** -1 when the name carries none. */
    static int damage(String id) {
        int first = id.indexOf(':'), last = id.lastIndexOf(':');
        return first==last ? -1 : Integer.parseInt(id.substring(last+1));
    }
    /** An item without a damage number means damage 0, never any. A wrong guess could throw away the wrong thing. */
    static ItemStack stack(String id,int count) {
        Item item = (Item) Item.itemRegistry.getObject(plain(id));
        check(item!=null,"Unknown item "+id);
        return new ItemStack(item,count,Math.max(0,damage(id)));
    }
    static boolean same(ItemStack stack,String id) {
        return stack!=null && stack.getItem()!=null && of(stack).equals(damage(id)<0 ? id+":0" : id);
    }
}
