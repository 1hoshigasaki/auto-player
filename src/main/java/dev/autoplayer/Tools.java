package dev.autoplayer;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.ClickType;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.LinkedHashMap;
import java.util.Map;

/** Digging tools. A mining hammer breaks 3 by 3, so it needs a check that Baritone cannot make. */
final class Tools {
    private static final String[] KINDS = {"_mining_hammer","_pickaxe","_spade",null,"_axe"};

    /** A hotbar slot, or -1 to keep the current one. Single means sneak, so that a hammer or spade breaks one block only. */
    record Grip(int slot,boolean single) {}

    private static String path(ItemStack stack) {
        var key = ForgeRegistries.ITEMS.getKey(stack.getItem());
        return stack.isEmpty() || key==null ? "" : key.getPath();
    }
    /** GregTech axes take the whole tree from one log, but only while the axe stays in the hand. */
    static boolean fells(ItemStack stack) {
        var tag = stack.getTagElement("GT.Behaviours");
        return tag!=null && tag.getBoolean("TreeFelling") && !tag.getBoolean("DisableTreeFelling");
    }
    /** The small hammer and the file also dig, but they are for crafting and the hammer crushes ore. */
    private static boolean digs(ItemStack stack) {
        for (String kind : KINDS) if (kind!=null && path(stack).endsWith(kind)) return true;
        return path(stack).endsWith("_shovel");
    }
    private static boolean hammer(ItemStack stack) { return path(stack).endsWith(KINDS[0]); }
    /** Both break 3 by 3 unless the player sneaks. */
    static boolean wide(ItemStack stack) { return hammer(stack) || path(stack).endsWith(KINDS[2]); }

    static boolean hammers(Player player) {
        for (int i=0;i<9;i++) if (hammer(player.getInventory().getItem(i))) return true;
        return false;
    }

    /** Whether anything in the hotbar gets drops out of stone. */
    static boolean breaks(Player player) {
        for (int i=0;i<9;i++) if (player.getInventory().getItem(i).isCorrectToolForDrops(Blocks.STONE.defaultBlockState())) return true;
        return false;
    }

    /** Hotbar order is hammer, pickaxe or a second hammer, spade or shovel, ladders, axe. A GregTech axe goes before a faster plain one, since it fells trees. */
    static Map<String,Object> loadout(ServerPlayer p) {
        Map<String,Object> held = new LinkedHashMap<>();
        for (int slot=0;slot<KINDS.length;slot++) {
            if (KINDS[slot]==null) continue;
            var block = (slot==2 ? Blocks.DIRT : slot==4 ? Blocks.OAK_LOG : Blocks.STONE).defaultBlockState();
            int best=-1;
            float speed=0;
            for (int i=0;i<36;i++) {
                var stack = p.getInventory().getItem(i);
                boolean spare = slot==1 && i!=0 && hammer(stack) || slot==2 && path(stack).endsWith("_shovel");
                if (!path(stack).endsWith(KINDS[slot]) && !spare) continue;
                float value = stack.getDestroySpeed(block)+(fells(stack) || slot==2 && !spare ? 100 : 0);
                if (spare && slot==1) value = .01f;  // Only without a pickaxe.
                if (value>speed) {
                    best=i;
                    speed=value;
                }
            }
            if (best<0) continue;
            if (best!=slot) p.inventoryMenu.clicked(best<9 ? best+36 : best,slot,ClickType.SWAP,p);
            held.put(slot==1 && hammer(p.getInventory().getItem(1)) ? "spare_hammer" : KINDS[slot].substring(1),path(p.getInventory().getItem(slot)));
        }
        Workshop.check(!held.isEmpty(),"No digging tools in the bag");
        // Another pickaxe within reach of the hotbar, for when the first one breaks far from the base.
        for (int i=0;i<36;i++) if (i!=1 && i!=5 && path(p.getInventory().getItem(i)).endsWith(KINDS[1])
                && p.getInventory().getItem(i).getDestroySpeed(Blocks.STONE.defaultBlockState())
                    > (path(p.getInventory().getItem(5)).endsWith(KINDS[1])
                        ? p.getInventory().getItem(5).getDestroySpeed(Blocks.STONE.defaultBlockState()) : 0)) {
            p.inventoryMenu.clicked(i<9 ? i+36 : i,5,ClickType.SWAP,p);
        }
        for (int i=0;i<36;i++) if (p.getInventory().getItem(i).is(Items.LADDER)) {
            if (i!=3) p.inventoryMenu.clicked(i<9 ? i+36 : i,3,ClickType.SWAP,p);
            held.put("ladder","ladder");
            break;
        }
        return held;
    }

    static Grip choose(Player player,BlockPos pos,BlockState state,Direction face) {
        return choose(player.getInventory(),state,
                (state.is(BlockTags.MINEABLE_WITH_PICKAXE) || state.is(BlockTags.MINEABLE_WITH_SHOVEL)) && wideBreakSafe(player,pos,face));
    }
    /** One block at a time. A shaft needs its walls, and the way home needs its stairs. */
    static Grip plain(Player player,BlockState state) { return choose(player.getInventory(),state,false); }

    private static Grip choose(Inventory bag,BlockState state,boolean area) {
        int best=-1;
        float speed=0;
        for (int i=0;i<9;i++) {
            var stack = bag.getItem(i);
            boolean drops = !state.requiresCorrectToolForDrops() || stack.isCorrectToolForDrops(state);
            if (!drops || stack.isDamageableItem() && !digs(stack) || stack.getDestroySpeed(state)<=1) continue;
            float value = stack.getDestroySpeed(state)+(wide(stack) ? 100 : 0);  // Before any pickaxe or shovel.
            if (value>speed) {
                best=i;
                speed=value;
            }
        }
        if (best>=0) return new Grip(best,!area && wide(bag.getItem(best)));
        if (!bag.getSelected().isDamageableItem()) return new Grip(-1,false);
        // Nothing suits this block. A hand is just as fast and does not wear out a tool.
        for (int i=0;i<9;i++) if (!bag.getItem(i).isDamageableItem()) return new Grip(i,false);
        return new Grip(-1,wide(bag.getSelected()));
    }

    private static boolean wideBreakSafe(Player player,BlockPos pos,Direction face) {
        Level level = player.level();
        // Hitting a side also takes the row below. At foot height that is the floor Baritone is about to walk on.
        if (face.getAxis().isHorizontal() && pos.getY()<=player.blockPosition().getY()) return false;
        for (var near : BlockPos.betweenClosed(pos.offset(-2,-2,-2),pos.offset(2,2,2))) {
            var state = level.getBlockState(near);
            if (!state.getFluidState().isEmpty()) return false;
            // Keep furnaces, chests and machines out of the 3 by 3.
            if (state.hasBlockEntity() || state.is(Blocks.CRAFTING_TABLE)) return false;
        }
        return true;
    }
}
