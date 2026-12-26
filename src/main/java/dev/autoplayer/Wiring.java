package dev.autoplayer;

import appeng.api.crafting.PatternDetailsHelper;
import appeng.api.implementations.parts.ICablePart;
import appeng.api.networking.*;
import appeng.api.parts.*;
import appeng.api.stacks.*;
import appeng.api.upgrades.IUpgradeableObject;
import appeng.api.util.IConfigurableObject;
import appeng.helpers.*;
import appeng.helpers.patternprovider.PatternProviderLogicHost;
import appeng.me.service.P2PService;
import appeng.parts.AEBasePart;
import appeng.parts.PartPlacement;
import appeng.parts.automation.AbstractLevelEmitterPart;
import appeng.parts.encoding.PatternEncodingTerminalPart;
import appeng.parts.p2p.P2PTunnelPart;
import com.gregtechceu.gtceu.api.recipe.GTRecipe;
import com.gregtechceu.gtceu.api.recipe.content.Content;
import com.gregtechceu.gtceu.api.recipe.ingredient.*;
import net.minecraft.commands.arguments.EntityAnchorArgument;
import net.minecraft.core.*;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.*;
import net.minecraft.world.item.crafting.*;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.phys.*;
import net.minecraftforge.common.crafting.IShapedRecipe;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.*;
import static dev.autoplayer.Workshop.*;

/** Build and set up an AE2 network with items from the bag, by the rules of the mod. */
final class Wiring {
    static final Set<String> ACTIONS = Set.of("ae_place","ae_remove","ae_pattern","ae_forget","ae_filter","ae_setting","ae_card","ae_tunnel","ae_nodes");
    static final int PAGE = 500;
    /** AE2 and its add-ons in this pack. */
    static boolean ours(String id) { return id.matches("(ae2|expatternprovider|mae2):.+"); }

    static Map<String,Object> run(ServerPlayer p,Command c) {
        var pos = new BlockPos(c.x(),c.y(),c.z());
        var side = Direction.byName(c.side());
        check(side!=null && reachable(p,pos),"The place must be visible and within reach");
        return switch (c.action()) {
            case "ae_place" -> place(p,c,pos,side);
            case "ae_remove" -> remove(p,c,pos,side);
            case "ae_pattern" -> pattern(p,c,pos,side);
            case "ae_forget" -> forget(p,c,pos,side);
            case "ae_filter" -> filter(p,c,pos,side);
            case "ae_setting" -> setting(p,c,pos,side);
            case "ae_card" -> card(p,c,pos,side);
            case "ae_tunnel" -> tunnel(p,c,pos,side);
            case "ae_nodes" -> nodes(p,c,pos,side);
            default -> throw new IllegalArgumentException("Unknown AE2 action");
        };
    }

    /** An item, or a fluid when no item has that name. */
    static AEKey key(String id) {
        var name = ResourceLocation.tryParse(id);
        check(name!=null,"Unknown item or fluid "+id);
        if (ForgeRegistries.ITEMS.containsKey(name)) return AEItemKey.of(item(id));
        check(ForgeRegistries.FLUIDS.containsKey(name),"Unknown item or fluid "+id);
        return AEFluidKey.of(ForgeRegistries.FLUIDS.getValue(name));
    }
    /** Does a pattern provider touch that side of a machine? It feeds the machine and takes the results back through the same side. */
    static boolean feeds(net.minecraft.server.level.ServerLevel level,BlockPos machine,Direction side) {
        var be = level.getBlockEntity(machine.relative(side));
        return be instanceof PatternProviderLogicHost || be instanceof IPartHost host && host.getPart(side.getOpposite()) instanceof PatternProviderLogicHost;
    }
    /** The part on that side of a cable, or the block itself. */
    private static Object target(ServerPlayer p,BlockPos pos,Direction side) {
        var be = p.serverLevel().getBlockEntity(pos);
        Object found = be instanceof IPartHost host ? host.getPart(side) : be;
        check(found!=null,"No AE2 device there");
        return found;
    }

    private static Map<String,Object> place(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        var level = p.serverLevel();
        check(ours(c.block()),"Only AE2 blocks and parts");
        var type = item(c.block());
        find(p,type);
        if (type instanceof IPartItem<?> part) {
            boolean cable = ICablePart.class.isAssignableFrom(part.getPartClass());
            var host = level.getBlockEntity(pos) instanceof IPartHost h ? h : null;
            if (cable) {
                check(host!=null || clear(level,pos),"Something stands there");
                check(host==null || host.getPart(null)==null,"A cable is there already");
                check(host!=null || Arrays.stream(Direction.values()).anyMatch(d -> !level.getBlockState(pos.relative(d)).isAir()),"A cable needs a block beside it");
            } else {
                check(host!=null && host.getPart(null)!=null,"Place the cable first");
                check(host.getPart(side)==null,"That side is taken");
            }
            equip(p,type);
            var stack = p.getMainHandItem();
            check(PartPlacement.placePart(p,level,part,stack.getTag(),pos,side)!=null,"AE2 refused the part");
            stack.shrink(1);
            return Map.of("placed",c.block(),"pos",xyz(pos),"side",cable ? "center" : c.side());
        }
        check(type instanceof BlockItem,"Neither a part nor a block");
        var support = pos.relative(side.getOpposite());
        check(clear(level,pos) && !p.getBoundingBox().intersects(new AABB(pos)),"The place is taken");
        check(!level.getBlockState(support).isAir() && p.canReach(support,0),"Nothing to place it against");
        equip(p,type);
        p.lookAt(EntityAnchorArgument.Anchor.EYES,pos.getCenter());
        boolean sneak = p.isShiftKeyDown();
        try {
            p.setShiftKeyDown(true);
            var at = support.getCenter().add(.5*side.getStepX(),.5*side.getStepY(),.5*side.getStepZ());
            var result = p.gameMode.useItemOn(p,level,p.getMainHandItem(),InteractionHand.MAIN_HAND,new BlockHitResult(at,side,support,false));
            check(result.consumesAction() && !level.getBlockState(pos).isAir(),"Placement refused");
        } finally { p.setShiftKeyDown(sneak); }
        return Map.of("placed",c.block(),"pos",xyz(pos));
    }

    private static Map<String,Object> remove(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        check(ours(c.block()),"Only AE2 blocks and parts");
        if (!(p.serverLevel().getBlockEntity(pos) instanceof IPartHost host)) return unbuild(p,c);
        boolean cable = item(c.block()) instanceof IPartItem<?> wanted && ICablePart.class.isAssignableFrom(wanted.getPartClass());
        if (cable) for (var d : Direction.values()) check(host.getPart(d)==null,"Take the parts off this cable first");
        var part = host.getPart(cable ? null : side);
        check(part!=null && String.valueOf(IPartItem.getId(part.getPartItem())).equals(c.block()),"Another part is there");
        var drops = new ArrayList<ItemStack>();
        part.addPartDrop(drops,false);
        part.addAdditionalDrops(drops,false);
        int free = 0;
        for (int i=0;i<36;i++) if (p.getInventory().getItem(i).isEmpty()) free++;
        check(free>=drops.size(),"Need inventory space");
        check(host.removePart(part),"AE2 kept the part");
        if (host.isEmpty()) host.cleanup();
        for (var drop : drops) p.getInventory().placeItemBackInInventory(drop);
        return Map.of("removed",true,"item",c.block(),"stacks",drops.size());
    }

    /** What the network has or can craft comes first, then the usual choice of the recipe. */
    private static AEKey choose(IGrid grid,List<? extends AEKey> choices,Set<String> wanted) {
        check(!choices.isEmpty(),"An ingredient has no item");
        for (var k : choices) if (wanted.contains(k.getId().toString())) return k;
        var stock = grid.getStorageService().getCachedInventory();
        return choices.stream().filter(k -> stock.get(k)>0).max(Comparator.comparingLong(stock::get)).map(k -> (AEKey) k)
                .or(() -> choices.stream().filter(k -> grid.getCraftingService().isCraftable(k)).findFirst().map(k -> (AEKey) k)).orElse(choices.get(0));
    }
    private static AEKey pick(IGrid grid,Ingredient ing,Set<String> wanted) {
        return choose(grid,Arrays.stream(ing.getItems()).filter(s -> !s.isEmpty()).map(AEItemKey::of).toList(),wanted);
    }
    /** Circuits and molds have chance 0 and stay in the machine. A result by chance would make the job wait for ever. */
    private static GenericStack[] stacks(IGrid grid,Collection<List<Content>> groups,int times,boolean inputs,Set<String> wanted) {
        var all = new LinkedHashMap<AEKey,Long>();
        for (var group : groups) for (var entry : group) {
            if (entry.chance==0) continue;
            if (entry.chance!=entry.maxChance) {
                check(!inputs,"An ingredient is used up by chance");
                continue;
            }
            if (entry.content instanceof Ingredient ing)
                all.merge(pick(grid,ing,wanted),(long) times*(ing instanceof SizedIngredient s ? s.getAmount() : Math.max(1,ing.getItems()[0].getCount())),Long::sum);
            else if (entry.content instanceof FluidIngredient f)
                all.merge(choose(grid,Arrays.stream(f.getStacks()).map(AEFluidKey::of).toList(),wanted),(long) times*f.getAmount(),Long::sum);
        }
        return all.entrySet().stream().map(e -> new GenericStack(e.getKey(),e.getValue())).toArray(GenericStack[]::new);
    }
    /** A recipe with nothing but chances: many runs in one pattern, and it promises only what practically always comes. The rest lands in the network as extra. */
    private static GenericStack[] lucky(GTRecipe recipe,String product,int runs) {
        for (var group : recipe.outputs.values()) for (var entry : group) {
            if (!(entry.content instanceof Ingredient ing) || ing.getItems().length==0 || entry.maxChance<=0) continue;
            var key = AEItemKey.of(ing.getItems()[0]);
            if (!key.getId().toString().equals(product)) continue;
            int sure = Odds.least(runs,(double) entry.chance/entry.maxChance);
            check(sure>0,"Too few runs to promise "+product);
            return new GenericStack[]{new GenericStack(key,(long) sure*(ing instanceof SizedIngredient s ? s.getAmount() : Math.max(1,ing.getItems()[0].getCount())))};
        }
        return new GenericStack[0];
    }
    private static List<Object> describe(GenericStack[] stacks) {
        return Arrays.stream(stacks).filter(Objects::nonNull).map(s -> (Object) Map.of("id",s.what().getId().toString(),"count",s.amount())).toList();
    }

    /** One blank pattern from the bag becomes a pattern for a live recipe. Needs an encoding terminal on the network, like a player. */
    /** Takes a pattern out of a provider, named by its first product and one thing that goes in. It becomes a blank one again. */
    private static Map<String,Object> forget(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        check(target(p,pos,side) instanceof PatternProviderLogicHost,"No pattern provider there");
        var slots = ((PatternProviderLogicHost) target(p,pos,side)).getLogic().getPatternInv();
        var words = c.block().split("\\|");
        for (int i=0;i<slots.size();i++) {
            var plan = PatternDetailsHelper.decodePattern(slots.getStackInSlot(i),p.serverLevel());
            if (plan==null || !plan.getPrimaryOutput().what().getId().toString().equals(words[0])) continue;
            if (Arrays.stream(plan.getInputs()).noneMatch(in -> Arrays.stream(in.getPossibleInputs()).anyMatch(s -> s.what().getId().toString().equals(words[1])))) continue;
            slots.setItemDirect(i,ItemStack.EMPTY);
            p.getInventory().placeItemBackInInventory(new ItemStack(item("ae2:blank_pattern")));
            return Map.of("forgotten",words[0]);
        }
        throw new IllegalArgumentException("No such pattern in this provider");
    }
    private static Map<String,Object> pattern(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        check(target(p,pos,side) instanceof PatternProviderLogicHost host,"No pattern provider there");
        var provider = (PatternProviderLogicHost) target(p,pos,side);
        var grid = provider.getGrid();
        check(grid!=null,"The provider is not connected");
        check(!grid.getMachines(PatternEncodingTerminalPart.class).isEmpty(),"Needs a pattern encoding terminal on the network");
        var level = p.serverLevel();
        var words = c.block().split("\\|");
        var recipe = level.getRecipeManager().byKey(ResourceLocation.tryParse(words[0])).orElseThrow(() -> new IllegalArgumentException("Unknown recipe "+words[0]));
        var wanted = Set.copyOf(Arrays.asList(words).subList(Math.min(2,words.length),words.length));
        ItemStack made;
        var reply = new LinkedHashMap<String,Object>();
        if (recipe instanceof GTRecipe gt) {
            var in = stacks(grid,gt.inputs.values(),c.count(),true,wanted);
            var out = stacks(grid,gt.outputs.values(),c.count(),false,Set.of());
            if (out.length==0 && words.length>1) out = lucky(gt,words[1],c.count());
            check(in.length>0 && out.length>0,"The recipe has no sure result");
            if (words.length>1) {  // AE2 only takes orders for the first product. The others are extra.
                var main = Arrays.stream(out).filter(s -> s.what().getId().toString().equals(words[1])).findFirst()
                        .orElseThrow(() -> new IllegalArgumentException("This recipe does not surely make "+words[1]));
                out = java.util.stream.Stream.concat(java.util.stream.Stream.of(main),Arrays.stream(out).filter(s -> s!=main)).toArray(GenericStack[]::new);
            }
            // A word like -minecraft:water: that side product still comes back into storage, but no job counts on it. Else a job can wait for the water of an acid that needs this water first.
            var first = out[0];
            out = Arrays.stream(out).filter(s -> s==first || !wanted.contains("-"+s.what().getId())).toArray(GenericStack[]::new);
            made = PatternDetailsHelper.encodeProcessingPattern(in,out);
            reply.put("in",describe(in));
            reply.put("out",describe(out));
        } else if (recipe instanceof AbstractCookingRecipe cook) {  // An electric furnace takes the recipes of the game itself.
            var result = cook.getResultItem(level.registryAccess());
            var in = new GenericStack[]{new GenericStack(pick(grid,cook.getIngredients().get(0),wanted),c.count())};
            var out = new GenericStack[]{new GenericStack(AEItemKey.of(result),(long) result.getCount()*c.count())};
            made = PatternDetailsHelper.encodeProcessingPattern(in,out);
            reply.put("in",describe(in));
            reply.put("out",describe(out));
        } else {
            check(recipe instanceof CraftingRecipe && c.count()==1,"Only machine recipes, or one run of a crafting recipe");
            var ings = recipe.getIngredients();
            int width = recipe instanceof IShapedRecipe<?> s ? s.getRecipeWidth() : 3;
            check(!ings.isEmpty() && ings.size()<=9 && width<=3,"Unsupported grid");
            var cells = new ItemStack[9];
            Arrays.fill(cells,ItemStack.EMPTY);
            for (int j=0;j<ings.size();j++) if (!ings.get(j).isEmpty()) cells[j/width*3+j%width] = ((AEItemKey) pick(grid,ings.get(j),wanted)).toStack();
            made = PatternDetailsHelper.encodeCraftingPattern((CraftingRecipe) recipe,cells,recipe.getResultItem(level.registryAccess()).copy(),false,false);
        }
        check(PatternDetailsHelper.decodePattern(made,level)!=null,"AE2 cannot read this pattern");
        var slots = provider.getLogic().getPatternInv();
        for (int i=0;i<slots.size();i++) if (ItemStack.isSameItemSameTags(slots.getStackInSlot(i),made)) {
            reply.put("known",true);
            return reply;
        }
        int blank = find(p,item("ae2:blank_pattern"));
        check(slots.addItems(made.copy(),true).isEmpty(),"The provider is full");
        check(slots.addItems(made,false).isEmpty(),"The provider refused the pattern");
        p.getInventory().removeItem(blank,1);
        reply.put("known",false);
        return reply;
    }

    /** Filter of a bus or stock of an interface. Zero takes the entry out. */
    private static Map<String,Object> filter(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        check(target(p,pos,side) instanceof IConfigInvHost,"This device has no filter");
        var config = ((IConfigInvHost) target(p,pos,side)).getConfig();
        var key = key(c.block());
        check(config.isAllowed(key),"This device does not take that");
        int at = -1;
        for (int i=0;i<config.size();i++) if (key.equals(config.getKey(i))) at=i;
        for (int i=0;i<config.size() && at<0 && c.count()>0;i++) if (config.getKey(i)==null) at=i;
        check(at>=0 || c.count()==0,"All filter slots are taken");
        if (at>=0) config.setStack(at,c.count()==0 ? null : new GenericStack(key,Math.min(c.count(),config.getMaxAmount(key))));
        return Map.of("slot",at,"item",c.block(),"count",at<0 ? 0 : config.getAmount(at));
    }

    /** Like ae2:blocking_mode/yes, ae2:priority/20 or ae2:level/1000. */
    private static Map<String,Object> setting(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        var device = target(p,pos,side);
        var words = c.block().substring(c.block().indexOf(':')+1).split("/");
        check(words.length==2,"Write it like ae2:blocking_mode/yes");
        if (words[0].equals("priority") || words[0].equals("level")) {
            check(words[1].matches("-?[0-9]{1,9}"),"Expected a number");
            int n = Integer.parseInt(words[1]);
            if (words[0].equals("priority")) {
                check(device instanceof IPriorityHost,"This device has no priority");
                ((IPriorityHost) device).setPriority(n);
            } else {
                check(device instanceof AbstractLevelEmitterPart && n>=0,"This is no level emitter");
                ((AbstractLevelEmitterPart) device).setReportingValue(n);
            }
            return Map.of("setting",words[0],"value",n);
        }
        check(device instanceof IConfigurableObject,"This device has no settings");
        var manager = ((IConfigurableObject) device).getConfigManager();
        var names = new TreeSet<String>();
        for (var s : manager.getSettings()) {
            names.add(s.getName());
            if (!s.getName().equals(words[0])) continue;
            for (Enum<?> v : s.getValues()) if (v.name().equalsIgnoreCase(words[1])) {
                s.setFromString(manager,v.name());
                return Map.of("setting",words[0],"value",String.valueOf(s.getValue(manager)));
            }
            throw new IllegalArgumentException("Choose one of "+s.getValues());
        }
        throw new IllegalArgumentException("This device has "+names);
    }

    private static Map<String,Object> card(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        check(ours(c.block()) && target(p,pos,side) instanceof IUpgradeableObject,"This device takes no cards");
        var slots = ((IUpgradeableObject) target(p,pos,side)).getUpgrades();
        int from = find(p,item(c.block()));
        var one = p.getInventory().getItem(from).copyWithCount(1);
        check(slots.addItems(one,true).isEmpty(),"No room for this card");
        slots.addItems(one,false);
        p.getInventory().removeItem(from,1);
        return Map.of("installed",c.block(),"now",((IUpgradeableObject) target(p,pos,side)).getInstalledUpgrades(item(c.block())));
    }

    /** With 0 the tunnel becomes an input and tells its number. With that number the other one becomes its output. */
    private static Map<String,Object> tunnel(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        check(target(p,pos,side) instanceof P2PTunnelPart<?>,"No P2P tunnel there");
        var tunnel = (P2PTunnelPart<?>) target(p,pos,side);
        find(p,item("ae2:memory_card"));
        var node = tunnel.getGridNode();
        check(node!=null && node.getGrid()!=null,"The tunnel is not connected");
        var service = P2PService.get(node.getGrid());
        if (c.count()==0) {
            check(!tunnel.isOutput(),"This is an output. Take it down and place it again");
            if (tunnel.getFrequency()==0) service.updateFreq(tunnel,service.newFrequency());
        } else {
            var input = service.getInput((short) c.count());
            check(input!=null && input!=tunnel && input.getClass()==tunnel.getClass(),"No input of this kind with that number on this network");
            var tag = new CompoundTag();
            tag.putShort("p2pFreq",(short) c.count());
            tunnel.importSettings(appeng.util.SettingsFrom.MEMORY_CARD,tag,p);
            check(tunnel.isOutput() && tunnel.getFrequency()==(short) c.count(),"The tunnel did not take the number");
        }
        return Map.of("frequency",Short.toUnsignedInt(tunnel.getFrequency()),"output",tunnel.isOutput());
    }

    /** Every device of the network with its place, so a script can compare it with the plan. One page at a time. */
    private static Map<String,Object> nodes(ServerPlayer p,Command c,BlockPos pos,Direction side) {
        var node = GridHelper.getExposedNode(p.serverLevel(),pos,side);
        if (node==null && p.serverLevel().getBlockEntity(pos) instanceof IPartHost host) {
            var part = host.getPart(side)!=null ? host.getPart(side) : host.getPart(null);
            node = part==null ? null : part.getGridNode();
        }
        check(node!=null,"No AE2 node here");
        var rows = new ArrayList<List<Object>>();
        int at = 0;
        for (var n : node.getGrid().getNodes()) {
            if (at++<(c.count()-1)*PAGE || rows.size()>=PAGE) continue;
            BlockEntity be = n.getOwner() instanceof BlockEntity b ? b : n.getOwner() instanceof AEBasePart a && a.getHost()!=null ? a.getHost().getBlockEntity() : null;
            var where = n.getOwner() instanceof AEBasePart a && a.getSide()!=null ? a.getSide().getName() : "";
            var id = n.getOwner() instanceof IPart part ? String.valueOf(IPartItem.getId(part.getPartItem()))
                    : be!=null ? String.valueOf(ForgeRegistries.BLOCKS.getKey(be.getBlockState().getBlock())) : n.getOwner().getClass().getSimpleName();
            rows.add(List.of(id,be==null ? List.of() : xyz(be.getBlockPos()),where,n.getUsedChannels(),n.getMaxChannels(),n.isActive()));
        }
        return Map.of("total",at,"page",c.count(),"nodes",rows,"columns",List.of("id","pos","side","channels","most","active"));
    }
}
