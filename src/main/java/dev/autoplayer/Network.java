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
    /** What a crafting CPU makes in the end, or null. */
    private static appeng.api.stacks.GenericStack job(ICraftingCPU cpu) {
        return cpu instanceof appeng.me.cluster.implementations.CraftingCPUCluster c && c.isBusy() ? c.craftingLogic.getFinalJobOutput() : null;
    }
    /** Kinds of goods that machines still owe to this CPU. */
    private static int waiting(ICraftingCPU cpu) {
        var keys=new HashSet<appeng.api.stacks.AEKey>();
        ((appeng.me.cluster.implementations.CraftingCPUCluster) cpu).craftingLogic.getAllWaitingFor(keys);
        return keys.size();
    }
    static Map<String,Object> run(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        var node=GridHelper.getExposedNode(p.serverLevel(),pos,side);
        check(node!=null,"No exposed AE2 node on this face");
        var grid=node.getGrid();
        var crafting=grid.getCraftingService();
        var energy=grid.getEnergyService();
        var storage=grid.getStorageService();
        var any=Wiring.key(c.block());  // Orders and questions may name a fluid.
        var source=IActionSource.ofPlayer(p);
        if (c.action().equals("ae_info")) {
            Map<String,Object> info=new LinkedHashMap<>();
            info.put("active",node.isActive());
            info.put("powered",energy.isNetworkPowered());
            info.put("storedAE",energy.getStoredPower());
            info.put("capacityAE",energy.getMaxStoredPower());
            info.put("channels",node.getUsedChannels());
            info.put("maxChannels",node.getMaxChannels());
            info.put("cpus",crafting.getCpus().stream().map(cpu -> {
                Map<String,Object> row=new LinkedHashMap<>(Map.of("busy",cpu.isBusy(),
                        "bytes",cpu.getAvailableStorage(),"coprocessors",cpu.getCoProcessors()));
                if (job(cpu)!=null) {
                    row.put("job",job(cpu).what().getId().toString());
                    row.put("waiting",waiting(cpu));
                }
                return row;
            }).toList());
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
            if (c.block().equals("minecraft:stone")) {  // Whoever only asks how things go: what machines work on, and what the jobs still have to make after that.
                Map<String,Long> asked=new LinkedHashMap<>(), open=new LinkedHashMap<>();
                var jobs=crafting.getCpus().stream().filter(cpu -> job(cpu)!=null && cpu instanceof appeng.me.cluster.implementations.CraftingCPUCluster)
                        .map(cpu -> ((appeng.me.cluster.implementations.CraftingCPUCluster) cpu).craftingLogic).toList();
                if (!jobs.isEmpty()) for (var key:crafting.getCraftables(k -> true)) {
                    long now=crafting.getRequestedAmount(key), later=0;
                    for (var logic:jobs) later+=logic.getPendingOutputs(key);
                    if (now>0 && asked.size()<500) asked.put(key.getId().toString(),now);
                    if (later>0 && open.size()<500) open.put(key.getId().toString(),later);
                }
                info.put("asked",asked);
                info.put("open",open);
            }
            info.put("item",c.block());
            info.put("stored",storage.getCachedInventory().get(any));
            info.put("craftable",crafting.isCraftable(any));
            info.put("requested",crafting.getRequestedAmount(any));
            return info;
        }
        check(node.isActive() && energy.isNetworkPowered(),"AE2 node inactive or unpowered");
        if (c.action().equals("ae_cancel") || c.action().equals("ae_abort")) {
            // Only a job that no machine works for. An abort takes also one that waits, for when a machine lost its goods. What it holds goes back into the network. It says what it still wanted to make.
            for (var cpu:crafting.getCpus()) {
                if (job(cpu)==null || !job(cpu).what().equals(any) || waiting(cpu)>0 && !c.action().equals("ae_abort")) continue;
                var logic=((appeng.me.cluster.implementations.CraftingCPUCluster) cpu).craftingLogic;
                var open=new LinkedHashMap<String,Object>();
                for (var key:crafting.getCraftables(k -> true))
                    if (logic.getPendingOutputs(key)>0 && open.size()<200) open.put(key.getId().toString(),logic.getPendingOutputs(key));
                cpu.cancelJob();
                return Map.of("item",c.block(),"canceled",true,"open",open);
            }
            throw new IllegalArgumentException("No idle job for this item");
        }
        if (c.action().equals("ae_request")) {
            check(crafting.isCraftable(any),"No AE2 pattern for this item");
            if (pending==null) {
                // Without a node AE2 finds no pattern at all and calls the product itself missing.
                var requester=new appeng.api.networking.crafting.ICraftingSimulationRequester() {
                    @Override public IActionSource getActionSource() { return source; }
                    @Override public appeng.api.networking.IGridNode getGridNode() { return node; }
                };
                pending=new Calculation(grid,crafting.beginCraftingCalculation(p.serverLevel(),requester,
                        any,c.count(),CalculationStrategy.REPORT_MISSING_ITEMS));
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
        var type=item(c.block());
        var key=AEItemKey.of(type);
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
