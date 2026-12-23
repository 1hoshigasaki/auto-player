package dev.autoplayer;

import appeng.api.networking.*;
import appeng.api.networking.crafting.*;
import appeng.api.networking.security.IActionSource;
import appeng.api.stacks.AEItemKey;
import appeng.api.storage.StorageHelper;
import net.minecraft.core.*;
import net.minecraft.server.level.ServerPlayer;
import java.util.*;
import java.util.concurrent.Future;
import static dev.autoplayer.Workshop.*;

/** AE2 actions require a reachable, active exposed grid node. Calculations never block a server tick. */
final class Network {
    private record Calculation(IGrid grid, Future<ICraftingPlan> plan) {}
    private static Calculation pending;
    static void cancel() {
        if (pending!=null) pending.plan.cancel(false);
        pending=null;
    }
    static Map<String,Object> run(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        var node=GridHelper.getExposedNode(p.serverLevel(),pos,side);
        check(node!=null,"No exposed AE2 node on this face");
        var grid=node.getGrid();
        var crafting=grid.getCraftingService();
        var energy=grid.getEnergyService();
        var storage=grid.getStorageService();
        var type=item(c.block());
        var key=AEItemKey.of(type);
        var source=IActionSource.ofPlayer(p);
        if (c.action().equals("ae_info")) {
            Map<String,Object> info=new LinkedHashMap<>();
            info.put("active",node.isActive());
            info.put("powered",energy.isNetworkPowered());
            info.put("storedAE",energy.getStoredPower());
            info.put("capacityAE",energy.getMaxStoredPower());
            info.put("channels",node.getUsedChannels());
            info.put("maxChannels",node.getMaxChannels());
            info.put("cpus",crafting.getCpus().stream().map(cpu -> Map.of("busy",cpu.isBusy(),
                    "bytes",cpu.getAvailableStorage(),"coprocessors",cpu.getCoProcessors())).toList());
            long[] room = new long[4];
            for (var drive : grid.getMachines(appeng.blockentity.storage.DriveBlockEntity.class))
                for (var stack : drive.getInternalInventory())
                    if (appeng.api.storage.StorageCells.getCellInventory(stack,null) instanceof appeng.me.cells.BasicCellInventory cell) {
                        room[0] += cell.getUsedBytes();
                        room[1] += cell.getTotalBytes();
                        room[2] += cell.getStoredItemTypes();
                        room[3] += cell.getTotalItemTypes();
                    }
            info.put("usedBytes",room[0]);
            info.put("totalBytes",room[1]);
            info.put("usedTypes",room[2]);
            info.put("totalTypes",room[3]);
            info.put("item",c.block());
            info.put("stored",storage.getCachedInventory().get(key));
            info.put("craftable",crafting.isCraftable(key));
            info.put("requested",crafting.getRequestedAmount(key));
            return info;
        }
        check(node.isActive() && energy.isNetworkPowered(),"AE2 node inactive or unpowered");
        if (c.action().equals("ae_request")) {
            check(crafting.isCraftable(key),"No AE2 pattern for this item");
            if (pending==null) {
                pending=new Calculation(grid,crafting.beginCraftingCalculation(p.serverLevel(),() -> source,
                        key,c.count(),CalculationStrategy.REPORT_MISSING_ITEMS));
                return null;
            }
            check(pending.grid==grid,"Grid changed while calculating");
            if (!pending.plan.isDone()) return null;
            ICraftingPlan plan;
            try { plan=pending.plan.get(); }
            catch (Exception e) { throw new IllegalArgumentException("AE2 calculation failed"); }
            pending=null;
            if (plan.simulation()) {
                var missing=new ArrayList<Object>();
                for (var e:plan.missingItems()) if (missing.size()<64)
                    missing.add(Map.of("id",e.getKey().getId().toString(),"count",e.getLongValue()));
                return Map.of("submitted",false,"missing",missing);
            }
            var result=crafting.submitJob(plan,null,null,false,source);
            check(result.successful(),"AE2 refused job "+result.errorCode());
            return Map.of("submitted",true,"item",c.block(),"count",c.count(),"bytes",plan.bytes());
        }
        long moved;
        if (c.action().equals("ae_store")) {
            var stack=p.getInventory().getItem(find(p,type));
            check(!stack.hasTag(),"Tagged items require an exact AE2 key");
            moved=StorageHelper.poweredInsert(energy,storage.getInventory(),key,Math.min(stack.getCount(),c.count()),source);
            stack.shrink((int)moved);
        } else {
            check(c.action().equals("ae_take"),"Invalid AE2 action");
            check(p.getInventory().getFreeSlot()>=0,"Need inventory space");
            moved=StorageHelper.poweredExtraction(energy,storage.getInventory(),key,Math.min(c.count(),key.getMaxStackSize()),source);
            if (moved>0) p.getInventory().placeItemBackInInventory(key.toStack((int)moved));
        }
        check(moved>0,"ME transfer refused");
        return Map.of("moved",moved,"item",c.block(),"operation",c.action());
    }
}
