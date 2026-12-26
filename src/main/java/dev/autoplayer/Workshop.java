package dev.autoplayer;

import com.gregtechceu.gtceu.api.gui.misc.ProspectorMode;
import com.gregtechceu.gtceu.api.item.ComponentItem;
import com.gregtechceu.gtceu.common.item.ProspectorScannerBehavior;
import net.minecraft.commands.arguments.EntityAnchorArgument;
import net.minecraft.core.*;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.inventory.*;
import net.minecraft.world.item.*;
import net.minecraft.world.item.crafting.*;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.*;
import net.minecraftforge.common.crafting.IShapedRecipe;
import net.minecraftforge.registries.ForgeRegistries;
import java.util.*;

/** Private integrated server only. Use the actual player, menus, ingredients and block placement rules. */
final class Workshop {
    /** Only plain rock may be thrown away, whatever the script asks for. */
    private static final Set<String> RUBBLE = Set.of("minecraft:cobblestone","minecraft:dirt","minecraft:granite",
            "minecraft:diorite","minecraft:andesite","minecraft:tuff","minecraft:cobbled_deepslate",
            "gtceu:marble_cobblestone");
    static void check(boolean ok,String why) {
        if (!ok) throw new IllegalArgumentException(why);
    }
    static List<Integer> xyz(BlockPos p) { return List.of(p.getX(),p.getY(),p.getZ()); }
    static boolean reachable(ServerPlayer p, BlockPos pos) {
        var world = p.serverLevel();
        if (!world.hasChunkAt(pos) || !world.getWorldBorder().isWithinBounds(pos)
                || !world.mayInteract(p,pos) || !p.canReach(pos,0)) return false;
        var center=pos.getCenter();
        if (visible(p,pos,center)) return true;
        // A machine directly above a boiler can obscure its center while leaving a side exposed.
        for (var d : Direction.values()) {
            if (visible(p,pos,center.add(.49*d.getStepX(),.49*d.getStepY(),.49*d.getStepZ()))) return true;
        }
        return false;
    }
    private static boolean visible(ServerPlayer p, BlockPos pos, Vec3 target) {
        var hit = p.serverLevel().clip(new ClipContext(p.getEyePosition(),target,ClipContext.Block.COLLIDER,
                ClipContext.Fluid.NONE,p));
        return hit.getType()==HitResult.Type.MISS || hit.getBlockPos().equals(pos);
    }
    static Item item(String id) {
        var key = ResourceLocation.tryParse(id);
        check(key!=null && ForgeRegistries.ITEMS.containsKey(key),"Unknown item "+id);
        var result = ForgeRegistries.ITEMS.getValue(key);
        check(result!=Items.AIR,"Empty item");
        return result;
    }
    /** A cell or drum with something in it. Recipes would accept it as an empty one and destroy the content. */
    static boolean filled(ItemStack stack) {
        return stack.hasTag() && Catalog.id(stack).startsWith("gtceu:")
                && net.minecraftforge.fluids.FluidUtil.getFluidContained(stack).filter(f -> !f.isEmpty()).isPresent();
    }

    /** Empty one cell or drum. The pack has a recipe for it that takes the container and gives it back clean. */
    private static Map<String,Object> purge(ServerPlayer p,Command c) {
        int slot = c.count()-1;
        var stack = p.getInventory().getItem(slot);
        check(stack.is(item(c.block())) && filled(stack),"No filled container in that slot");
        var level = p.serverLevel();
        boolean known = level.getRecipeManager().getAllRecipesFor(RecipeType.CRAFTING).stream().anyMatch(r ->
                r.getResultItem(level.registryAccess()).is(stack.getItem())
                && r.getIngredients().stream().filter(i -> !i.isEmpty()).count()==1
                && r.getIngredients().stream().anyMatch(i -> !i.isEmpty() && i.test(stack)));
        check(known,"This pack has no recipe that empties it");
        check(stack.getCount()==1 || p.getInventory().getFreeSlot()>=0,"Need an empty inventory slot");
        var lost = net.minecraftforge.fluids.FluidUtil.getFluidContained(stack).orElseThrow();
        var clean = new ItemStack(stack.getItem());  // Before it leaves the slot. An empty stack says that it is air.
        p.getInventory().removeItem(slot,1);
        p.getInventory().placeItemBackInInventory(clean);
        return Map.of("emptied",c.block(),"fluid",String.valueOf(ForgeRegistries.FLUIDS.getKey(lost.getFluid())),"amount",lost.getAmount());
    }

    static int find(ServerPlayer p, Item item) {
        for (int i=0; i<36; i++) if (p.getInventory().getItem(i).is(item) && !filled(p.getInventory().getItem(i))) return i;
        for (int i=0; i<36; i++) if (p.getInventory().getItem(i).is(item)) return i;
        throw new IllegalArgumentException("Missing "+ForgeRegistries.ITEMS.getKey(item));
    }
    static void equip(ServerPlayer p, Item item) {
        int source = find(p,item);
        int selected = p.getInventory().selected;
        if (source!=selected)
            p.inventoryMenu.clicked(source<9 ? source+36 : source,selected,ClickType.SWAP,p);
        check(p.getMainHandItem().is(item),"Hotbar swap failed");
    }
    static Map<String,Object> run(ServerPlayer p,Command c) {
        return switch (c.action()) {
            case "craft" -> craft(p,c.block(),c.count());
            case "equip" -> { equip(p,item(c.block())); yield Map.of("equipped",c.block()); }
            case "place","build" -> place(p,c);
            case "bucket" -> bucket(p);
            case "lava","cast","ignite" -> Portal.run(p,c);
            case "prospect" -> prospect(p);
            case "discard" -> discard(p,c);
            case "trash" -> Plant.trash(p,c);
            case "purge" -> purge(p,c);
            case "circuit","toggle","connect","shutter","face","cover","uncover","maintain","output_items","output_fluids" -> Plant.run(p,c);
            case "claim" -> Quests.claim(p);
            case "loadout" -> Tools.loadout(p);
            case "anchor" -> Land.keep(p,c);
            case "unbuild" -> unbuild(p,c);
            default -> Wiring.ACTIONS.contains(c.action()) ? Wiring.run(p,c) : Machines.run(p,c);
        };
    }

    /** Throw surplus rock on the ground. It is marked so the player does not walk back over it and pick it up. */
    private static Map<String,Object> discard(ServerPlayer p,Command c) {
        check(RUBBLE.contains(c.block()),"Not on the rubble list");
        var rock = item(c.block());
        int left = c.count();
        for (int i=0;i<36 && left>0;i++) {
            var stack = p.getInventory().getItem(i);
            if (!stack.is(rock)) continue;
            var part = stack.split(Math.min(left,stack.getCount()));
            left -= part.getCount();
            var entity = p.drop(part,false);
            if (entity!=null) entity.setNeverPickUp();
        }
        check(left<c.count(),"Nothing to throw away");
        return Map.of("discarded",c.count()-left,"item",c.block());
    }

    /** Use GT's own mode and discharge rules. Only the chunk under the bot, never arbitrary coordinates. */
    private static Map<String,Object> prospect(ServerPlayer p) {
        for (int i=0;i<36;i++) {
            var stack=p.getInventory().getItem(i);
            if (!(stack.getItem() instanceof ComponentItem item)) continue;
            for (var part : item.getComponents()) {
                if (!(part instanceof ProspectorScannerBehavior scanner)) continue;
                var copy=stack.copy();
                for (int cycle=0;cycle<3 && scanner.getMode(copy)!=ProspectorMode.FLUID;cycle++)
                    scanner.setNextMode(copy);
                if (scanner.getMode(copy)!=ProspectorMode.FLUID || !scanner.drainEnergy(stack,true)) continue;
                check(scanner.drainEnergy(stack,false),"Prospector ran out of charge");
                var chunk=p.serverLevel().getChunkAt(p.blockPosition());
                var readings=new ProspectorMode.FluidInfo[1][1][];
                ProspectorMode.FLUID.scan(readings,chunk);
                var result=new LinkedHashMap<String,Object>();
                result.put("pos",xyz(p.blockPosition()));
                if (readings[0][0]!=null && readings[0][0].length>0) {
                    var entry=readings[0][0][0];
                    result.put("fluid",String.valueOf(ForgeRegistries.FLUIDS.getKey(entry.fluid())));
                    result.put("yield",entry.yield());
                    result.put("left",entry.left());
                }
                return result;
            }
        }
        throw new IllegalArgumentException("Need a charged GT prospector with fluid mode");
    }

    /** Air or something like tall grass that a placed block replaces. Never a fluid. */
    static boolean clear(Level world,BlockPos pos) {
        var state = world.getBlockState(pos);
        return (state.isAir() || state.canBeReplaced()) && state.getFluidState().isEmpty();
    }
    static boolean ground(Level world,BlockPos pos) {
        return firm(world,pos.below(),Direction.UP);
    }
    /** Parts of a multiblock may hang on the side of the part before. */
    private static final java.util.regex.Pattern LATERAL = java.util.regex.Pattern.compile(
            "minecraft:obsidian|gtceu:(plascrete|cleanroom|cleanroom_glass)|gtceu:[a-z0-9_]+_(machine_hull|hatch|bus|casing|frame|coil_block|bricks|pipe|cable|crate|pump|drum|reactor)");
    /** Frames have a thin outline but a player can build on them. */
    private static boolean firm(Level world,BlockPos pos,Direction side) {
        var state = world.getBlockState(pos);
        var key = ForgeRegistries.BLOCKS.getKey(state.getBlock());
        return state.isFaceSturdy(world,pos,side) || key!=null && key.getNamespace().equals("gtceu") && (key.getPath().endsWith("_frame") || key.getPath().endsWith("_fluid_pipe"));
    }

    /** A point just inside the middle of one side of a box. */
    static Vec3 contact(AABB box,Direction side) {
        var n=side.getNormal();
        return box.getCenter().add(n.getX()*(box.getXsize()/2-.001),n.getY()*(box.getYsize()/2-.001),n.getZ()*(box.getZsize()/2-.001));
    }

    /** Fill one held bucket from visible water, through the normal item use. */
    private static Map<String,Object> bucket(ServerPlayer p) {
        var level = p.serverLevel();
        find(p,Items.BUCKET);
        var eye = p.getEyePosition();
        var water = BlockPos.withinManhattanStream(p.blockPosition(),4,3,4).map(BlockPos::immutable)
                .filter(q -> level.hasChunkAt(q) && level.getBlockState(q).is(Blocks.WATER)
                        && level.getFluidState(q).isSource() && p.canReach(q,0)
                        && level.clip(new ClipContext(eye,q.getCenter(),ClipContext.Block.OUTLINE,
                                ClipContext.Fluid.SOURCE_ONLY,p)).getBlockPos().equals(q))
                .findFirst().orElseThrow(() -> new IllegalArgumentException("No visible water source within reach"));
        equip(p,Items.BUCKET);
        int before = p.getInventory().countItem(Items.WATER_BUCKET);
        p.lookAt(EntityAnchorArgument.Anchor.EYES,water.getCenter());
        p.gameMode.useItem(p,level,p.getMainHandItem(),InteractionHand.MAIN_HAND);
        check(p.getInventory().countItem(Items.WATER_BUCKET)==before+1,"Bucket did not fill");
        return Map.of("filled","minecraft:water_bucket","pos",xyz(water));
    }

    private static boolean available(ServerPlayer p, BlockPos pos) {
        return available(p,pos,false);
    }
    private static boolean available(ServerPlayer p, BlockPos pos, boolean furnace) {
        var level = p.serverLevel();
        return !level.isOutsideBuildHeight(pos) && level.hasChunkAt(pos) && clear(level,pos)
                && (ground(level,pos) || furnace && level.getBlockState(pos.below()).is(Blocks.HOPPER))
                && !p.getBoundingBox().intersects(new AABB(pos)) && clickable(p,pos)
                && level.getWorldBorder().isWithinBounds(pos) && level.mayInteract(p,pos);
    }
    /** A drum may stand on the open end of a pipe, which it feeds. */
    private static boolean onPipe(ServerPlayer p, BlockPos pos) {
        var level = p.serverLevel();
        return level.hasChunkAt(pos) && level.getBlockEntity(pos.below()) instanceof com.gregtechceu.gtceu.api.pipenet.IPipeNode
                && clear(level,pos) && clickable(p,pos) && !p.getBoundingBox().intersects(new AABB(pos)) && level.mayInteract(p,pos);
    }
    /** Can the player see and touch the top face that the new block goes on? */
    private static boolean clickable(ServerPlayer p, BlockPos pos) {
        var below = pos.below();
        if (!p.canReach(below,0)) return false;
        var hit = p.serverLevel().clip(new ClipContext(p.getEyePosition(),Vec3.atBottomCenterOf(pos),
                ClipContext.Block.COLLIDER,ClipContext.Fluid.NONE,p));
        return hit.getType()==HitResult.Type.MISS || hit.getBlockPos().equals(below);
    }
    /** A steam machine goes on top of the boiler and vents to a side. */
    private static boolean room(ServerPlayer p,BlockPos boiler) {
        var top=boiler.above();
        return boiler.getY()==p.blockPosition().getY() && clear(p.level(),top) && p.canReach(top,0)
                && Direction.Plane.HORIZONTAL.stream().allMatch(d -> clear(p.level(),top.relative(d)));
    }
    private static Map<String,Object> place(ServerPlayer p, Command cmd) {
        var level = p.serverLevel();
        Item item = item(cmd.block());
        check(item instanceof BlockItem,"Only block items can be placed");
        BlockPos pos = new BlockPos(cmd.x(),cmd.y(),cmd.z());
        boolean boiler=cmd.block().equals("gtceu:lp_steam_solid_boiler");
        if (boiler && cmd.action().equals("place")) check(room(p,pos),"The boiler needs clear space above it for a machine");
        if (cmd.action().equals("build")) {
            pos = BlockPos.withinManhattanStream(p.blockPosition(),3,1,3).map(BlockPos::immutable)
                    .filter(q -> available(p,q) && !level.getBlockState(q.below()).hasBlockEntity()
                            && !level.getBlockState(q.below()).is(Blocks.CRAFTING_TABLE))
                    .filter(q -> !boiler || room(p,q))
                    .findFirst().orElseThrow(
                            () -> new IllegalArgumentException("No clear supported site within reach"));
        }
        var side=Direction.byName(cmd.side());
        BlockHitResult hit;
        if (side!=Direction.UP) {
            check(cmd.action().equals("place") && LATERAL.matcher(cmd.block()).matches()
                    && side!=null && side.getAxis().isHorizontal(),"Only parts of a structure use lateral support");
            var support=pos.relative(side.getOpposite());
            check(reachable(p,support) && reachable(p,pos) && level.getBlockState(pos).isAir()
                    && (level.getBlockState(pos.above()).isAir() || cmd.block().endsWith("_cable") || cmd.block().endsWith("_pipe")) && !p.getBoundingBox().intersects(new AABB(pos))
                    && firm(level,support,side),"Need clear space and reachable roof support");
            // A pipe is thinner than a block, so aim at the side of its real outline.
            var context=new ClipContext(p.getEyePosition(),support.getCenter(),ClipContext.Block.OUTLINE,ClipContext.Fluid.NONE,p);
            var outline=context.getBlockShape(level.getBlockState(support),level,support);
            check(!outline.isEmpty(),"The roof support has no outline");
            hit=level.clip(new ClipContext(context.getFrom(),contact(outline.bounds(),side).add(Vec3.atLowerCornerOf(support)),
                    ClipContext.Block.OUTLINE,ClipContext.Fluid.NONE,p));
            check(hit.getType()==HitResult.Type.BLOCK && hit.getBlockPos().equals(support)
                    && hit.getDirection()==side,"Roof support face is obscured");
        } else {
            check(available(p,pos,item==Items.FURNACE) || cmd.block().endsWith("_drum") && onPipe(p,pos),"Placement requires clear air over reachable solid ground");
            hit=new BlockHitResult(Vec3.atBottomCenterOf(pos),Direction.UP,pos.below(),false);
        }
        equip(p,item);
        // Machines take their front from the player's direction, so face the spot first.
        p.lookAt(EntityAnchorArgument.Anchor.EYES,Vec3.atBottomCenterOf(pos));
        boolean sneak = p.isShiftKeyDown();
        try {
            p.setShiftKeyDown(true);
            var result = p.gameMode.useItemOn(p,level,p.getMainHandItem(),InteractionHand.MAIN_HAND,hit);
            check(result.consumesAction() && !level.getBlockState(pos).isAir(),"Placement refused");
        } finally { p.setShiftKeyDown(sneak); }
        return Map.of("placed",String.valueOf(ForgeRegistries.BLOCKS.getKey(level.getBlockState(pos).getBlock())),"pos",xyz(pos));
    }

    /** Parts of the base that the bot may take down again. Nothing with items in it. */
    private static final Set<String> MOVABLE = Set.of("gtceu:firebricks","gtceu:tin_single_cable","gtceu:primitive_blast_furnace","minecraft:chest",
            "storagedrawers:oak_full_drawers_2","gtstoragedrawers:gtceu_rubber_full_drawers_2",
            "gtceu:bronze_drum","gtceu:steel_drum","gtceu:lv_pump","gtceu:lv_steam_turbine","gtceu:hp_steam_solid_boiler","gtceu:lp_steam_solid_boiler",
            "gtceu:tin_double_cable","gtceu:tin_quadruple_cable",
            "gtceu:tin_single_wire","gtceu:tin_double_wire","gtceu:tin_quadruple_wire",  // A cable that carried too much loses its insulation.
            "gtceu:bronze_normal_fluid_pipe",
            "gtceu:lv_energy_input_hatch","gtceu:lv_gas_turbine","gtceu:lv_combustion","gtceu:lv_distillery","gtceu:lv_electrolyzer","gtceu:lv_chemical_reactor",
            "gtceu:lv_miner","gtceu:mv_miner","gtceu:bronze_crate","gtceu:cupronickel_coil_block");  // A miner moves on when its vein is empty.

    /** Break one block with a tool that fits, and pick up what it drops. Sneaking keeps a mining hammer to this one block. */
    static Map<String,Object> unbuild(ServerPlayer p,Command c) {
        check(MOVABLE.contains(c.block()) || c.action().equals("ae_remove") && Wiring.ours(c.block()),"Not a part that may be taken down");
        var pos = new BlockPos(c.x(),c.y(),c.z());
        var level = p.serverLevel();
        if (level.getBlockState(pos).isAir()) return Map.of("removed",false,"empty",true);
        check(reachable(p,pos),"Block must be visible and within reach");
        var state = level.getBlockState(pos);
        check(String.valueOf(ForgeRegistries.BLOCKS.getKey(state.getBlock())).equals(c.block()),"Another block stands here");
        var be = level.getBlockEntity(pos);
        var held = be==null ? null : be.getCapability(net.minecraftforge.common.capabilities.ForgeCapabilities.ITEM_HANDLER).resolve().orElse(null);
        if (held!=null) for (int i=0;i<held.getSlots();i++) check(held.getStackInSlot(i).isEmpty(),"Take out what is in it first");
        var inv = p.getInventory();
        int slot = -1;
        for (int i=0;i<36 && slot<0;i++) if (inv.getItem(i).isDamageableItem() && inv.getItem(i).isCorrectToolForDrops(state)) slot=i;
        if (slot<0 && !state.requiresCorrectToolForDrops())
            for (int i=0;i<36 && slot<0;i++) if (inv.getItem(i).isDamageableItem()) slot=i;
        check(slot>=0,"Missing a tool that fits this block");
        check(inv.getFreeSlot()>=0,"Need an empty inventory slot");
        equip(p,inv.getItem(slot).getItem());
        boolean sneak = p.isShiftKeyDown(), done;
        try {
            p.setShiftKeyDown(true);
            done = p.gameMode.destroyBlock(pos);
        } finally { p.setShiftKeyDown(sneak); }
        for (var drop : level.getEntitiesOfClass(net.minecraft.world.entity.item.ItemEntity.class,new AABB(pos).inflate(.5))) {
            drop.setNoPickUpDelay();
            drop.playerTouch(p);
        }
        return Map.of("removed",done && level.getBlockState(pos).isAir(),"empty",false);
    }

    private static boolean assign(ServerPlayer p,List<Ingredient> ingredients,int at,int[] slots,int[] used,int[] budget) {
        if (at==slots.length) return true;
        if (--budget[0]<0) return false;
        var ing = ingredients.get(at);
        if (ing.isEmpty()) {
            slots[at]=-1;
            return assign(p,ingredients,at+1,slots,used,budget);
        }
        for (int i=0;i<36;i++) {
            var stack = p.getInventory().getItem(i);
            if (stack.getCount()<=used[i] || !ing.test(stack) || filled(stack)) continue;
            slots[at]=i;
            used[i]++;
            if (assign(p,ingredients,at+1,slots,used,budget)) return true;
            used[i]--;
        }
        return false;
    }

    /** Like shift-clicking the result. Ends early when something runs out, a tool breaks or the tick gets too long. */
    private static Map<String,Object> craft(ServerPlayer p,String id,int times) {
        long end = System.nanoTime()+25_000_000L;
        var made = craft(p,id);
        int done = 1, total = (int) made.get("count");
        while (done<times && System.nanoTime()<end) {
            try { total += (int) craft(p,id).get("count"); }
            catch (IllegalArgumentException empty) { break; }
            done++;
        }
        return Map.of("crafted",made.get("crafted"),"count",total,"times",done,"recipe",id);
    }

    private static Map<String,Object> craft(ServerPlayer p,String id) {
        var level = p.serverLevel();
        var recipe = level.getRecipeManager().byKey(ResourceLocation.tryParse(id))
                .orElseThrow(() -> new IllegalArgumentException("Unknown recipe "+id));
        check(recipe instanceof CraftingRecipe,"Expected a crafting recipe");
        var ingredients = recipe.getIngredients();
        int n = ingredients.size();
        check(n>0 && n<=9,"Unsupported grid");
        int width = recipe instanceof IShapedRecipe<?> s ? s.getRecipeWidth() : (n<=4 ? 2 : 3);
        int height = recipe instanceof IShapedRecipe<?> s ? s.getRecipeHeight() : (n+width-1)/width;
        check(width>0 && width<=3 && height<=3,"Unsupported grid dimensions");
        int[] slots = new int[n];
        check(assign(p,ingredients,0,slots,new int[36],new int[]{4096}),"Missing ingredients for "+id);
        boolean table = width>2 || height>2;
        AbstractContainerMenu menu = p.inventoryMenu;
        if (table) {
            BlockPos bench = BlockPos.withinManhattanStream(p.blockPosition(),5,4,5)
                    .filter(q -> level.getBlockState(q).is(Blocks.CRAFTING_TABLE) && reachable(p,q))
                    .findFirst().map(BlockPos::immutable).orElseThrow(() -> new IllegalArgumentException("Need a reachable crafting table"));
            menu = new CraftingMenu(-3,p.getInventory(),ContainerLevelAccess.create(level,bench));
        }
        int size = table ? 3 : 2;
        for (int j=1;j<=size*size;j++) check(!menu.getSlot(j).hasItem(),"Empty the crafting grid first");
        try {
            for (int j=0;j<n;j++) if (slots[j]>=0) {
                var stack = p.getInventory().removeItem(slots[j],1);
                menu.getSlot(1+j/width*size+j%width).set(stack);
            }
            var result = menu.getSlot(0).getItem().copy();
            var expected = recipe.getResultItem(level.registryAccess());
            check(!result.isEmpty() && result.is(expected.getItem()) && result.getCount()==expected.getCount(),
                    "Live grid refused recipe "+id);
            check(p.getInventory().getFreeSlot()!=-1 || p.getInventory().getSlotWithRemainingSpace(result)!=-1,
                    "Need inventory space");
            menu.clicked(0,0,ClickType.PICKUP,p);
            check(!menu.getCarried().isEmpty(),"Result slot refused craft");
            return Map.of("crafted",Catalog.id(result),"count",result.getCount(),"recipe",id);
        } finally {
            if (!menu.getCarried().isEmpty()) {
                var stack = menu.getCarried();
                menu.setCarried(ItemStack.EMPTY);
                p.getInventory().placeItemBackInInventory(stack);
            }
            for (int j=1;j<=size*size;j++) {
                var slot = menu.getSlot(j);
                if (slot.hasItem()) p.getInventory().placeItemBackInInventory(slot.remove(64));
            }
            menu.getSlot(0).set(ItemStack.EMPTY);
            if (table) menu.removed(p);
        }
    }
}
