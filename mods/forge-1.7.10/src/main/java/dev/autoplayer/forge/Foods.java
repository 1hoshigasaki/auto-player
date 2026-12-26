/*
 * Never run in the game. Every name here was type-checked against the jars of pack 2.9.3, see docs/gtnh-bridge.md.
 */
package dev.autoplayer.forge;

import dev.autoplayer.core.Meal;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.ItemStack;
import squeek.applecore.api.AppleCoreAPI;
import squeek.spiceoflife.foodtracker.FoodHistory;

/** What food is worth to this player now. AppleCore knows it with all changes, Spice of Life knows what was eaten. Works on both sides. */
final class Foods {
    static boolean is(ItemStack stack) {
        try { return stack!=null && stack.getItem()!=null && AppleCoreAPI.accessor.isFood(stack); }
        catch (RuntimeException broken) { return false; }  // Some mods fail on odd damage numbers.
    }
    /** Null when it is no food. */
    static Meal.Food of(EntityPlayer p,ItemStack stack) {
        if (!is(stack)) return null;
        ItemStack one = stack.copy();
        one.stackSize = 1;
        FoodHistory past = FoodHistory.get(p);
        return new Meal.Food(Names.of(one),AppleCoreAPI.accessor.getFoodValuesForPlayer(one,p).hunger,AppleCoreAPI.accessor.getFoodValues(one).hunger,
                past==null ? 0 : past.getFoodCountIgnoringFoodGroups(one));
    }
}
