package dev.autoplayer;

import com.google.gson.Gson;
import com.gregtechceu.gtceu.api.recipe.GTRecipe;
import com.gregtechceu.gtceu.api.recipe.content.Content;
import com.gregtechceu.gtceu.api.recipe.ingredient.*;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.*;
import net.minecraft.core.RegistryAccess;
import net.minecraftforge.common.crafting.IShapedRecipe;
import net.minecraftforge.registries.ForgeRegistries;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.zip.GZIPOutputStream;

/** Incremental catalog of the live recipes. No recipe objects or world references reach the HTTP thread. */
final class Catalog {
    static final Gson JSON = new Gson();
    final RecipeManager owner;
    private final RegistryAccess registries;
    final Iterator<Recipe<?>> recipes;
    final ByteArrayOutputStream bytes = new ByteArrayOutputStream();
    final Writer writer;
    int count, skipped;

    Catalog(RecipeManager manager,RegistryAccess registries) throws IOException {
        owner = manager;
        this.registries = registries;
        recipes = new ArrayList<Recipe<?>>(manager.getRecipes()).iterator();
        writer = new OutputStreamWriter(new GZIPOutputStream(bytes),StandardCharsets.UTF_8);
        writer.write("{\"recipes\":[");
    }

    byte[] step() throws IOException {
        long end = System.nanoTime()+5_000_000L;
        do {
            if (!recipes.hasNext()) {
                writer.write("],\"skipped\":"+skipped+"}");
                writer.close();
                return bytes.toByteArray();
            }
            var recipe = recipes.next();
            try {
                var row = read(recipe);
                if (row == null) { skipped++; continue; }
                String json = JSON.toJson(row);
                if (count++ > 0) writer.write(',');
                writer.write(json);
            } catch (RuntimeException | LinkageError ex) {
                if (skipped < 4) AutoPlayer.LOG.warn("Cannot describe recipe {}",recipe.getId(),ex);
                skipped++;
            }
        } while (System.nanoTime()<end);
        return null;
    }

    static String id(ItemStack item) { return String.valueOf(ForgeRegistries.ITEMS.getKey(item.getItem())); }
    private Map<String,Object> ingredient(Ingredient ing) {
        var data = new LinkedHashMap<String,Object>();
        var stacks = ing.getItems();
        data.put("items",Arrays.stream(stacks).filter(i -> !i.isEmpty()).map(Catalog::id).distinct().toList());
        data.put("count",ing instanceof SizedIngredient s ? s.getAmount() :
                stacks.length==0 ? 1 : Math.max(1,stacks[0].getCount()));
        if (stacks.length==1 && stacks[0].hasTag()) data.put("nbt",stacks[0].getTag().toString());
        return data;
    }

    private List<Map<String,Object>> contents(Collection<List<Content>> groups) {
        List<Map<String,Object>> list = new ArrayList<>();
        for (var group : groups) for (Content entry : group) {
            Object value = entry.content;
            Map<String,Object> part = new LinkedHashMap<>();
            if (value instanceof Ingredient ingredient) part = ingredient(ingredient);
            else if (value instanceof FluidIngredient f) {
                part.put("fluids",Arrays.stream(f.getStacks()).map(s ->
                        String.valueOf(ForgeRegistries.FLUIDS.getKey(s.getFluid()))).distinct().toList());
                part.put("count",f.getAmount());
            } else if (value instanceof EnergyStack e) {
                part.put("eu",e.getTotalEU());
                part.put("voltage",e.voltage());
                part.put("amps",e.amperage());
            } else if (value instanceof Integer n) part.put("computing",n);  // CWU per tick, only research stations take it.
            else part.put("unknown",value.getClass().getSimpleName());
            if (entry.chance != entry.maxChance) {
                part.put("chance",entry.chance);
                part.put("maxChance",entry.maxChance);
                part.put("boost",entry.tierChanceBoost);
            }
            list.add(part);
        }
        return list;
    }

    private Map<String,Object> read(Recipe<?> recipe) {
        var row = new LinkedHashMap<String,Object>();
        row.put("id",recipe.getId().toString());
        row.put("type",String.valueOf(BuiltInRegistries.RECIPE_TYPE.getKey(recipe.getType())));
        if (recipe instanceof GTRecipe gt) {
            row.put("in",contents(gt.inputs.values()));
            row.put("out",contents(gt.outputs.values()));
            row.put("tickIn",contents(gt.tickInputs.values()));
            row.put("tickOut",contents(gt.tickOutputs.values()));
            row.put("ticks",gt.duration);
            if (gt.data.contains("ebf_temp")) row.put("heat",gt.data.getInt("ebf_temp"));  // Degrees that the coils have to reach.
            if (gt.data.contains("eu_to_start")) row.put("start",gt.data.getLong("eu_to_start"));  // What a fusion reactor must have stored.
            for (var need : gt.conditions) if (need instanceof com.gregtechceu.gtceu.common.recipe.condition.CleanroomCondition room) row.put("clean",room.getCleanroom().getName());
            for (var need : gt.conditions) if (need instanceof com.gregtechceu.gtceu.common.recipe.condition.ResearchCondition research) {
                var ids = new java.util.ArrayList<String>();
                research.getData().forEach(e -> ids.add(e.getResearchId()));
                row.put("research",ids);
            }
            if (!gt.conditions.isEmpty()) row.put("conditions",gt.conditions.stream().map(Object::toString).toList());
        } else {
            var out = recipe.getResultItem(registries);
            if (out.isEmpty()) return null;
            var ingredients = recipe.getIngredients();
            if (ingredients.isEmpty()) return null;
            row.put("in",ingredients.stream().map(i -> i.isEmpty() ? Map.of("empty",true) : ingredient(i)).toList());
            row.put("out",List.of(Map.of("items",List.of(id(out)),"count",out.getCount())));
            if (recipe instanceof IShapedRecipe<?> shaped) {
                row.put("width",shaped.getRecipeWidth());
                row.put("height",shaped.getRecipeHeight());
            }
            if (recipe instanceof AbstractCookingRecipe cooking) row.put("ticks",cooking.getCookingTime());
        }
        return row;
    }
}
