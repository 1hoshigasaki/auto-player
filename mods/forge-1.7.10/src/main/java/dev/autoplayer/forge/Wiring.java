/*
 * NEVER BUILT WITH GRADLE AND NEVER RUN. The names of AE2, AE2FluidCraft and GregTech were checked with javac against the
 * jars of pack 2.9.3. docs/gtnh-ae2-commands.md tells what was checked and what is a guess.
 */
package dev.autoplayer.forge;

import appeng.api.AEApi;
import appeng.api.config.FuzzyMode;
import appeng.api.config.SecurityPermissions;
import appeng.api.config.Settings;
import appeng.api.config.Upgrades;
import appeng.api.implementations.IUpgradeableHost;
import appeng.api.implementations.items.IUpgradeModule;
import appeng.api.implementations.parts.IPartCable;
import appeng.api.implementations.tiles.ISegmentedInventory;
import appeng.api.networking.IGrid;
import appeng.api.networking.IGridHost;
import appeng.api.networking.IGridNode;
import appeng.api.networking.crafting.ICraftingPatternDetails;
import appeng.api.networking.storage.IStorageGrid;
import appeng.api.parts.ILevelEmitter;
import appeng.api.parts.IPart;
import appeng.api.parts.IPartHost;
import appeng.api.parts.IPartItem;
import appeng.api.parts.IPatternTerminal;
import appeng.api.parts.IStorageBus;
import appeng.api.parts.PartItemStack;
import appeng.api.parts.SelectedPart;
import appeng.api.storage.StorageName;
import appeng.api.storage.data.IAEFluidStack;
import appeng.api.storage.data.IAEItemStack;
import appeng.api.storage.data.IAEStack;
import appeng.api.storage.data.IAEStackType;
import appeng.api.util.DimensionalCoord;
import appeng.api.util.IConfigManager;
import appeng.api.util.IConfigurableObject;
import appeng.api.util.IInterfaceViewable;
import appeng.helpers.IInterfaceHost;
import appeng.helpers.IPriorityHost;
import appeng.me.GridNode;
import appeng.me.cache.P2PCache;
import appeng.parts.AEBasePart;
import appeng.parts.PartPlacement;
import appeng.parts.automation.PartSharedItemBus;
import appeng.parts.p2p.PartP2PTunnel;
import appeng.tile.inventory.IAEStackInventory;
import appeng.tile.inventory.IIAEStackInventory;
import com.glodblock.github.inventory.IDualHost;
import dev.autoplayer.core.Command;
import dev.autoplayer.core.GridJobs;
import dev.autoplayer.core.GridPattern;
import dev.autoplayer.core.GridSlots;
import dev.autoplayer.core.GridTunnels;
import dev.autoplayer.core.GridWords;
import gregtech.api.interfaces.metatileentity.IMetaTileEntity;
import gregtech.api.interfaces.tileentity.IGregTechTileEntity;
import gregtech.api.util.GTRecipe;
import net.minecraft.block.Block;
import net.minecraft.entity.item.EntityItem;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.IInventory;
import net.minecraft.item.ItemStack;
import net.minecraft.item.crafting.IRecipe;
import net.minecraft.nbt.NBTTagCompound;
import net.minecraft.nbt.NBTTagList;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.util.AxisAlignedBB;
import net.minecraft.world.World;
import net.minecraftforge.common.ForgeHooks;
import net.minecraftforge.common.util.ForgeDirection;
import net.minecraftforge.fluids.FluidStack;
import net.minecraftforge.oredict.OreDictionary;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import static dev.autoplayer.forge.Names.check;

/** Build and set up an AE2 network with items from the bag, by the rules of the mod. */
final class Wiring {
    static Map<String,Object> run(EntityPlayerMP p,Command c) {
        check(Workshop.reachable(p,c.x,c.y,c.z),"The place must be visible and within reach");
        ForgeDirection side = Workshop.side(c.side);
        if (c.action.equals("ae_place")) return place(p,c,side);
        if (c.action.equals("ae_nodes")) return nodes(p,c,side);
        IGridNode node = node(p,c,side);
        if (node!=null && node.getGrid()!=null) Network.allowed(node.getGrid(),p,SecurityPermissions.BUILD);
        switch (c.action) {
            case "ae_remove": return remove(p,c,side);
            case "ae_pattern": return pattern(p,c,side);
            case "ae_forget": return forget(p,c,side);
            case "ae_filter": return filter(target(p,c,side),c);
            case "ae_setting": return setting(target(p,c,side),c);
            case "ae_card": return card(p,target(p,c,side),c);
            case "ae_tunnel": return tunnel(p,c,side);
            default: throw new IllegalArgumentException("Unknown AE2 action");
        }
    }

    static void give(EntityPlayerMP p,ItemStack stack) {
        if (!p.inventory.addItemStackToInventory(stack) && stack.stackSize>0) p.dropPlayerItemWithRandomChoice(stack,false);
    }
    private static TileEntity tile(EntityPlayerMP p,Command c) { return p.worldObj.getTileEntity(c.x,c.y,c.z); }
    private static int[] xyz(Command c) { return new int[]{c.x,c.y,c.z}; }
    /** The part on that side of a cable, the GregTech machine in its tile, or the tile itself. */
    private static Object target(EntityPlayerMP p,Command c,ForgeDirection side) {
        TileEntity te = tile(p,c);
        IPartHost host = PartPlacement.getExistingHost(te);
        Object found = host!=null ? host.getPart(side) : te;
        if (te instanceof IGregTechTileEntity) found = ((IGregTechTileEntity) te).getMetaTileEntity();
        check(found!=null,"No AE2 device there");
        return found;
    }
    /** The part, its cable, or the block. Null without AE2. */
    private static IGridNode node(EntityPlayerMP p,Command c,ForgeDirection side) {
        TileEntity te = tile(p,c);
        IPartHost host = PartPlacement.getExistingHost(te);
        if (host!=null) {
            IPart part = host.getPart(side)!=null ? host.getPart(side) : host.getPart(ForgeDirection.UNKNOWN);
            return part==null ? null : part.getGridNode();
        }
        return te instanceof IGridHost ? node((IGridHost) te,side) : null;
    }
    private static IGridNode node(IGridHost host,ForgeDirection side) {
        IGridNode node = host.getGridNode(side);
        if (node==null) node = host.getGridNode(ForgeDirection.UNKNOWN);
        for (ForgeDirection d : ForgeDirection.VALID_DIRECTIONS) if (node==null) node = host.getGridNode(d);
        return node;
    }

    // ---- Parts and blocks
    private static boolean cable(ItemStack stack) {
        ItemStack one = stack.copy();
        one.stackSize = 1;
        return stack.getItem() instanceof IPartItem && ((IPartItem) stack.getItem()).createPartFromItemStack(one) instanceof IPartCable;
    }
    private static Map<String,Object> place(EntityPlayerMP p,Command c,ForgeDirection side) {
        check(GridWords.ours(c.block),"Only AE2 blocks and parts");
        World w = p.worldObj;
        ItemStack stack = p.inventory.mainInventory[Workshop.find(p,c.block)];
        if (!(stack.getItem() instanceof IPartItem)) {
            // The same click as for every other block. The name in the world may carry how it stands, so answer with the item.
            Workshop.run(p,new Command("place",c.session,c.x,c.y,c.z,c.block,1,c.side));
            return GridJobs.row("placed",c.block,"pos",xyz(c));
        }
        boolean cable = cable(stack);
        IPartHost host = PartPlacement.getExistingHost(tile(p,c));
        if (cable) {
            Block there = w.getBlock(c.x,c.y,c.z);
            check(host!=null || there.isAir(w,c.x,c.y,c.z) || there.isReplaceable(w,c.x,c.y,c.z) && !there.getMaterial().isLiquid(),"Something stands there");
            check(host==null || host.getPart(ForgeDirection.UNKNOWN)==null,"A cable is there already");
            boolean beside = host!=null;
            for (ForgeDirection d : ForgeDirection.VALID_DIRECTIONS) beside |= !w.isAirBlock(c.x+d.offsetX,c.y+d.offsetY,c.z+d.offsetZ);
            check(beside,"A cable needs a block beside it");
        } else {
            check(host!=null && host.getPart(ForgeDirection.UNKNOWN)!=null,"Place the cable first");
            check(host.getPart(side)==null,"That side is taken");
            check(host.canAddPart(stack,side),"This cable takes no such part");  // A dense cable takes nearly none.
        }
        // AE2 takes the item out of the hand itself.
        boolean done = PartPlacement.tryPlace(Workshop.equip(p,c.block),p,w,c.x,c.y,c.z,side,host);
        if (!done && host==null) {
            IPartHost empty = PartPlacement.getExistingHost(tile(p,c));
            if (empty!=null && empty.isEmpty()) empty.cleanup();
        }
        IPartHost now = PartPlacement.getExistingHost(tile(p,c));
        check(done && now!=null && now.getPart(cable ? ForgeDirection.UNKNOWN : side)!=null,"AE2 refused the part");
        ItemStack left = p.inventory.getCurrentItem();
        if (left!=null && left.stackSize<=0) p.inventory.mainInventory[p.inventory.currentItem] = null;
        return GridJobs.row("placed",c.block,"pos",xyz(c),"side",cable ? "center" : c.side);
    }

    private static Map<String,Object> remove(EntityPlayerMP p,Command c,ForgeDirection side) {
        check(GridWords.ours(c.block),"Only AE2 blocks and parts");
        IPartHost host = PartPlacement.getExistingHost(tile(p,c));
        if (host==null) return unbuild(p,c);
        boolean cable = cable(Names.stack(c.block,1));
        if (cable) {
            for (ForgeDirection d : ForgeDirection.VALID_DIRECTIONS) check(host.getPart(d)==null,"Take the parts off this cable first");
            check(host.getFacadeContainer().isEmpty(),"Take the facades off this cable first");
            side = ForgeDirection.UNKNOWN;
        }
        IPart part = host.getPart(side);
        check(part!=null && Names.same(part.getItemStack(PartItemStack.Wrench),c.block),"Another part is there");
        List<ItemStack> drops = new ArrayList<>();
        part.getDrops(drops,true);
        int free = 0;
        for (ItemStack s : Names.bag(p)) if (s==null) free++;
        check(free>drops.size(),"Need inventory space");
        // What a wrench does. The part and what was in it lie in the world for a moment.
        check(PartPlacement.wrenchLogic(p,p.worldObj,c.x,c.y,c.z,host,new SelectedPart(part,side)),"AE2 kept the part");
        gather(p,c);
        return GridJobs.row("removed",true,"item",c.block,"stacks",drops.size()+1);
    }
    /** A whole block, by hand with a tool that fits. Fitter does the same for machines, but its list has no AE2. */
    private static Map<String,Object> unbuild(EntityPlayerMP p,Command c) {
        World w = p.worldObj;
        if (w.isAirBlock(c.x,c.y,c.z)) return GridJobs.row("removed",false,"empty",true);
        Block block = w.getBlock(c.x,c.y,c.z);
        int meta = w.getBlockMetadata(c.x,c.y,c.z);
        // Some blocks keep in the number how they stand, or whether they run.
        check(Names.plain(Names.of(block,meta)).equals(Names.plain(c.block)) && block.damageDropped(meta)==Math.max(0,Names.damage(c.block)),"Another block stands here");
        TileEntity te = tile(p,c);
        if (te instanceof IInventory) for (int i=0;i<((IInventory) te).getSizeInventory();i++) check(((IInventory) te).getStackInSlot(i)==null,"Take out what is in it first");
        check(p.inventory.getFirstEmptyStack()>=0,"Need an empty inventory slot");
        int slot = -1;
        for (int i=0;i<36 && slot<0;i++) {
            ItemStack s = p.inventory.mainInventory[i];
            if (s!=null && s.isItemStackDamageable() && !Names.broad(s) && ForgeHooks.canToolHarvestBlock(block,meta,s)) slot = i;
        }
        check(slot>=0 || block.getMaterial().isToolNotRequired(),"Missing a tool that fits this block");
        if (slot>=0) Workshop.hold(p,slot);
        p.theItemInWorldManager.tryHarvestBlock(c.x,c.y,c.z);
        gather(p,c);
        return GridJobs.row("removed",w.isAirBlock(c.x,c.y,c.z),"empty",false);
    }
    private static void gather(EntityPlayerMP p,Command c) {
        AxisAlignedBB box = AxisAlignedBB.getBoundingBox(c.x,c.y,c.z,c.x+1,c.y+1,c.z+1).expand(1,1,1);
        for (Object o : new ArrayList<Object>(p.worldObj.getEntitiesWithinAABB(EntityItem.class,box))) {
            EntityItem drop = (EntityItem) o;
            if (drop.ticksExisted>1) continue;  // Only what just came out.
            drop.delayBeforeCanPickup = 0;
            drop.onCollideWithPlayer(p);
        }
    }

    // ---- Patterns
    /** An ME interface as a block or a part, or a crafting input hatch of GregTech. */
    private static IInterfaceViewable holder(EntityPlayerMP p,Command c,ForgeDirection side) {
        Object found = target(p,c,side);
        check(found instanceof IInterfaceViewable && ((IInterfaceViewable) found).getPatterns()!=null,"No pattern provider there");
        return (IInterfaceViewable) found;
    }
    private static int usable(IInterfaceViewable holder) { return GridSlots.patterns(holder.rows(),holder.rowSize(),holder.getPatterns().getSizeInventory()); }
    private static ICraftingPatternDetails read(ItemStack stack,World w) {
        return stack!=null && stack.getItem() instanceof appeng.api.implementations.ICraftingPatternItem
                ? ((appeng.api.implementations.ICraftingPatternItem) stack.getItem()).getPatternForItem(stack,w) : null;
    }
    private static boolean has(IAEStack<?>[] stacks,String id) {
        for (IAEStack<?> s : stacks) if (s!=null && Network.name(s).equals(id)) return true;
        return false;
    }

    /** Takes a pattern out, named by its first product and one thing that goes in. It becomes a blank one again. */
    private static Map<String,Object> forget(EntityPlayerMP p,Command c,ForgeDirection side) {
        IInterfaceViewable holder = holder(p,c,side);
        IInventory slots = holder.getPatterns();
        List<String> words = GridWords.split(c.block);
        check(words.size()==2,"Name the product and one ingredient");
        for (int i=0;i<usable(holder);i++) {
            ICraftingPatternDetails plan = read(slots.getStackInSlot(i),p.worldObj);
            if (plan==null) continue;
            IAEStack<?>[] out = plan.getCondensedAEOutputs();
            if (out.length==0 || !Network.name(out[0]).equals(words.get(0)) || !has(plan.getCondensedAEInputs(),words.get(1))) continue;
            slots.setInventorySlotContents(i,null);
            give(p,AEApi.instance().definitions().materials().blankPattern().maybeStack(1).get());
            return GridJobs.row("forgotten",words.get(0));
        }
        throw new IllegalArgumentException("No such pattern in this provider");
    }

    /** The items of one recipe under their names, so that core can choose between names. */
    private static final class Goods implements GridPattern.Stock {
        final IGrid grid;
        final Collection<String> wanted;
        final Map<String,IAEStack<?>> all = new HashMap<>();
        Goods(IGrid grid,Collection<String> wanted) { this.grid = grid; this.wanted = wanted; }
        @Override public long stored(String key) { return Network.stored(grid,all.get(key)); }
        @Override public boolean craftable(String key) { return Network.craftable(grid,all.get(key)); }
        private String add(IAEStack<?> stack,String key) {
            all.putIfAbsent(key,stack);
            return key;
        }
        private String add(ItemStack s) {
            ItemStack one = s.copy();
            one.stackSize = 1;
            return add(AEApi.instance().storage().createItemStack(one),Names.of(one)+Names.mark(one));
        }
        /** A damage of 32767 means any. A pattern needs a real one: a wish, what the network has, or 0. */
        List<String> names(Collection<ItemStack> any) {
            List<String> names = new ArrayList<>();
            for (ItemStack s : any) {
                if (s==null || s.getItem()==null) continue;
                if (s.getItemDamage()!=OreDictionary.WILDCARD_VALUE || s.isItemStackDamageable()) { names.add(add(s)); continue; }
                ItemStack zero = s.copy();
                zero.setItemDamage(0);
                for (String wish : wanted) if (Names.plain(wish).equals(Names.plain(Names.of(zero)))) names.add(add(Names.stack(wish,1)));
                for (IAEItemStack there : ((IStorageGrid) grid.getCache(IStorageGrid.class)).getItemInventory().getStorageList()
                        .findFuzzy(AEApi.instance().storage().createItemStack(s),FuzzyMode.IGNORE_ALL)) if (there.getStackSize()>0) names.add(add(there.getItemStack()));
                names.add(add(zero));
            }
            return names;
        }
        GridPattern.Part part(Collection<ItemStack> any,long count,int chance) { return new GridPattern.Part(names(any),count,chance); }
        GridPattern.Part part(FluidStack f,int chance) {
            return new GridPattern.Part(Collections.singletonList(add(AEApi.instance().storage().createFluidStack(new FluidStack(f,1)),Names.of(f))),f.amount,chance);
        }
        IAEStack<?>[] stacks(Map<String,Long> amounts) {
            List<IAEStack<?>> list = new ArrayList<>();
            for (Map.Entry<String,Long> e : amounts.entrySet()) {
                IAEStack<?> s = (IAEStack<?>) all.get(e.getKey()).copy();
                s.setStackSize(e.getValue());
                list.add(s);
            }
            return list.toArray(new IAEStack<?>[0]);
        }
    }
    private static int chance(int[] all,int i) { return all==null || i>=all.length ? GridPattern.SURE : all[i]; }
    /** The same reading of a GregTech recipe as in Recipes. Size 0 is a mold or a circuit: it stays in the machine. */
    private static void read(GTRecipe r,Goods goods,List<GridPattern.Part> in,List<GridPattern.Part> out) {
        ItemStack[][] other = r instanceof GTRecipe.GTRecipe_WithAlt ? ((GTRecipe.GTRecipe_WithAlt) r).mOreDictAlt : null;
        for (int i=0;i<r.mInputs.length;i++) {
            ItemStack s = r.mInputs[i];
            if (s==null) continue;
            in.add(goods.part(other!=null && i<other.length && other[i]!=null ? Arrays.asList(other[i]) : Collections.singletonList(s),s.stackSize,
                    s.stackSize==0 ? 0 : chance(r.mInputChances,i)));
        }
        for (int i=0;i<r.mFluidInputs.length;i++) if (r.mFluidInputs[i]!=null) in.add(goods.part(r.mFluidInputs[i],chance(r.mFluidInputChances,i)));
        for (int i=0;i<r.mOutputs.length;i++) if (r.mOutputs[i]!=null) out.add(goods.part(Collections.singletonList(r.mOutputs[i]),r.mOutputs[i].stackSize,r.getOutputChance(i)));
        for (int i=0;i<r.mFluidOutputs.length;i++) if (r.mFluidOutputs[i]!=null) out.add(goods.part(r.mFluidOutputs[i],chance(r.mFluidOutputChances,i)));
    }
    private static List<Object> describe(IAEStack<?>[] stacks) {
        List<Object> rows = new ArrayList<>();
        for (IAEStack<?> s : stacks) rows.add(GridJobs.row("id",Network.name(s),"count",s.getStackSize()));
        return rows;
    }
    /** What a pattern terminal writes. Empty places of a grid are empty tags. */
    private static ItemStack write(IAEStack<?>[] in,IAEStack<?>[] out,boolean crafting) {
        ItemStack made = (crafting ? AEApi.instance().definitions().items().encodedPattern() : AEApi.instance().definitions().items().encodedUltimatePattern()).maybeStack(1).get();
        NBTTagCompound tag = new NBTTagCompound();
        NBTTagList ins = new NBTTagList(), outs = new NBTTagList();
        for (IAEStack<?> s : in) ins.appendTag(s==null ? new NBTTagCompound() : s.toNBTGeneric());
        for (IAEStack<?> s : out) outs.appendTag(s.toNBTGeneric());
        tag.setTag("in",ins);
        tag.setTag("out",outs);
        if (crafting) tag.setBoolean("crafting",true);
        tag.setBoolean("substitute",false);
        tag.setBoolean("beSubstitute",false);
        made.setTagCompound(tag);
        return made;
    }

    /** One blank pattern from the bag becomes a pattern for a live recipe. Needs a pattern terminal on the network, like a player. */
    private static Map<String,Object> pattern(EntityPlayerMP p,Command c,ForgeDirection side) {
        IInterfaceViewable holder = holder(p,c,side);
        IGridNode node = node(p,c,side);
        check(node!=null && node.getGrid()!=null,"The provider is not connected");
        IGrid grid = node.getGrid();
        boolean terminal = false;
        for (Class<? extends IGridHost> kind : grid.getMachinesClasses()) terminal |= IPatternTerminal.class.isAssignableFrom(kind);
        check(terminal,"Needs a pattern encoding terminal on the network");
        List<String> words = GridWords.split(c.block);
        String id = words.get(0), product = words.size()>1 ? words.get(1) : "";
        Goods goods = new Goods(grid,words.subList(Math.min(2,words.size()),words.size()));
        Map<String,Object> reply = GridJobs.row();
        ItemStack made;
        if (id.startsWith("craft:")) {
            check(c.count==1,"Only machine recipes, or one run of a crafting recipe");
            made = grid(Recipes.crafting(id),goods);
        } else {
            Object[] found = Recipes.machine(id);
            if (found==null) return null;  // Still reading the list. The host asks again in the next tick.
            List<GridPattern.Part> in = new ArrayList<>(), out = new ArrayList<>();
            if (found[1] instanceof GTRecipe) read((GTRecipe) found[1],goods,in,out);
            else {  // A furnace. An electric one takes the recipes of the game itself.
                Map.Entry<?,?> e = (Map.Entry<?,?>) found[1];
                in.add(goods.part(Collections.singletonList((ItemStack) e.getKey()),1,GridPattern.SURE));
                out.add(goods.part(Collections.singletonList((ItemStack) e.getValue()),((ItemStack) e.getValue()).stackSize,GridPattern.SURE));
            }
            IAEStack<?>[] from = goods.stacks(GridPattern.inputs(in,c.count,goods.wanted,goods)), to = goods.stacks(GridPattern.outputs(out,c.count,product,goods.wanted));
            check(from.length>0,"The recipe has no sure result");
            Collection<IAEStackType<?>> takes = Arrays.asList(holder.getSupportedStackTypes());
            for (IAEStack<?> s : from) check(takes.contains(s.getStackType()),"This interface takes no "+Network.name(s)+". Fluids need a dual interface (ae2fc)");
            made = write(from,to,false);
            reply.put("in",describe(from));
            reply.put("out",describe(to));
        }
        ICraftingPatternDetails plan = read(made,p.worldObj);
        check(plan!=null,"AE2 cannot read this pattern");
        IInventory slots = holder.getPatterns();
        String[] held = new String[slots.getSizeInventory()];
        for (int i=0;i<held.length;i++) {
            ItemStack s = slots.getStackInSlot(i);
            // The name of the writer and the time do not count here.
            held[i] = s==null ? null : plan.equals(read(s,p.worldObj)) ? "same" : "other";
        }
        int at = GridSlots.choose(held,usable(holder),"same",true);
        reply.put("known",at>=0 && held[at]!=null);
        if (at>=0 && held[at]!=null) return reply;
        int blank = -1;
        for (int i=0;i<36 && blank<0;i++)
            if (p.inventory.mainInventory[i]!=null && AEApi.instance().definitions().materials().blankPattern().isSameAs(p.inventory.mainInventory[i])) blank = i;
        check(blank>=0,"Missing a blank pattern");
        check(at>=0,"The provider is full");
        check(slots.isItemValidForSlot(at,made),"The provider refused the pattern");
        slots.setInventorySlotContents(at,made);
        check(slots.getStackInSlot(at)!=null,"The provider refused the pattern");
        p.inventory.decrStackSize(blank,1);
        return reply;
    }
    private static ItemStack grid(IRecipe recipe,Goods goods) {
        Recipes.Grid shape = Recipes.grid(recipe);
        check(shape!=null,"Unsupported grid");
        IAEStack<?>[] cells = new IAEStack<?>[9];
        for (int i=0;i<shape.parts.size();i++) if (shape.parts.get(i)!=null)
            cells[GridPattern.cell(i,shape.width)] = (IAEStack<?>) goods.all.get(GridPattern.choose(goods.names(shape.parts.get(i)),goods.wanted,goods)).copy();
        return write(cells,new IAEStack<?>[]{AEApi.instance().storage().createItemStack(recipe.getRecipeOutput())},true);
    }

    // ---- Settings
    /** Filter of a bus or stock of an interface. Zero takes the entry out. */
    private static Map<String,Object> filter(Object device,Command c) {
        IAEStack<?> key = Network.key(c.block);
        if (device instanceof IInterfaceHost) return stock((IInterfaceHost) device,key,c);
        IAEStackInventory slots = device instanceof IIAEStackInventory ? ((IIAEStackInventory) device).getAEInventoryByName(StorageName.CONFIG) : null;
        check(slots!=null,"This device has no filter");
        int size = slots.getSizeInventory(), usable = size;
        IAEStackType<?> type = null;
        if (device instanceof IStorageBus || device instanceof PartSharedItemBus) {
            int cards = ((IUpgradeableHost) device).getInstalledUpgrades(Upgrades.CAPACITY);
            boolean ore = ((IUpgradeableHost) device).getInstalledUpgrades(Upgrades.ORE_FILTER)>0;
            usable = device instanceof IStorageBus ? GridSlots.storage(cards,ore,size) : GridSlots.bus(cards,ore,size);
            type = device instanceof IStorageBus ? ((IStorageBus) device).getStackType() : ((PartSharedItemBus<?>) device).getStackType();
        }
        check(type==null || type==key.getStackType(),"This device does not take that");
        String[] held = new String[size];
        for (int i=0;i<size;i++) held[i] = slots.getAEStackInSlot(i)==null ? null : slots.getAEStackInSlot(i).equals(key) ? "same" : "other";
        int at = GridSlots.choose(held,usable,"same",c.count>0);
        check(at>=0 || c.count==0,"All filter slots are taken");
        // The number means nothing in a filter. The level of an emitter is a setting.
        if (at>=0) slots.putAEStackInSlot(at,c.count==0 ? null : key);
        return GridJobs.row("slot",at,"item",c.block,"count",at<0 || c.count==0 ? 0 : 1);
    }
    /** Items: nine slots with up to a stack each. Fluids: six slots of the dual interface, always 8000 each. */
    private static Map<String,Object> stock(IInterfaceHost device,IAEStack<?> key,Command c) {
        boolean fluid = key instanceof IAEFluidStack;
        check(!fluid || device instanceof IDualHost,"This device does not take that");
        IInventory items = device.getInterfaceDuality().getConfig();
        int size = fluid ? ((IDualHost) device).getDualityFluid().getConfig().getSlots() : items.getSizeInventory();
        String[] held = new String[size];
        for (int i=0;i<size;i++) {
            if (fluid) {
                IAEFluidStack there = ((IDualHost) device).getDualityFluid().getConfig().getFluidInSlot(i);
                held[i] = there==null ? null : there.equals(key) ? "same" : "other";
            } else held[i] = items.getStackInSlot(i)==null ? null : !items.getStackInSlot(i).hasTagCompound() && Names.same(items.getStackInSlot(i),c.block) ? "same" : "other";
        }
        int at = GridSlots.choose(held,fluid ? size : Math.min(size,device.getInterfaceDuality().getConfigSize()),"same",c.count>0);
        check(at>=0 || c.count==0,"All filter slots are taken");
        long now = 0;
        if (at>=0 && fluid) {
            ((IDualHost) device).setConfig(at,c.count==0 ? null : (IAEFluidStack) key);
            IAEFluidStack there = ((IDualHost) device).getDualityFluid().getConfig().getFluidInSlot(at);
            now = there==null ? 0 : there.getStackSize();
        } else if (at>=0) {
            ItemStack s = Names.stack(c.block,1);
            s.stackSize = Math.min(c.count,Math.min(s.getMaxStackSize(),items.getInventoryStackLimit()));
            items.setInventorySlotContents(at,c.count==0 ? null : s);
            now = items.getStackInSlot(at)==null ? 0 : items.getStackInSlot(at).stackSize;
        }
        device.saveChanges();
        return GridJobs.row("slot",at,"item",c.block,"count",now);
    }

    /** Like ae2:blocking_mode/yes, ae2:priority/20 or ae2:level/1000. */
    private static Map<String,Object> setting(Object device,Command c) {
        String[] words = GridWords.setting(c.block);
        if (words[0].equals("priority") || words[0].equals("level")) {
            int n = GridWords.number(words[1]);
            if (words[0].equals("priority")) {
                check(device instanceof IPriorityHost,"This device has no priority");
                ((IPriorityHost) device).setPriority(n);
            } else {
                check(device instanceof ILevelEmitter && n>=0,"This is no level emitter");
                ((ILevelEmitter) device).setReportingValue(n);
            }
            return GridJobs.row("setting",words[0],"value",n);
        }
        IConfigManager manager = device instanceof IConfigurableObject ? ((IConfigurableObject) device).getConfigManager() : null;
        check(manager!=null,"This device has no settings");
        Set<String> names = new TreeSet<>();
        for (Settings s : manager.getSettings()) {
            names.add(s.name().equals("BLOCK") ? "blocking_mode" : s.name().toLowerCase(java.util.Locale.ROOT));
            if (!s.name().equals(GridWords.settingName(words[0]))) continue;
            for (Enum<?> v : s.getPossibleValues()) if (v.name().equalsIgnoreCase(words[1])) {
                manager.putSetting(s,v);
                return GridJobs.row("setting",words[0],"value",String.valueOf(manager.getSetting(s)));
            }
            throw new IllegalArgumentException("Choose one of "+s.getPossibleValues());
        }
        throw new IllegalArgumentException("This device has "+names);
    }

    private static Map<String,Object> card(EntityPlayerMP p,Object device,Command c) {
        IInventory slots = device instanceof ISegmentedInventory ? ((ISegmentedInventory) device).getInventoryByName("upgrades") : null;
        check(GridWords.ours(c.block) && slots!=null && device instanceof IUpgradeableHost,"This device takes no cards");
        int from = Workshop.find(p,c.block);
        ItemStack one = p.inventory.mainInventory[from].copy();
        one.stackSize = 1;
        Upgrades kind = one.getItem() instanceof IUpgradeModule ? ((IUpgradeModule) one.getItem()).getType(one) : null;
        check(kind!=null,"This is no card");
        int at = -1;
        for (int i=0;i<slots.getSizeInventory() && at<0;i++) if (slots.getStackInSlot(i)==null && slots.isItemValidForSlot(i,one)) at = i;
        check(at>=0,"No room for this card");
        slots.setInventorySlotContents(at,one);
        p.inventory.decrStackSize(from,1);
        return GridJobs.row("installed",c.block,"now",((IUpgradeableHost) device).getInstalledUpgrades(kind));
    }

    // ---- Tunnels
    private static List<PartP2PTunnel<?>> tunnels(IGrid grid) {
        List<PartP2PTunnel<?>> all = new ArrayList<>();
        for (Class<? extends IGridHost> kind : grid.getMachinesClasses()) if (PartP2PTunnel.class.isAssignableFrom(kind))
            for (IGridNode node : grid.getMachines(kind)) all.add((PartP2PTunnel<?>) node.getMachine());
        return all;
    }
    /** With 0 the tunnel becomes an input and tells its number. With that number the other one becomes its output. */
    private static Map<String,Object> tunnel(EntityPlayerMP p,Command c,ForgeDirection side) {
        check(target(p,c,side) instanceof PartP2PTunnel,"No P2P tunnel there");
        PartP2PTunnel<?> tunnel = (PartP2PTunnel<?>) target(p,c,side);
        boolean card = false;
        for (ItemStack s : Names.bag(p)) card |= s!=null && AEApi.instance().definitions().items().memoryCard().isSameAs(s);
        check(card,"Missing a memory card");
        IGridNode node = tunnel.getGridNode();
        check(node!=null && node.getGrid()!=null,"The tunnel is not connected");
        List<PartP2PTunnel<?>> inputs = new ArrayList<>();
        for (PartP2PTunnel<?> t : tunnels(node.getGrid())) if (!t.isOutput() && t.getFrequency()!=0 && t!=tunnel) inputs.add(t);
        if (c.count==0) {
            check(!tunnel.isOutput(),"This is an output. Take it down and place it again");
            if (tunnel.getFrequency()==0) {
                // AE2 puts a new part in the place of the old one.
                tunnel = tunnel.convertToInput(p,null);
                check(tunnel!=null && tunnel.getGridNode()!=null && tunnel.getGridNode().getGrid()!=null,"The tunnel did not take a number");
                List<Long> taken = new ArrayList<>();
                for (PartP2PTunnel<?> t : inputs) taken.add(t.getFrequency());
                long free = GridTunnels.fresh(tunnel.getFrequency(),taken);
                if (free!=tunnel.getFrequency()) ((P2PCache) tunnel.getGridNode().getGrid().getCache(P2PCache.class)).updateFreq(tunnel,free);
            }
        } else {
            for (int i=inputs.size()-1;i>=0;i--) if (inputs.get(i).getClass()!=tunnel.getClass()) inputs.remove(i);
            long[] numbers = new long[inputs.size()];
            for (int i=0;i<numbers.length;i++) numbers[i] = inputs.get(i).getFrequency();
            int from = GridTunnels.input(numbers,c.count);
            check(from>=0,"No input of this kind with that number on this network");
            tunnel = tunnel.convertToOutput(p,inputs.get(from).getItemStack(PartItemStack.Wrench),numbers[from]);
            check(tunnel!=null && tunnel.isOutput() && tunnel.getFrequency()==numbers[from],"The tunnel did not take the number");
        }
        return GridJobs.row("frequency",GridTunnels.number(tunnel.getFrequency()),"output",tunnel.isOutput());
    }

    // ---- Overview
    /** The block as an item. In the world the number of a controller or a drive tells whether it runs. */
    private static String name(World w,int x,int y,int z) {
        if (w.getTileEntity(x,y,z) instanceof IGregTechTileEntity) return Machines.name(w,x,y,z);
        return Names.of(w.getBlock(x,y,z),w.getBlock(x,y,z).damageDropped(w.getBlockMetadata(x,y,z)));
    }
    /** Every device of the network with its place, so a script can compare it with the plan. One page at a time. */
    private static Map<String,Object> nodes(EntityPlayerMP p,Command c,ForgeDirection side) {
        IGridNode start = node(p,c,side);
        check(start!=null && start.getGrid()!=null,"No AE2 node here");
        List<Object> rows = new ArrayList<>();
        int at = 0;
        for (IGridNode n : start.getGrid().getNodes()) {
            if (!GridJobs.shown(at++,c.count)) continue;
            IGridHost owner = n.getMachine();
            DimensionalCoord where = n.getGridBlock().getLocation();
            boolean here = where!=null && where.getWorld()!=null;
            ForgeDirection face = owner instanceof AEBasePart ? ((AEBasePart) owner).getSide() : ForgeDirection.UNKNOWN;
            String id = owner instanceof IPart ? Names.of(((IPart) owner).getItemStack(PartItemStack.Wrench))
                    : here ? name(where.getWorld(),where.x,where.y,where.z) : owner.getClass().getSimpleName();
            GridNode full = n instanceof GridNode ? (GridNode) n : null;
            rows.add(Arrays.<Object>asList(id,here ? new int[]{where.x,where.y,where.z} : new int[0],face==null || face==ForgeDirection.UNKNOWN ? "" : face.name().toLowerCase(java.util.Locale.ROOT),
                    full==null ? 0 : full.getUsedChannels(),full==null ? 0 : full.getMaxChannels(),n.isActive()));
        }
        return GridJobs.row("total",at,"page",c.count,"nodes",rows,"columns",Arrays.asList("id","pos","side","channels","most","active"));
    }
}
