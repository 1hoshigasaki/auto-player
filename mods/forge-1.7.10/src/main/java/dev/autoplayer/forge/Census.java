/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import appeng.api.networking.IGrid;
import appeng.api.networking.IGridHost;
import appeng.api.networking.IGridNode;
import appeng.api.networking.energy.IEnergyGrid;
import appeng.api.storage.data.IAEFluidStack;
import appeng.api.storage.data.IAEItemStack;
import appeng.api.storage.data.IAEStack;
import com.jaquadro.minecraft.storagedrawers.api.storage.IDrawer;
import com.jaquadro.minecraft.storagedrawers.api.storage.IDrawerGroup;
import cpw.mods.fml.common.Loader;
import dev.autoplayer.core.Command;
import dev.autoplayer.core.GridJobs;
import dev.autoplayer.core.Tally;
import gregtech.api.enums.GTValues;
import gregtech.api.enums.HeatingCoilLevel;
import gregtech.api.interfaces.metatileentity.IMetaTileEntity;
import gregtech.api.interfaces.tileentity.IGregTechTileEntity;
import gregtech.api.metatileentity.MetaPipeEntity;
import gregtech.api.metatileentity.implementations.MTEBasicBatteryBuffer;
import gregtech.api.metatileentity.implementations.MTEBasicGenerator;
import gregtech.api.metatileentity.implementations.MTEBasicMachine;
import gregtech.api.metatileentity.implementations.MTEExtendedPowerMultiBlockBase;
import gregtech.api.metatileentity.implementations.MTEHatch;
import gregtech.api.metatileentity.implementations.MTEMultiBlockBase;
import gregtech.api.util.shutdown.ShutDownReasonRegistry;
import gregtech.common.tileentities.machines.multi.MTEBrickedBlastFurnace;
import gregtech.common.tileentities.machines.multi.MTEDrillerBase;
import gregtech.common.tileentities.storage.MTEDigitalChestBase;
import gregtech.common.tileentities.storage.MTEDigitalTankBase;
import ic2.api.reactor.IReactor;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.IInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.tileentity.TileEntityChest;
import net.minecraft.world.World;
import net.minecraftforge.common.util.ForgeDirection;
import net.minecraftforge.fluids.FluidStack;
import java.lang.reflect.Field;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Deque;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

/** Counts what stands in the loaded chunks around a place: machines, power, tanks and storage. It only reads, loads no chunk, and takes 2 ms of a tick at most. */
final class Census {
    private static final long BUDGET = 2_000_000L;
    private static final boolean AE = Loader.isModLoaded("appliedenergistics2"), DRAWERS = Loader.isModLoaded("StorageDrawers");
    private static final Deque<Census> LINE = new ArrayDeque<>();
    private static final Map<Class<?>,Field> COILS = new HashMap<>();

    private final EntityPlayerMP player;
    private final World world;
    private final int x, z, range;
    private final long asked = System.currentTimeMillis();
    private final Deque<int[]> chunks = new ArrayDeque<>();
    private final Deque<TileEntity> tiles = new ArrayDeque<>();
    private final Map<String,String> names = new HashMap<>();
    private final Tally tally = new Tally();
    /** Networks, each with the chunk of the first device that was found. Object, so that the class loads without AE2. */
    private final Map<Object,int[]> grids = new IdentityHashMap<>();
    private Iterator<?> goods;
    private int ticks;

    private Census(EntityPlayerMP p,Command c) {
        player = p;
        world = p.worldObj;
        x = c.placed ? c.x : (int) Math.floor(p.posX);
        z = c.placed ? c.z : (int) Math.floor(p.posZ);
        range = c.count;
        chunks.addAll(Tally.chunks(x,z,range));
    }
    /** Server thread, like everything here. */
    static void ask(EntityPlayerMP p,Command c,int dimension) {
        String no = !c.sound() ? "Unknown command" : p.dimension!=dimension ? "The dimension changed" : LINE.size()>=8 ? "Too many at once" : null;
        if (no!=null) answer(p,GridJobs.row("time",System.currentTimeMillis(),"ok",false,"error",no));
        else LINE.add(new Census(p,c));
    }
    static void clear() { LINE.clear(); }
    static void tick() {
        Census now = LINE.peek();
        if (now==null) return;
        now.ticks++;
        for (long end = System.nanoTime()+BUDGET;now.step();) if (System.nanoTime()>=end) return;
        LINE.poll();
        Map<String,Object> data = GridJobs.row("at",new int[]{now.x,now.z},"range",now.range,"dimension",now.world.provider.dimensionId,"ticks",now.ticks);
        data.putAll(now.tally.report());
        answer(now.player,GridJobs.row("time",now.asked,"ok",true,"data",data));
    }
    private static void answer(EntityPlayerMP p,Map<String,Object> row) { if (Host.trusted(p)) Wire.toBot(p,"census",row); }

    /** One small piece of the work. False when all is done. */
    private boolean step() {
        TileEntity te = tiles.poll();
        if (te!=null) {
            try { if (!te.isInvalid()) look(te); }
            catch (RuntimeException | LinkageError odd) { tally.failed(te.getClass().getName()); }  // The rest still counts.
            return true;
        }
        int[] c = chunks.poll();
        if (c!=null) {
            tally.open(c[0],c[1]);
            if (!world.getChunkProvider().chunkExists(c[0],c[1])) tally.dark();
            else for (Object there : world.getChunkFromChunkCoords(c[0],c[1]).chunkTileEntityMap.values()) tiles.add((TileEntity) there);
            return true;
        }
        if (goods==null) {
            goods = Collections.emptyIterator();
            try { if (!grids.isEmpty()) goods = Net.open(grids,world,tally); }
            catch (RuntimeException | LinkageError odd) { tally.failed("AE2 network"); }
            return true;
        }
        if (!goods.hasNext()) return false;
        try { Net.add(this,goods.next()); }
        catch (RuntimeException | LinkageError odd) { tally.failed("AE2 stack"); }
        return true;
    }

    private void look(TileEntity te) {
        if (te instanceof IGregTechTileEntity) { gregtech((IGregTechTileEntity) te,te); return; }
        if (AE) Net.found(grids,te);
        if (te instanceof TileEntityChest || te.getClass().getName().startsWith("cpw.mods.ironchest.TileEntity") && te instanceof IInventory) {
            IInventory box = (IInventory) te;
            int free = 0;
            for (int i=0;i<box.getSizeInventory();i++) {
                ItemStack s = box.getStackInSlot(i);
                if (s==null || s.getItem()==null) free++;
                else item(s,s.stackSize,false);
            }
            tally.slots(free,box.getSizeInventory());
        } else if (te instanceof IReactor) {
            IReactor r = (IReactor) te;
            tally.reactor(GridJobs.row("at",at(te),"heat",r.getHeat(),"most",r.getMaxHeat(),"on",r.produceEnergy()));
            long eu = Math.round(r.getReactorEUEnergyOutput());
            if (r.produceEnergy()) tally.plant(eu,eu,true);
        } else if (DRAWERS) Drawers.count(this,te);
    }
    private static int[] at(TileEntity te) { return new int[]{te.xCoord,te.yCoord,te.zCoord}; }

    private void gregtech(IGregTechTileEntity base,TileEntity te) {
        IMetaTileEntity m = base.getMetaTileEntity();
        if (m==null || m instanceof MetaPipeEntity) return;  // Cables and pipes. There are thousands.
        String id = "gregtech:gt.blockmachines:"+base.getMetaTileID();
        if (m instanceof MTEMultiBlockBase) {
            MTEMultiBlockBase multi = (MTEMultiBlockBase) m;
            // Just loaded. It looks at its walls within 100 ticks, and until then it says no.
            if (!multi.mMachine && multi.mStartUpCheck>0) { tally.dark(); return; }
            if (multi.mMachine) tally.block(id);
            multi(id,base,te,multi);
            return;
        }
        if (m instanceof MTEBrickedBlastFurnace) {
            MTEBrickedBlastFurnace brick = (MTEBrickedBlastFurnace) m;
            if (brick.mMachine) tally.block(id);
            tally.machine(GridJobs.row("id",id,"kind","MTEBrickedBlastFurnace","at",at(te),"formed",brick.mMachine,"busy",brick.mMaxProgresstime>0,"makes",makes(brick.mOutputItems,(FluidStack) null)));
            return;
        }
        tally.block(id);
        if (m instanceof MTEBasicMachine) {
            MTEBasicMachine one = (MTEBasicMachine) m;
            tally.drawn(base.getAverageElectricInput());
            Map<String,Object> row = GridJobs.row("id",id,"kind",m.getMetaName().replaceAll("\\.tier\\.[0-9]+$",""),"at",at(te),"on",base.isAllowedToWork(),
                    "busy",one.mMaxProgresstime>0,"volts",GTValues.V[one.mTier],"makes",makes(one.mOutputItems,one.mOutputFluid));
            if (one.mStuttering) row.put("low",true);
            tally.machine(row);
        } else if (m instanceof MTEBasicGenerator) {
            MTEBasicGenerator g = (MTEBasicGenerator) m;
            tally.plant(g.maxEUOutput()*g.maxAmperesOut(),base.getAverageElectricOutput(),Tally.able(base.isActive(),base.getStoredEU(),g.maxEUStore()));
            if (g.mFluid!=null && g.mFluid.amount>0) tally.tank(fluid(g.mFluid),g.mFluid.amount,g.getCapacity());
            Map<String,Object> row = GridJobs.row("id",id,"kind","generator","at",at(te),"on",base.isAllowedToWork(),"busy",base.isActive(),"volts",g.maxEUOutput());
            if (g.mFluid!=null) row.put("burns",fluid(g.mFluid));
            tally.machine(row);
        } else if (m instanceof MTEBasicBatteryBuffer) {
            long[] has = ((MTEBasicBatteryBuffer) m).getStoredEnergy();
            tally.battery(has[0],has[1]);
        } else if (m instanceof MTEDigitalTankBase) {
            MTEDigitalTankBase tank = (MTEDigitalTankBase) m;
            if (tank.mFluid==null || tank.mFluid.amount<=0) return;
            tally.tank(fluid(tank.mFluid),tank.mFluid.amount,tank.getRealCapacity());
            tally.chest(fluid(tank.mFluid),tank.mFluid.amount);
        } else if (m instanceof MTEDigitalChestBase) {
            MTEDigitalChestBase chest = (MTEDigitalChestBase) m;
            if (chest.getStoredItemType()!=null) item(chest.getStoredItemType(),chest.getTrueItemCount(),false);
        } else if (m instanceof MTEHatch && ((MTEHatch) m).isEnetInput()) tally.drawn(base.getAverageElectricInput());
    }
    private void multi(String id,IGregTechTileEntity base,TileEntity te,MTEMultiBlockBase m) {
        boolean busy = m.mMaxProgresstime>0;
        Map<String,Object> row = GridJobs.row("id",id,"kind",m.getClass().getSimpleName(),"at",at(te),"formed",m.mMachine,"on",base.isAllowedToWork(),"busy",busy,
                "runs",m.recipesDone,"makes",makes(m.mOutputItems,m.mOutputFluids));
        List<Object> volts = new ArrayList<>();
        for (MTEHatch h : m.getExoticAndNormalEnergyHatchList()) if (h!=null) volts.add(h.maxEUInput());
        if (!volts.isEmpty()) row.put("hatches",volts);
        HeatingCoilLevel coil = coil(m);
        if (coil!=null && coil!=HeatingCoilLevel.None) row.put("coil",coil.getHeat());
        if (base.wasShutdown() && base.getLastShutDownReason()!=null && ShutDownReasonRegistry.POWER_LOSS.getKey().equals(base.getLastShutDownReason().getKey())) row.put("low",true);
        if (m instanceof MTEDrillerBase && "GT5U.gui.text.drill_exhausted".equals(((MTEDrillerBase) m).getShutdownReason())) row.put("empty",true);
        if (!m.mDynamoHatches.isEmpty() || !m.getExoticDynamoHatches().isEmpty()) {
            long eu = m instanceof MTEExtendedPowerMultiBlockBase ? ((MTEExtendedPowerMultiBlockBase<?>) m).lEUt : m.mEUt;
            long now = busy && eu>0 ? eu*m.mEfficiency/10000 : 0;
            tally.plant(now,now,busy);
            row.put("eu",now);
        }
        tally.machine(row);
    }
    /** Each multiblock keeps its coil in a field of its own name. */
    private static HeatingCoilLevel coil(MTEMultiBlockBase m) {
        if (!COILS.containsKey(m.getClass())) {
            Field found = null;
            for (Class<?> c = m.getClass();c!=null && found==null;c = c.getSuperclass()) for (Field f : c.getDeclaredFields())
                if (f.getType()==HeatingCoilLevel.class && !java.lang.reflect.Modifier.isStatic(f.getModifiers())) { f.setAccessible(true); found = f; break; }
            COILS.put(m.getClass(),found);
        }
        try { return COILS.get(m.getClass())==null ? null : (HeatingCoilLevel) COILS.get(m.getClass()).get(m); }
        catch (IllegalAccessException e) { return null; }
    }
    private List<String> makes(ItemStack[] items,FluidStack... fluids) {
        List<String> all = new ArrayList<>();
        if (items!=null) for (ItemStack s : items) if (s!=null && s.getItem()!=null) all.add(name(s));
        if (fluids!=null) for (FluidStack f : fluids) if (f!=null) all.add(fluid(f));
        return all;
    }

    /** The name in the game, which run.py turns into the names of lines.json. Whatever a player has renamed goes by its number. */
    private String name(ItemStack s) {
        if (s.hasTagCompound()) return s.hasDisplayName() ? Names.of(s) : Names.shown(s);
        return names.computeIfAbsent(Names.of(s),k -> Names.shown(s));
    }
    private static String fluid(FluidStack f) { return f.getLocalizedName().replaceAll("(?i)\u00a7[0-9A-FK-OR]",""); }
    private void item(ItemStack s,long count,boolean network) {
        if (network) tally.stored(name(s),count);
        else tally.chest(name(s),count);
        if (s.hasTagCompound() && "cropsnh:genericSeed".equals(Names.plain(Names.of(s)))) tally.seed(s.getTagCompound().getString("crop"));
    }

    /** Apart, so that the census also works without Storage Drawers. */
    private static final class Drawers {
        static void count(Census c,TileEntity te) {
            // The controller shows the drawers around it as its own.
            if (!(te instanceof IDrawerGroup) || !te.getClass().getSimpleName().startsWith("TileEntityDrawers")) return;
            IDrawerGroup group = (IDrawerGroup) te;
            for (int i=0;i<group.getDrawerCount();i++) {
                IDrawer d = group.isDrawerEnabled(i) ? group.getDrawer(i) : null;
                // A compacting drawer names the same metal as block, ingot and nugget. All three are there to take, though not at once.
                if (d!=null && !d.isEmpty()) c.item(d.getStoredItemPrototype(),d.getStoredItemCount(),false);
            }
        }
    }
    private static final class Net {
        static void found(Map<Object,int[]> grids,TileEntity te) {
            IGridNode node = te instanceof IGridHost ? ((IGridHost) te).getGridNode(ForgeDirection.UNKNOWN) : null;
            if (node!=null && node.getGrid()!=null && !grids.containsKey(node.getGrid())) grids.put(node.getGrid(),new int[]{te.xCoord>>4,te.zCoord>>4});
        }
        /** The largest network with a store. The small ones beside it only feed machines. */
        static Iterator<?> open(Map<Object,int[]> grids,World world,Tally tally) {
            IGrid best = null;
            for (Object o : grids.keySet()) {
                IGrid g = (IGrid) o;
                if (Network.drives(g) && (best==null || size(g)>size(best))) best = g;
            }
            if (best==null) return Collections.emptyIterator();
            List<int[]> stores = Network.stores(best,world);
            int[] at = stores.isEmpty() ? grids.get(best) : stores.get(0);  // The drives may stand in another dimension, behind a quantum bridge.
            tally.open(at[0],at[1]);
            boolean on = ((IEnergyGrid) best.getCache(IEnergyGrid.class)).isNetworkPowered();
            tally.network(String.valueOf(best.getId()),size(best),stores,on ? Network.shelves(best) : null);
            return on ? Network.goods(best).iterator() : Collections.emptyIterator();
        }
        private static int size(IGrid g) { return g.getNodes().size(); }
        static void add(Census c,Object good) {
            IAEStack<?> s = (IAEStack<?>) good;
            if (s instanceof IAEItemStack) { if (s.getStackSize()>0) c.item(((IAEItemStack) s).getItemStack(),s.getStackSize(),true); }
            else if (s instanceof IAEFluidStack) c.tally.stored(fluid(((IAEFluidStack) s).getFluidStack()),s.getStackSize());
        }
    }
}
