/*
 * NEVER BUILT WITH GRADLE AND NEVER RUN. The names of AE2 were checked with javac against the jars of pack 2.9.3
 * (AE2 rv3-beta-1104-GTNH). docs/gtnh-ae2-commands.md tells what was checked and what is a guess.
 */
package dev.autoplayer.forge;

import appeng.api.AEApi;
import appeng.api.config.Actionable;
import appeng.api.config.CraftingAllow;
import appeng.api.config.SecurityPermissions;
import appeng.api.networking.IGrid;
import appeng.api.networking.IGridConnection;
import appeng.api.networking.IGridHost;
import appeng.api.networking.IGridNode;
import appeng.api.networking.crafting.CraftingItemList;
import appeng.api.networking.crafting.ICraftingCPU;
import appeng.api.networking.crafting.ICraftingGrid;
import appeng.api.networking.crafting.ICraftingJob;
import appeng.api.networking.energy.IEnergyGrid;
import appeng.api.networking.security.IActionHost;
import appeng.api.networking.security.ISecurityGrid;
import appeng.api.networking.security.PlayerSource;
import appeng.api.networking.storage.IStorageGrid;
import appeng.api.storage.ICellInventory;
import appeng.api.storage.ICellInventoryHandler;
import appeng.api.storage.IMEInventoryHandler;
import appeng.api.storage.IMEMonitor;
import appeng.api.storage.data.AEStackTypeRegistry;
import appeng.api.storage.data.IAEFluidStack;
import appeng.api.storage.data.IAEItemStack;
import appeng.api.storage.data.IAEStack;
import appeng.api.storage.data.IAEStackType;
import appeng.api.storage.data.IItemList;
import appeng.crafting.MECraftingInventory;
import appeng.me.GridNode;
import appeng.me.cluster.implementations.CraftingCPUCluster;
import appeng.tile.storage.TileDrive;
import appeng.util.Platform;
import dev.autoplayer.core.Command;
import dev.autoplayer.core.GridJobs;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.IInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import net.minecraftforge.common.util.ForgeDirection;
import net.minecraftforge.fluids.Fluid;
import net.minecraftforge.fluids.FluidRegistry;
import net.minecraftforge.fluids.FluidStack;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Future;
import static dev.autoplayer.forge.Names.check;

/** Stock, orders and crafting CPUs of an AE2 network. Needs a reachable face with a node. Calculations never block a server tick. */
final class Network {
    private static final class Calculation {
        final IGrid grid;
        final UUID player;
        final String item;
        final int count;
        final Future<ICraftingJob> job;
        Calculation(IGrid grid,EntityPlayerMP p,Command c,Future<ICraftingJob> job) {
            this.grid = grid;
            this.player = p.getUniqueID();
            this.item = c.block;
            this.count = c.count;
            this.job = job;
        }
        boolean fits(EntityPlayerMP p,Command c) { return player.equals(p.getUniqueID()) && item.equals(c.block) && count==c.count; }
    }
    private static Calculation pending;
    static void cancel() {
        if (pending!=null) pending.job.cancel(true);
        pending = null;
    }

    /** An item, or a fluid written like fluid:water. AE2 keeps both in the same way here. */
    static IAEStack<?> key(String id) {
        if (!id.startsWith("fluid:")) return AEApi.instance().storage().createItemStack(Names.stack(id,1));
        Fluid fluid = FluidRegistry.getFluid(id.substring(6));
        check(fluid!=null,"Unknown fluid "+id);
        return AEApi.instance().storage().createFluidStack(new FluidStack(fluid,1));
    }
    static String name(IAEStack<?> stack) {
        if (stack instanceof IAEItemStack) return Names.of(((IAEItemStack) stack).getItemStack());
        if (stack instanceof IAEFluidStack) return Names.of(((IAEFluidStack) stack).getFluidStack());
        return "other:"+stack.getUnlocalizedName();  // Essentia and what other add-ons bring.
    }
    @SuppressWarnings({"unchecked","rawtypes"})
    static long stored(IGrid grid,IAEStack<?> what) {
        IMEMonitor monitor = ((IStorageGrid) grid.getCache(IStorageGrid.class)).getMEMonitor(what.getStackType());
        if (monitor==null) return 0;
        IAEStack<?> found = (IAEStack<?>) monitor.getStorageList().findPrecise(what);
        return found==null ? 0 : found.getStackSize();
    }
    static boolean craftable(IGrid grid,IAEStack<?> what) {
        ICraftingGrid crafting = grid.getCache(ICraftingGrid.class);
        return crafting.getCraftingMultiPatterns().containsKey(what) || crafting.canEmitFor(what);
    }
    static void allowed(IGrid grid,EntityPlayerMP p,SecurityPermissions what) {
        check(((ISecurityGrid) grid.getCache(ISecurityGrid.class)).hasPermission(p,what),"The security terminal does not allow this player to "+what.name().toLowerCase(java.util.Locale.ROOT));
    }

    /** What a crafting CPU makes in the end, or null. */
    private static IAEStack<?> job(ICraftingCPU cpu) { return cpu.isBusy() && cpu instanceof CraftingCPUCluster ? cpu.getFinalMultiOutput() : null; }
    private static Map<String,Object> goods(ICraftingCPU cpu,CraftingItemList kind,int most) {
        IItemList<IAEStack<?>> list = AEApi.instance().storage().createAEStackList();
        ((CraftingCPUCluster) cpu).getModernListOfItem(list,kind);
        Map<String,Object> all = new LinkedHashMap<>();
        for (IAEStack<?> s : list) GridJobs.add(all,name(s),s.getStackSize(),most);
        return all;
    }
    /** Kinds of goods that machines still owe to this CPU. */
    private static int waiting(ICraftingCPU cpu) { return goods(cpu,CraftingItemList.ACTIVE,Integer.MAX_VALUE).size(); }

    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"The place must be visible and within reach");
        TileEntity te = p.worldObj.getTileEntity(c.x,c.y,c.z);
        IGridNode node = te instanceof IGridHost ? ((IGridHost) te).getGridNode(Workshop.side(c.side)) : null;
        check(node!=null && node.getGrid()!=null,"No exposed AE2 node on this face");
        IGrid grid = node.getGrid();
        IAEStack<?> any = key(c.block);  // Orders and questions may name a fluid.
        if (c.action.equals("ae_info")) return info(grid,node,any,c);
        IEnergyGrid energy = grid.getCache(IEnergyGrid.class);
        check(node.isActive() && energy.isNetworkPowered(),"AE2 node inactive or unpowered");
        switch (c.action) {
            case "ae_cancel": return cancel(grid,p,any,c);
            case "ae_request": return request(grid,p,source(node,p),any,c);
            case "ae_store": case "ae_take": return move(grid,energy,p,source(node,p),any,c);
            default: throw new IllegalArgumentException("Invalid AE2 action");
        }
    }

    /** The player, at this device. */
    private static PlayerSource source(IGridNode node,EntityPlayerMP p) {
        return new PlayerSource(p,node.getMachine() instanceof IActionHost ? (IActionHost) node.getMachine() : null);
    }

    private static Map<String,Object> info(IGrid grid,IGridNode node,IAEStack<?> any,Command c) {
        IEnergyGrid energy = grid.getCache(IEnergyGrid.class);
        Map<String,Object> info = GridJobs.row("active",node.isActive(),"powered",energy.isNetworkPowered(),"storedAE",energy.getStoredPower(),"capacityAE",energy.getMaxStoredPower());
        info.put("channels",node instanceof GridNode ? ((GridNode) node).getUsedChannels() : 0);
        info.put("maxChannels",node instanceof GridNode ? ((GridNode) node).getMaxChannels() : 0);
        info.put("gridChannels",channels(grid));  // New here: all that leaves the controller.
        List<Object> cpus = new ArrayList<>();
        long requested = 0;
        for (ICraftingCPU cpu : ((ICraftingGrid) grid.getCache(ICraftingGrid.class)).getCpus()) {
            Map<String,Object> row = GridJobs.row("busy",cpu.isBusy(),"bytes",cpu.getAvailableStorage(),"coprocessors",cpu.getCoProcessors());
            if (job(cpu)!=null) {
                row.put("job",name(job(cpu)));
                row.put("waiting",waiting(cpu));
                if (cpu.isSuspended()) row.put("paused",true);  // New here: a person has paused it.
                CraftingCPUCluster cluster = (CraftingCPUCluster) cpu;
                requested = GridJobs.plus(requested,GridJobs.plus(cluster.getStackAmount(any,CraftingItemList.ACTIVE),cluster.getStackAmount(any,CraftingItemList.PENDING)));
            }
            cpus.add(row);
        }
        info.put("cpus",cpus);
        long[] room = room(grid);
        info.put("usedBytes",room[0]);
        info.put("totalBytes",room[1]);
        info.put("usedTypes",room[2]);
        info.put("totalTypes",room[3]);
        info.put("item",c.block);
        info.put("stored",stored(grid,any));
        info.put("craftable",craftable(grid,any));
        info.put("requested",requested);
        return info;
    }
    /** By name, because the class cannot be compiled against without the interfaces of RotaryCraft. The creative one is another class. */
    private static boolean controller(IGridNode node) { return node.getMachine().getClass().getSimpleName().matches("Tile(Creative(Energy)?)?Controller"); }
    private static int channels(IGrid grid) {
        List<Integer> faces = new ArrayList<>();
        for (IGridNode node : grid.getNodes()) if (controller(node)) for (IGridConnection line : node.getConnections())
            if (!controller(line.getOtherSide(node))) faces.add(line.getUsedChannels());
        return GridJobs.channels(faces);
    }
    /** Cells in drives, for items, fluids and everything else. */
    private static long[] room(IGrid grid) {
        List<long[]> cells = new ArrayList<>();
        for (IGridNode node : grid.getMachines(TileDrive.class)) {
            IInventory slots = ((TileDrive) node.getMachine()).getInternalInventory();
            for (int i=0;i<slots.getSizeInventory();i++) {
                ICellInventory<?> cell = cell(slots.getStackInSlot(i));
                if (cell!=null) cells.add(new long[]{cell.getUsedBytes(),cell.getTotalBytes(),cell.getStoredItemTypes(),cell.getTotalItemTypes()});
            }
        }
        return GridJobs.room(cells);
    }
    /** For the census. Whether this network keeps goods, in cells or in what a storage bus looks at. */
    static boolean drives(IGrid grid) { return !grid.getMachines(TileDrive.class).isEmpty() || !grid.getMachines(appeng.parts.misc.PartStorageBus.class).isEmpty(); }
    /** Chunks of this world with a drive or a storage bus, always in the same order. */
    static List<int[]> stores(IGrid grid,net.minecraft.world.World world) {
        java.util.TreeMap<String,int[]> all = new java.util.TreeMap<>();
        List<IGridNode> nodes = new ArrayList<>();
        for (IGridNode n : grid.getMachines(TileDrive.class)) nodes.add(n);
        for (IGridNode n : grid.getMachines(appeng.parts.misc.PartStorageBus.class)) nodes.add(n);
        for (IGridNode n : nodes) {
            appeng.api.util.DimensionalCoord at = n.getGridBlock().getLocation();
            if (at.getWorld()==world) all.put((at.x>>4)+"/"+(at.z>>4),new int[]{at.x>>4,at.z>>4});
        }
        return new ArrayList<>(all.values());
    }
    /** Everything in it, of all kinds. The list is a copy, so it can be read over many ticks. */
    static List<IAEStack<?>> goods(IGrid grid) {
        List<IAEStack<?>> all = new ArrayList<>();
        for (IAEStackType<?> type : AEStackTypeRegistry.getAllTypes()) {
            IMEMonitor<?> monitor = ((IStorageGrid) grid.getCache(IStorageGrid.class)).getMEMonitor(type);
            if (monitor!=null) for (Object s : monitor.getStorageList()) all.add((IAEStack<?>) s);
        }
        return all;
    }
    /** Room in the cells for items alone. */
    static long[] shelves(IGrid grid) {
        List<long[]> cells = new ArrayList<>();
        IAEStackType<?> items = key("minecraft:stone:0").getStackType();
        for (IGridNode node : grid.getMachines(TileDrive.class)) {
            IInventory slots = ((TileDrive) node.getMachine()).getInternalInventory();
            for (int i=0;i<slots.getSizeInventory();i++) {
                if (slots.getStackInSlot(i)==null) continue;
                IMEInventoryHandler<?> found = AEApi.instance().registries().cell().getCellInventory(slots.getStackInSlot(i),null,items);
                ICellInventory<?> cell = found instanceof ICellInventoryHandler ? ((ICellInventoryHandler<?>) found).getCellInv() : null;
                if (cell!=null) cells.add(new long[]{cell.getUsedBytes(),cell.getTotalBytes(),cell.getStoredItemTypes(),cell.getTotalItemTypes()});
            }
        }
        return GridJobs.room(cells);
    }
    private static ICellInventory<?> cell(ItemStack stack) {
        if (stack==null) return null;
        for (IAEStackType<?> type : AEStackTypeRegistry.getAllTypes()) {
            IMEInventoryHandler<?> found = AEApi.instance().registries().cell().getCellInventory(stack,null,type);
            if (found instanceof ICellInventoryHandler && ((ICellInventoryHandler<?>) found).getCellInv()!=null) return ((ICellInventoryHandler<?>) found).getCellInv();
        }
        return null;
    }

    /** Only a job that no machine works for. What it holds goes back into the network. It says what it still wanted to make. */
    private static Map<String,Object> cancel(IGrid grid,EntityPlayerMP p,IAEStack<?> any,Command c) {
        allowed(grid,p,SecurityPermissions.CRAFT);
        for (ICraftingCPU cpu : ((ICraftingGrid) grid.getCache(ICraftingGrid.class)).getCpus()) {
            if (job(cpu)==null || !job(cpu).equals(any) || !GridJobs.idle(cpu.isBusy(),waiting(cpu),cpu.isSuspended())) continue;
            Map<String,Object> open = goods(cpu,CraftingItemList.PENDING,GridJobs.OPEN);
            ((CraftingCPUCluster) cpu).cancel();
            return GridJobs.row("item",c.block,"canceled",true,"open",open);
        }
        throw new IllegalArgumentException("No idle job for this item");
    }

    /** Null while AE2 calculates. The host asks again in the next tick. */
    private static Map<String,Object> request(IGrid grid,EntityPlayerMP p,PlayerSource source,IAEStack<?> any,Command c) {
        allowed(grid,p,SecurityPermissions.CRAFT);
        if (pending!=null && !pending.fits(p,c)) cancel();  // Left over from an order that was given up.
        check(craftable(grid,any),"No AE2 pattern for this item");
        ICraftingGrid crafting = grid.getCache(ICraftingGrid.class);
        if (pending==null) {
            any.setStackSize(c.count);
            pending = new Calculation(grid,p,c,crafting.beginCraftingJob(p.worldObj,grid,source,any,null));
            return null;
        }
        if (pending.grid!=grid) { cancel(); throw new IllegalArgumentException("Grid changed while calculating"); }
        if (!pending.job.isDone()) return null;
        ICraftingJob<?> job;
        try { job = pending.job.get(); }
        catch (Exception e) { throw new IllegalArgumentException("AE2 calculation failed"); }
        finally { pending = null; }
        check(job!=null,"AE2 calculation failed");
        if (job.isSimulation()) return GridJobs.row("submitted",false,"missing",missing(job,source));
        // Null is a no without a reason. A running job for the same product takes the order in, so ask before.
        List<GridJobs.Cpu> cpus = new ArrayList<>();
        for (ICraftingCPU cpu : crafting.getCpus()) if (cpu.getCraftingAllowMode()!=CraftingAllow.ONLY_NONPLAYER)
            cpus.add(new GridJobs.Cpu(cpu.isBusy(),job(cpu)!=null && job(cpu).equals(any) && cpu.isCraftingLinkStandalone(),cpu.getAvailableStorage(),cpu.getUsedStorage()));
        check(crafting.submitJob(job,null,null,false,source)!=null,"AE2 refused job "+GridJobs.refusal(cpus,job.getByteTotal()));
        return GridJobs.row("submitted",true,"item",c.block,"count",c.count,"bytes",job.getByteTotal());
    }
    /** The same sum as in the screen that confirms an order: what the plan takes, less what was there. */
    @SuppressWarnings({"unchecked","rawtypes"})
    private static List<Object> missing(ICraftingJob<?> job,PlayerSource source) {
        IItemList<IAEStack<?>> plan = AEApi.instance().storage().createAEStackList();
        job.populatePlan(plan);
        MECraftingInventory start = job.getStorageAtBeginning();
        Map<String,Object> all = new LinkedHashMap<>();
        for (IAEStack<?> s : plan) {
            IAEStack there = start==null ? null : start.extractItems((IAEStack) s.copy(),Actionable.SIMULATE,source);
            GridJobs.add(all,name(s),GridJobs.missing(s.getStackSize(),there==null ? 0 : there.getStackSize()),GridJobs.MISSING);
        }
        List<Object> rows = new ArrayList<>();
        for (Map.Entry<String,Object> e : all.entrySet()) rows.add(GridJobs.row("id",e.getKey(),"count",e.getValue()));
        return rows;
    }

    private static Map<String,Object> move(IGrid grid,IEnergyGrid energy,EntityPlayerMP p,PlayerSource source,IAEStack<?> any,Command c) {
        check(any instanceof IAEItemStack,"Only items go through the bag");
        IMEMonitor<IAEItemStack> store = ((IStorageGrid) grid.getCache(IStorageGrid.class)).getItemInventory();
        long moved;
        if (c.action.equals("ae_store")) {
            int slot = Workshop.find(p,c.block);
            ItemStack stack = p.inventory.mainInventory[slot];
            check(!stack.hasTagCompound(),"Tagged items require an exact AE2 key");
            IAEItemStack part = AEApi.instance().storage().createItemStack(stack);
            int most = Math.min(stack.stackSize,c.count);
            part.setStackSize(most);
            IAEItemStack left = Platform.poweredInsert(energy,store,part,source);
            moved = most-(left==null ? 0 : left.getStackSize());
            p.inventory.decrStackSize(slot,(int) moved);
        } else {
            check(p.inventory.getFirstEmptyStack()>=0,"Need inventory space");
            IAEItemStack part = (IAEItemStack) any;
            part.setStackSize(Math.min(c.count,part.getItemStack().getMaxStackSize()));
            IAEItemStack got = Platform.poweredExtraction(energy,store,part,source);
            moved = got==null ? 0 : got.getStackSize();
            if (moved>0) Wiring.give(p,got.getItemStack());
        }
        check(moved>0,"ME transfer refused");
        return GridJobs.row("moved",moved,"item",c.block,"operation",c.action);
    }
}
