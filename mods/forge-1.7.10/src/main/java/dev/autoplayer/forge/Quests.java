/*
 * Never run in the game. Every name here was type-checked against the jars of pack 2.9.3, see docs/gtnh-bridge.md.
 */
package dev.autoplayer.forge;

import betterquesting.api.api.QuestingAPI;
import betterquesting.api.properties.NativeProps;
import betterquesting.api.questing.IQuest;
import betterquesting.api.questing.rewards.IReward;
import betterquesting.api.questing.tasks.ITask;
import betterquesting.api.utils.BigItemStack;
import betterquesting.api2.storage.DBEntry;
import betterquesting.network.handlers.NetQuestAction;
import betterquesting.questing.QuestDatabase;
import bq_standard.network.handlers.NetRewardChoice;
import bq_standard.network.handlers.NetTaskCheckbox;
import bq_standard.rewards.IRewardItemOutput;
import bq_standard.rewards.RewardChoice;
import bq_standard.tasks.TaskCheckbox;
import bq_standard.tasks.TaskFluid;
import bq_standard.tasks.TaskRetrieval;
import dev.autoplayer.core.Claim;
import net.minecraft.client.Minecraft;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.item.ItemStack;
import net.minecraft.util.EnumChatFormatting;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** The quest book as this client knows it. Asks with the same packets as the buttons in the book, and the server decides. */
final class Quests implements Claim.Book {
    private final GameBody body;
    private final EntityPlayer player = Minecraft.getMinecraft().thePlayer;
    private final UUID me = QuestingAPI.getQuestingUUID(player);

    Quests(GameBody body) { this.body = body; }

    @Override public List<Claim.Quest> all() {
        List<Claim.Quest> all = new ArrayList<>();
        for (Map.Entry<UUID,IQuest> e : QuestDatabase.INSTANCE.entrySet()) all.add(row(e.getKey(),e.getValue()));
        return all;
    }
    @Override public Claim.Quest one(String id) {
        IQuest q = QuestDatabase.INSTANCE.get(UUID.fromString(id));
        return q==null ? null : row(UUID.fromString(id),q);
    }
    private Claim.Quest row(UUID id,IQuest q) {
        Claim.Quest row = new Claim.Quest(id.toString(),EnumChatFormatting.getTextWithoutFormattingCodes(q.getProperty(NativeProps.NAME)));
        row.done = q.isComplete(me);
        row.open = q.isUnlocked(me);
        if (!row.done && !row.open) return row;
        for (DBEntry<ITask> e : q.getTasks().getEntries()) {
            ITask task = e.getValue();
            if (task.isComplete(me)) continue;
            row.eats |= task instanceof TaskRetrieval && ((TaskRetrieval) task).consume || task instanceof TaskFluid && ((TaskFluid) task).consume;
            if (task instanceof TaskCheckbox) row.boxes.add(e.getID());
        }
        row.claimed = row.done && !q.canClaimBasically(player);
        if (row.claimed) return row;
        for (DBEntry<IReward> e : q.getRewards().getEntries()) {
            if (e.getValue() instanceof RewardChoice) {
                List<String> options = new ArrayList<>();
                for (BigItemStack s : ((RewardChoice) e.getValue()).choices) options.add(shown(s));
                row.choices.add(new Claim.Choice(e.getID(),options));
                row.slots++;
            } else if (e.getValue() instanceof IRewardItemOutput) for (BigItemStack s : ((IRewardItemOutput) e.getValue()).getItemOutputs())
                row.slots += (s.stackSize+s.getBaseStack().getMaxStackSize()-1)/Math.max(1,s.getBaseStack().getMaxStackSize());
        }
        return row;
    }
    private static String shown(BigItemStack s) {
        ItemStack one = s.getBaseStack();
        return s.stackSize+" × "+Names.shown(one)+" ("+Names.of(one)+")";
    }

    private static List<UUID> ids(Collection<String> quests) {
        List<UUID> all = new ArrayList<>();
        for (String id : quests) all.add(UUID.fromString(id));
        return all;
    }
    @Override public void detect(Collection<String> quests) { NetQuestAction.requestDetect(ids(quests)); }
    @Override public void tick(String quest,int task) { NetTaskCheckbox.requestClick(UUID.fromString(quest),task); }
    @Override public void choose(String quest,int reward,int option) { NetRewardChoice.requestChoice(UUID.fromString(quest),reward,option); }
    @Override public void claim(Collection<String> quests) { NetQuestAction.requestClaim(ids(quests)); }
    @Override public Map<String,Integer> bag() { return body.bag(); }
    @Override public int free() { return body.free(); }
}
