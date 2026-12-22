package dev.autoplayer;

import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.item.ItemStack;
import net.minecraftforge.fml.ModList;
import net.minecraftforge.registries.ForgeRegistries;
import java.lang.reflect.InvocationTargetException;
import java.util.*;
import java.util.function.Consumer;
import static dev.autoplayer.Workshop.check;

/**
 * Do what a player does in the quest book. Submit finished tasks, tick read pages and collect plain item rewards.
 * Uses the same checks as FTB's own packets. Choice, loot and command rewards are left for the user.
 * Reflection keeps FTB Quests optional and out of the build.
 */
final class Quests {
    private static final int SPARE_SLOTS = 3;

    static Map<String,Object> claim(ServerPlayer p) {
        check(ModList.get().isLoaded("ftbquests"),"FTB Quests is not installed");
        try {
            Object file = Class.forName("dev.ftb.mods.ftbquests.quest.ServerQuestFile").getField("INSTANCE").get(null);
            check(file!=null,"Quest book is not loaded");
            Object team = call(file,"getOrCreateTeamData",p);
            check(!yes(team,"isLocked"),"Quest progress is locked");
            List<Object> quests = new ArrayList<>();
            call(file,"forAllQuests",(Consumer<Object>) quests::add);
            // Finishing one quest can open the next.
            for (int pass=0; pass<4 && submit(p,file,team,quests); pass++);
            return collect(p,team,quests);
        } catch (ReflectiveOperationException e) {
            AutoPlayer.LOG.error("Quest book API does not match",e);
            throw new IllegalArgumentException("Quest book API does not match. See latest.log");
        }
    }

    private static boolean submit(ServerPlayer p,Object file,Object team,List<Object> quests)
            throws ReflectiveOperationException {
        boolean changed = false;
        for (Object quest : quests) {
            if (yes(team,"isCompleted",quest) || !yes(team,"canStartTasks",quest)) continue;
            List<Object> pages = new ArrayList<>();
            boolean rest = true;
            for (Object task : (Collection<?>) call(quest,"getTasks")) {
                if (yes(team,"isCompleted",task)) continue;
                String type = task.getClass().getSimpleName();
                if (type.equals("CheckmarkTask")) { pages.add(task); continue; }
                // Never hand items over. Only let the book see what is in the bag.
                if (type.equals("ItemTask") && !yes(task,"consumesResources")) send(p,file,team,task);
                rest &= yes(team,"isCompleted",task);
            }
            if (rest) for (Object page : pages) send(p,file,team,page);
            changed |= yes(team,"isCompleted",quest);
        }
        return changed;
    }

    private static void send(ServerPlayer p,Object file,Object team,Object task) throws ReflectiveOperationException {
        var problem = new ReflectiveOperationException[1];
        call(file,"withPlayerContext",p,(Runnable) () -> {
            try { call(task,"submitTask",team,p); }
            catch (ReflectiveOperationException e) { problem[0]=e; }
        });
        if (problem[0]!=null) throw problem[0];
    }

    private static Map<String,Object> collect(ServerPlayer p,Object team,List<Object> quests)
            throws ReflectiveOperationException {
        Map<String,Integer> gained = new TreeMap<>();
        List<String> open = new ArrayList<>();
        int waiting=0, done=0;
        for (Object quest : quests) {
            if (!yes(team,"isCompleted",quest)) {
                if (open.size()<60 && yes(team,"canStartTasks",quest)) open.add((String) call(quest,"getCodeString"));
                continue;
            }
            done++;
            for (Object reward : (Collection<?>) call(quest,"getRewards")) {
                if (!reward.getClass().getSimpleName().equals("ItemReward")
                        || yes(team,"isRewardClaimed",p.getUUID(),reward) || yes(team,"isRewardBlocked",reward)) continue;
                var stack = (ItemStack) call(reward,"getItem");
                int count = (Integer) call(reward,"getCount");
                if (stack.isEmpty()) continue;
                int slots = (count+stack.getMaxStackSize()-1)/stack.getMaxStackSize();
                // A full bag would drop the reward on the floor. Leave it for the next visit.
                if (free(p)-slots<SPARE_SLOTS) { waiting++; continue; }
                String id = String.valueOf(ForgeRegistries.ITEMS.getKey(stack.getItem()));
                call(team,"claimReward",p,reward,true);
                gained.merge(id,count,Integer::sum);
            }
        }
        return Map.of("gained",gained,"waiting",waiting,"completed",done,"open",open);
    }

    private static int free(ServerPlayer p) {
        int n=0;
        for (int i=0;i<36;i++) if (p.getInventory().getItem(i).isEmpty()) n++;
        return n;
    }

    private static boolean yes(Object target,String name,Object... args) throws ReflectiveOperationException {
        return (Boolean) call(target,name,args);
    }

    static Object call(Object target,String name,Object... args) throws ReflectiveOperationException {
        for (var method : target.getClass().getMethods()) {
            var types = method.getParameterTypes();
            if (!method.getName().equals(name) || types.length!=args.length) continue;
            boolean fits = true;
            for (int i=0;i<types.length;i++)
                fits &= types[i]==boolean.class ? args[i] instanceof Boolean : types[i].isInstance(args[i]);
            if (!fits) continue;
            try { return method.invoke(target,args); }
            catch (InvocationTargetException e) {
                if (e.getCause() instanceof RuntimeException cause) throw cause;
                throw e;
            }
        }
        throw new NoSuchMethodException(target.getClass().getName()+"."+name);
    }
}
