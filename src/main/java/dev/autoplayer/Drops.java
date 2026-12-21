package dev.autoplayer;

import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraftforge.registries.ForgeRegistries;

import java.util.Comparator;
import java.util.Map;
import java.util.Queue;
import java.util.TreeMap;
import java.util.concurrent.ConcurrentLinkedQueue;

/** Follow spawned item entities near this job's breaks. Confirm gains from the bag. */
final class Drops {
    private final Queue<BlockPos> locations = new ConcurrentLinkedQueue<>();
    private final Map<String,Integer> before;

    Drops(LocalPlayer player) { before = counts(player); }
    // Integrated server thread. Only immutable positions cross to the client.
    void record(BlockPos pos) { locations.add(pos.immutable()); }

    BlockPos nearest(LocalPlayer player) {
        var drops = player.level().getEntitiesOfClass(ItemEntity.class,player.getBoundingBox().inflate(8),
                item -> item.isAlive() && player.distanceToSqr(item) <= 64 &&
                        locations.stream().anyMatch(p -> p.closerToCenterThan(item.position(),2.5)));
        return drops.stream().min(Comparator.comparingDouble(player::distanceToSqr))
                .map(ItemEntity::blockPosition).orElse(null);
    }

    String report(LocalPlayer player) {
        var after = counts(player);
        before.forEach((id,count) -> after.merge(id,-count,Integer::sum));
        after.values().removeIf(n -> n <= 0);
        if (after.isEmpty()) return "No inventory gain confirmed";
        return "Inventory gained " + String.join(", ",after.entrySet().stream()
                .map(e -> e.getValue()+" × "+e.getKey()).toList());
    }

    private static Map<String,Integer> counts(LocalPlayer player) {
        Map<String,Integer> result = new TreeMap<>();
        var inventory = player.getInventory();
        for (int slot=0; slot<inventory.getContainerSize(); slot++) {
            var stack = inventory.getItem(slot);
            if (!stack.isEmpty()) result.merge(String.valueOf(ForgeRegistries.ITEMS.getKey(stack.getItem())),
                    stack.getCount(), Integer::sum);
        }
        return result;
    }
}
