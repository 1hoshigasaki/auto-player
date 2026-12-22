package dev.autoplayer;

import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.tags.ItemTags;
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
    private final boolean rubble;

    /** Wide breaks leave a lot of cobblestone. Only chase it when it is what the job is for. */
    Drops(LocalPlayer player,boolean rubble) {
        before = counts(player);
        this.rubble = rubble;
    }
    // Integrated server thread. Only immutable positions cross to the client.
    void record(BlockPos pos) { locations.add(pos.immutable()); }

    BlockPos nearest(LocalPlayer player) {
        var drops = player.level().getEntitiesOfClass(ItemEntity.class,player.getBoundingBox().inflate(12),
                item -> item.isAlive() && player.distanceToSqr(item) <= 144 &&
                        (rubble || !item.getItem().is(ItemTags.STONE_CRAFTING_MATERIALS)) &&
                        locations.stream().anyMatch(p -> under(p,item)));
        return drops.stream().min(Comparator.comparingDouble(player::distanceToSqr))
                .map(ItemEntity::blockPosition).orElse(null);
    }

    /** A felled tree drops its top logs from far above, so look below a break as well as around it. */
    private static boolean under(BlockPos broken,ItemEntity item) {
        double x = broken.getX()+.5-item.getX(), z = broken.getZ()+.5-item.getZ(), fell = broken.getY()+.5-item.getY();
        return x*x+z*z<=6.25 && fell>=-2.5 && fell<=(broken.getY()>item.getY() ? 24 : 2.5);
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
